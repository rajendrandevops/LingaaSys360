using System.Diagnostics;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.Json;
using Microsoft.Win32.SafeHandles;

internal interface IOperationalInstallBackend
{
    // Trusted composition must bind these to InstallerBackend/NativeSetupOperations
    // and durable server start decisions. Never implement with a client boolean.
    void Start(Guid attempt, ReadOnlyMemory<char> authorization);
    string Status(Guid attempt);
    void Cancel(Guid attempt);
}

internal sealed record BrokerSessionBinding(Process UiProcess,string UserSid,string LogonSid,
    int SessionId,string UiImage,string UiSha256,string UiPublisher,Guid Attempt,string Nonce);

internal sealed class BrokerAuditJournal : IDisposable
{
    readonly FileStream stream;
    readonly Guid attempt;
    long sequence;
    bool started;
    internal BrokerAuditJournal(string path,Guid attempt,Action<string> verifyProtectedRoot)
    {
        verifyProtectedRoot(Path.GetDirectoryName(Path.GetFullPath(path))!);
        this.attempt=attempt;
        // Exclusive persistent file; never truncates/reuses an existing attempt.
        stream=new FileStream(path,FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None,
            4096,FileOptions.WriteThrough);
        Record("reserved");
    }
    internal void BeginStart()
    {
        if(started)throw new InvalidOperationException("SETUP_START_REPLAYED");
        Record("start_intent");started=true;
    }
    internal void Record(string phase)
    {
        if(sequence>=256||!(new[]{"reserved","start_intent","start_dispatched","cancel_requested",
            "recovery_required","evidence_pending"}).Contains(phase))
            throw new InvalidOperationException("SETUP_AUDIT_REJECTED");
        byte[] body=JsonSerializer.SerializeToUtf8Bytes(new {attempt_id=attempt,sequence=sequence++,
            phase,observed_at=DateTimeOffset.UtcNow.ToUnixTimeSeconds()});
        stream.Write(body);stream.WriteByte(10);stream.Flush(true);
    }
    internal static string InspectForRecovery(string path,Guid attempt,Action<string> verifyProtectedRoot)
    {
        verifyProtectedRoot(Path.GetDirectoryName(Path.GetFullPath(path))!);
        using var input=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read);
        if(input.Length==0||input.Length>65536)throw new InvalidOperationException("SETUP_AUDIT_REJECTED");
        byte[] bytes=new byte[(int)input.Length];input.ReadExactly(bytes);
        if(bytes[^1]!=10)throw new InvalidOperationException("SETUP_AUDIT_RECOVERY_REQUIRED");
        string last="";long sequence=0;
        foreach(string line in System.Text.Encoding.UTF8.GetString(bytes).Split('\n',StringSplitOptions.RemoveEmptyEntries))
        {
            using var document=JsonDocument.Parse(line);var record=document.RootElement;
            var fields=new HashSet<string>{"attempt_id","sequence","phase","observed_at"};
            foreach(var property in record.EnumerateObject())if(!fields.Remove(property.Name))throw new InvalidOperationException("SETUP_AUDIT_REJECTED");
            if(fields.Count!=0||record.GetProperty("attempt_id").GetGuid()!=attempt
                ||record.GetProperty("sequence").GetInt64()!=sequence++||sequence>256)
                throw new InvalidOperationException("SETUP_AUDIT_REJECTED");
            last=record.GetProperty("phase").GetString()!;
            if(!(new[]{"reserved","start_intent","start_dispatched","cancel_requested","recovery_required","evidence_pending"}).Contains(last))
                throw new InvalidOperationException("SETUP_AUDIT_REJECTED");
        }
        return last; // Inspection only; never a resume/execution authority.
    }
    public void Dispose()=>stream.Dispose();
}

internal static class OperationalBrokerHost
{
    [StructLayout(LayoutKind.Sequential)] struct SA {public int Length;public IntPtr Descriptor;public int Inherit;}
    [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool ConvertStringSecurityDescriptorToSecurityDescriptor(string sddl,uint revision,out IntPtr descriptor,out uint size);
    [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr value);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern SafePipeHandle CreateNamedPipe(string name,uint access,uint mode,uint instances,
        uint output,uint input,uint timeout,ref SA security);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetNamedPipeClientProcessId(SafePipeHandle pipe,out uint pid);
    [DllImport("advapi32.dll",SetLastError=true)]
    static extern bool GetTokenInformation(SafeAccessTokenHandle token,int kind,out uint value,int length,out int returned);

    internal static bool TokenIsElevated()
    {
        using var identity=WindowsIdentity.GetCurrent();
        if(!GetTokenInformation(identity.AccessToken,20,out uint elevated,4,out int size)||size!=4)
            throw new InvalidOperationException("SETUP_TOKEN_QUERY_FAILED");
        return elevated!=0;
    }
    internal static void RequireElevation()
    {
        if(!TokenIsElevated())throw new InvalidOperationException("SETUP_ELEVATION_REQUIRED");
    }

    internal static NamedPipeServerStream CreatePrivatePipe(string name,string callerSid)
    {
        if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"\ALingaaSys\.Operational\.[0-9a-f]{32}\z"))
            throw new InvalidOperationException("SETUP_PIPE_NAME_REJECTED");
        var sid=new SecurityIdentifier(callerSid);
        if(!ConvertStringSecurityDescriptorToSecurityDescriptor("D:P(A;;GA;;;SY)(A;;GA;;;"+sid.Value+")",1,out var descriptor,out _))
            throw new InvalidOperationException("SETUP_PIPE_ACL_FAILED");
        SafePipeHandle handle;
        try
        {
            var security=new SA{Length=Marshal.SizeOf<SA>(),Descriptor=descriptor};
            handle=CreateNamedPipe(@"\\.\pipe\"+name,0x40080003,8,1,8192,8192,10000,ref security);
        }
        finally{LocalFree(descriptor);}
        if(handle.IsInvalid){handle.Dispose();throw new InvalidOperationException("SETUP_PIPE_FAILED");}
        return new NamedPipeServerStream(PipeDirection.InOut,true,false,handle);
    }

