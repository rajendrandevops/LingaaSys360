using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
using System.Threading;
using Microsoft.Win32.SafeHandles;

internal static class ProtectedChannel
{
    internal static string Step="idle";
    [StructLayout(LayoutKind.Sequential)] struct SA { public int length; public IntPtr descriptor; public int inherit; }
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool ConvertStringSecurityDescriptorToSecurityDescriptor(string sddl, uint revision, out IntPtr sd, out uint size);
    [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr ptr);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern SafePipeHandle CreateNamedPipe(string name, uint access, uint mode, uint instances, uint outSize, uint inSize, uint timeout, ref SA security);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool CreateDirectory(string name, ref SA security);
    [DllImport("kernel32.dll", SetLastError=true)]
    static extern bool GetNamedPipeClientProcessId(SafePipeHandle pipe, out uint processId);

    internal static bool Administrator => new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
    internal static string ResourceHash(string name)
    { using var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(name); return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant(); }
    static SA Security(string sddl, out IntPtr descriptor)
    {
        if (!ConvertStringSecurityDescriptorToSecurityDescriptor(sddl,1,out descriptor,out _)) throw new InvalidOperationException("SETUP_ACL_FAILED");
        return new SA {length=Marshal.SizeOf<SA>(),descriptor=descriptor,inherit=0};
    }
    static async Task ExactRead(Stream stream, byte[] buffer, CancellationToken cancellation)
    {
        int offset=0; while(offset<buffer.Length) {int read=await stream.ReadAsync(buffer.AsMemory(offset),cancellation); if(read==0)throw new IOException("SETUP_FRAME_REJECTED");offset+=read;}
    }
    internal static Task<string> Validate(string authorization, bool wrongPeerTest=false, bool wrongParentTest=false)
        => Exchange(authorization,wrongPeerTest,wrongParentTest,null,CancellationToken.None);
    internal static Task<string> Prepare(CancellationToken cancellation)
        => Exchange(null,false,false,new SetupPreparation(),cancellation);
    static async Task<string> Exchange(string authorization, bool wrongPeerTest, bool wrongParentTest,
        SetupPreparation preparation, CancellationToken cancellation)
    {
        cancellation.ThrowIfCancellationRequested();
        Step="private-directory";
        string folder=Path.Combine(Path.GetTempPath(),"LingaaSys-Setup-Session-"+Guid.NewGuid().ToString("N"));
        string sid=WindowsIdentity.GetCurrent().User.Value;
        string directorySddl=Administrator?"O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)":"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;"+sid+")";
        var attributes=Security(directorySddl,out var descriptor);
        try {if(!CreateDirectory(folder,ref attributes))throw new IOException("SETUP_PRIVATE_DIRECTORY_FAILED");}
        finally {LocalFree(descriptor);}
        Process child=null;
        try
        {
            Step="extract-broker";
            string executable=Path.Combine(folder,"LingaaSysEnrollmentValidationBroker.exe");
            if(ResourceHash("setup.broker")!=BuildPins.BrokerBundleSha256)throw new InvalidOperationException("SETUP_BUNDLE_HASH_MISMATCH");
            using(var resource=Assembly.GetExecutingAssembly().GetManifestResourceStream("setup.broker"))
            using(var archive=new ZipArchive(resource,ZipArchiveMode.Read))
            foreach(var entry in archive.Entries)
            {
                string destination=Path.GetFullPath(Path.Combine(folder,entry.FullName));
                if(!destination.StartsWith(folder+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)||entry.FullName.EndsWith("/"))throw new IOException("SETUP_BUNDLE_PATH_REJECTED");
                Directory.CreateDirectory(Path.GetDirectoryName(destination));
                using var input=entry.Open();using var output=new FileStream(destination,FileMode.CreateNew,FileAccess.Write,FileShare.None);input.CopyTo(output);
            }
            string digest=Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(executable))).ToLowerInvariant();
            if(digest!=BuildPins.BrokerSha256)throw new InvalidOperationException("SETUP_BROKER_HASH_MISMATCH");
            string name="LingaaSys.Setup."+Guid.NewGuid().ToString("N");
            // Protected DACL, first instance, local-only and asynchronous byte pipe.
            Step="create-pipe";
            attributes=Security("D:P(A;;GA;;;SY)(A;;GA;;;"+sid+")",out descriptor);
            SafePipeHandle handle;
            try {handle=CreateNamedPipe(@"\\.\pipe\"+name,0x40080003,8,1,4096,4096,10000,ref attributes);}
            finally {LocalFree(descriptor);}
            if(handle.IsInvalid) {handle.Dispose();throw new IOException("SETUP_PIPE_FAILED");}
            using var pipe=new NamedPipeServerStream(PipeDirection.InOut,true,false,handle);
            var info=new ProcessStartInfo(executable) {UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true};
            info.ArgumentList.Add("--pipe");info.ArgumentList.Add(name);
            info.ArgumentList.Add("--parent-pid");info.ArgumentList.Add((Environment.ProcessId+(wrongParentTest?1:0)).ToString());
            Step="launch-broker";
            child=Process.Start(info);
            // No credential, nonce or environment secret is passed in argv.
            using var timeout=CancellationTokenSource.CreateLinkedTokenSource(cancellation);
            timeout.CancelAfter(20000);
            string result=null;
            try { await Transfer(timeout.Token); }
            catch(OperationCanceledException) when (!cancellation.IsCancellationRequested)
            { throw new IOException("SETUP_BROKER_TIMEOUT"); }
            return result;

            async Task Transfer(CancellationToken bounded)
            {
                Step="wait-connect";
                await pipe.WaitForConnectionAsync(bounded);
                Step="peer-check";
                if(!GetNamedPipeClientProcessId(pipe.SafePipeHandle,out uint peer)||peer!=(uint)(child.Id+(wrongPeerTest?1:0)))throw new IOException("SETUP_PEER_REJECTED");
                string requestId=Guid.NewGuid().ToString("N");
                byte[] request=JsonSerializer.SerializeToUtf8Bytes(preparation!=null?preparation.ToWire():new {protocol=1,operation="validate",api_base=Wizard.Api,authorization,request_id=requestId});
                if(request.Length>4096)throw new IOException("SETUP_FRAME_REJECTED");
                byte[] length=BitConverter.GetBytes(request.Length);
                Step="write-request";
                try {await pipe.WriteAsync(length,bounded);await pipe.WriteAsync(request,bounded);await pipe.FlushAsync(bounded);}
                finally {Array.Clear(request);authorization=null;}
                Step="read-response";
                await ExactRead(pipe,length,bounded);int size=BitConverter.ToInt32(length);
                if(size<=0||size>4096)throw new IOException("SETUP_FRAME_REJECTED");
                byte[] response=new byte[size];await ExactRead(pipe,response,bounded);
                using var parsed=JsonDocument.Parse(response);var root=parsed.RootElement;
                if(preparation!=null) result=preparation.ParseReply(root);
                else if(root.GetProperty("code").GetString()!="LAB_HANDOFF_VALIDATED"||root.GetProperty("request_id").GetString()!=requestId||root.GetProperty("installation_succeeded").GetBoolean()||root.GetProperty("enrollment_performed").GetBoolean())throw new IOException("SETUP_REPLY_REJECTED");
                if(preparation==null)result="LAB_HANDOFF_VALIDATED";
                Step="broker-exit";
                await child.WaitForExitAsync(bounded);if(child.ExitCode!=0)throw new IOException("SETUP_BROKER_REJECTED");
                if((await child.StandardOutput.ReadToEndAsync()).Length!=0)throw new IOException("SETUP_UNEXPECTED_OUTPUT");
                // stderr is not copied to UI or logs; broker emits only fixed diagnostics.
            }
        }
        finally
        {
            if(child!=null) {try {if(!child.HasExited)child.Kill(true);child.WaitForExit(5000);}catch(InvalidOperationException){}child.Dispose();}
            // Only files created in this owned random session folder; no Agent state.
            string temp=Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar);
            string leaf=Path.GetFileName(folder);
            if(Path.GetDirectoryName(folder)==temp&&leaf.StartsWith("LingaaSys-Setup-Session-")&&Guid.TryParseExact(leaf.Substring("LingaaSys-Setup-Session-".Length),"N",out _))
            { try {Directory.Delete(folder,true);}catch(IOException){} }
        }
    }
}
