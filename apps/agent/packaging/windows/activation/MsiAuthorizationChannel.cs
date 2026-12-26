using System.Diagnostics;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;

// Separate from Wizard/unsigned validation IPC. Production host does not register
// this listener until protected deployment/native/PG qualification is complete.
internal interface IMsiDurableAuthority
{
    // Must call the durable permit producer and COMMIT before returning bytes.
    // Transport ACKs, MSI properties and local booleans cannot implement authority.
    byte[] Begin(NativeMsiContext context);
    void ObserveRecovery(NativeMsiContext context);
    void ObserveOutcome(NativeMsiContext context);
}

internal sealed record NativeMsiContext(char Stage, Guid Product, string Nonce, char Kind)
{
    internal static NativeMsiContext Parse(byte[] raw)
    {
        if(raw.Length!=222)throw new InvalidOperationException("MSI_FRAME_REJECTED");
        string text=new UnicodeEncoding(false,false,true).GetString(raw);
        var fields=text.Split('|');
        if(fields.Length!=6||fields[0].Length!=1||!"brc".Contains(fields[0][0])
            ||fields[1]!="N1"||!Guid.TryParseExact(fields[2],"B",out var product)
            ||fields[2]!="{"+product.ToString()+"}"||fields[3].Length!=64
            ||fields[3].Any(c=>!(c>='0'&&c<='9'||c>='a'&&c<='f'))
            ||fields[4].Length!=1||!"irpf".Contains(fields[4][0])
            ||fields[5]!="")
            throw new InvalidOperationException("MSI_FRAME_REJECTED");
        return new(fields[0][0],product,fields[3],fields[4][0]);
    }
}

internal static class MsiAuthorizationChannel
{
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetNamedPipeClientProcessId(Microsoft.Win32.SafeHandles.SafePipeHandle pipe,out uint pid);

    internal static void Authenticate(NamedPipeServerStream pipe,Process process,
        FileStream heldImage,string imageHash,string publisherHash)
    {
        string expected=Path.Combine(Environment.SystemDirectory,"msiexec.exe");
        if(process.HasExited||process.SessionId!=0||!GetNamedPipeClientProcessId(pipe.SafePipeHandle,out uint pid)
            ||pid!=process.Id||!StringComparer.OrdinalIgnoreCase.Equals(heldImage.Name,expected)
            ||!HeldImageIdentity.Matches(heldImage,process))
            throw new InvalidOperationException("MSI_PEER_REJECTED");
        BrokerTrust.VerifyAcl(expected,false);
        BrokerTrust.VerifySignature(expected,publisherHash);
        heldImage.Position=0;
        if(imageHash.Length!=64||!CryptographicOperations.FixedTimeEquals(SHA256.HashData(heldImage),Convert.FromHexString(imageHash)))
            throw new InvalidOperationException("MSI_IMAGE_REJECTED");
        bool system=false;
        pipe.RunAsClient(()=>{using var identity=WindowsIdentity.GetCurrent(true);system=identity?.IsSystem==true;});
        if(!system)throw new InvalidOperationException("MSI_PEER_REJECTED");
    }

    internal static async Task Handle(NamedPipeServerStream pipe,Process expectedProcess,
        FileStream heldImage,string imageHash,string publisherHash,
        IMsiDurableAuthority authority,BrokerAuditJournal journal,CancellationToken cancellation)
    {
        if(!BrokerTrust.ProductionActivationEnabled)
            throw new InvalidOperationException("MSI_NATIVE_QUALIFICATION_REQUIRED");
        // Pipe construction/protected first-instance DACL and deployment loader
        // are host-owned. No public factory or wire field enables this method.
        Authenticate(pipe,expectedProcess,heldImage,imageHash,publisherHash);
        using var timeout=CancellationTokenSource.CreateLinkedTokenSource(cancellation);
        timeout.CancelAfter(3000);
        byte[] size=new byte[4];await pipe.ReadExactlyAsync(size,timeout.Token);
        if(BitConverter.ToInt32(size)!=222)throw new InvalidOperationException("MSI_FRAME_REJECTED");
        byte[] frame=new byte[222];byte[] reply=Array.Empty<byte>();
        try
        {
            await pipe.ReadExactlyAsync(frame,timeout.Token);
            Authenticate(pipe,expectedProcess,heldImage,imageHash,publisherHash);
            var context=NativeMsiContext.Parse(frame);
            if(context.Stage=='b')
            {
                journal.BeginStart();
                reply=authority.Begin(context);
                if(reply.Length!=276)throw new InvalidOperationException("MSI_PERMIT_REJECTED");
                journal.Record("start_dispatched");
            }
            else
            {
                journal.Record(context.Stage=='r'?"recovery_required":"evidence_pending");
                if(context.Stage=='r')authority.ObserveRecovery(context);else authority.ObserveOutcome(context);
                // Observation ACK is not a permission to mutate. Native receipt
                // handlers never turn it into final installation success.
                reply=Encoding.ASCII.GetBytes("RECORDED");
            }
            await pipe.WriteAsync(BitConverter.GetBytes(reply.Length),timeout.Token);
            await pipe.WriteAsync(reply,timeout.Token);await pipe.FlushAsync(timeout.Token);
        }
        finally {Array.Clear(frame);Array.Clear(reply);}
    }
}