    internal static void Authenticate(NamedPipeServerStream pipe,BrokerSessionBinding binding)
    {
        if(!GetNamedPipeClientProcessId(pipe.SafePipeHandle,out uint pid)||pid!=binding.UiProcess.Id
            ||binding.UiProcess.HasExited||binding.UiProcess.SessionId!=binding.SessionId)
            throw new InvalidOperationException("SETUP_CALLER_REJECTED");
        bool tokenMatches=false;
        pipe.RunAsClient(()=>{
            using var identity=WindowsIdentity.GetCurrent(true);
            tokenMatches=identity!=null&&identity.User?.Value==binding.UserSid
                &&identity.Groups!=null&&identity.Groups.Any(g=>g.Value==binding.LogonSid);
        });
        if(!tokenMatches)throw new InvalidOperationException("SETUP_CALLER_REJECTED");
        BrokerTrust.VerifyAcl(binding.UiImage,false);
        for(var parent=new DirectoryInfo(Path.GetDirectoryName(binding.UiImage)!);parent!=null;parent=parent.Parent)
            BrokerTrust.VerifyAcl(parent.FullName,true);
        using var image=new FileStream(binding.UiImage,FileMode.Open,FileAccess.Read,FileShare.Read);
        BrokerTrust.VerifySignature(binding.UiImage,binding.UiPublisher);
        if(!Convert.ToHexString(SHA256.HashData(image)).Equals(binding.UiSha256,StringComparison.OrdinalIgnoreCase)
            ||!HeldImageIdentity.Matches(image,binding.UiProcess))
            throw new InvalidOperationException("SETUP_CALLER_IMAGE_REJECTED");
    }

    internal static object Dispatch(OperationalRequest request,IOperationalInstallBackend backend,BrokerAuditJournal journal)
    {
        switch(request.Operation)
        {
            case "start":
                journal.BeginStart();
                char[] secret=request.Authorization!.ToCharArray();
                try{backend.Start(request.Attempt,secret);journal.Record("start_dispatched");}
                catch{journal.Record("recovery_required");throw new InvalidOperationException("SETUP_START_UNCERTAIN");}
                finally{Array.Clear(secret);}
                break;
            case "cancel":journal.Record("cancel_requested");backend.Cancel(request.Attempt);break;
            case "status":break;
            default:throw new InvalidOperationException("SETUP_OPERATION_REJECTED");
        }
        string phase=backend.Status(request.Attempt);
        if(!(new[]{"reserved","msi_intent","enrollment_intent","service_configuration_intent",
            "service_start_intent","evidence_intent","automatic_start_intent","recovery_required",
            "evidence_pending","cancelled","blocked","reboot_required"}).Contains(phase))
            throw new InvalidOperationException("SETUP_BACKEND_STATUS_REJECTED");
        return new {protocol=3,attempt_id=request.Attempt,request_id=request.RequestId,
            nonce=request.Nonce,sequence=request.Sequence,phase,installation_succeeded=false};
    }

    internal static async Task Serve(NamedPipeServerStream pipe,BrokerSessionBinding binding,
        IOperationalInstallBackend backend,BrokerAuditJournal journal,CancellationToken shutdown)
    {
        RequireElevation();
        await pipe.WaitForConnectionAsync(shutdown);Authenticate(pipe,binding);
        for(long sequence=1;sequence<=64;sequence++)
        {
            using var timeout=CancellationTokenSource.CreateLinkedTokenSource(shutdown);timeout.CancelAfter(30000);
            byte[] size=new byte[4];await pipe.ReadExactlyAsync(size,timeout.Token);
            int length=BitConverter.ToInt32(size);
            if(length<=0||length>8192)throw new InvalidOperationException("SETUP_FRAME_REJECTED");
            byte[] raw=new byte[length];
            try
            {
                await pipe.ReadExactlyAsync(raw,timeout.Token);Authenticate(pipe,binding);
                var request=OperationalRequest.Parse(raw,binding.Attempt,binding.Nonce,sequence,DateTimeOffset.UtcNow.ToUnixTimeSeconds());
                byte[] reply=JsonSerializer.SerializeToUtf8Bytes(Dispatch(request,backend,journal));
                await pipe.WriteAsync(BitConverter.GetBytes(reply.Length),timeout.Token);
                await pipe.WriteAsync(reply,timeout.Token);await pipe.FlushAsync(timeout.Token);
            }
            finally{Array.Clear(raw);}
        }
    }

    internal static void RequireQualifiedDeployment()
    {
        // No CLI flag, JSON property, environment override or unsigned bridge can
        // replace signing/native/PG qualification. A reviewed loader is missing.
        if(!BrokerTrust.ProductionActivationEnabled)
            throw new InvalidOperationException("SETUP_NATIVE_QUALIFICATION_REQUIRED");
        RequireElevation();
        throw new InvalidOperationException("SETUP_DURABLE_BACKEND_COMPOSITION_REQUIRED");
    }

    private static int Main(string[] args)
    {
        if(args.Length!=1||args[0]!="--serve")return 2;
        try{RequireQualifiedDeployment();return 3;}
        catch{Console.Error.WriteLine("SETUP_OPERATIONAL_HOST_UNAVAILABLE");return 3;}
    }
}
