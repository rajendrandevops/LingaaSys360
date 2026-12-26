using System.Diagnostics;
using System.IO.Pipes;
using System.Security.Principal;
using System.Text.Json;

internal static class Phase2LSecuritySelfTest
{
    sealed class Backend : IOperationalInstallBackend
    {
        internal char[]? Buffer; internal int Starts;
        internal string Phase="evidence_pending";
        public void Start(Guid attempt,ReadOnlyMemory<char> authorization)
        {Starts++;System.Runtime.InteropServices.MemoryMarshal.TryGetArray(authorization,out ArraySegment<char> array);Buffer=array.Array;}
        public string Status(Guid attempt)=>Phase;
        public void Cancel(Guid attempt){}
    }
    private static async Task<int> Main(string[] args)
    {
        if(args.Length!=1)return 2;
        try
        {
            string output=Path.GetFullPath(args[0]);
            string temp=Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
            if(!output.StartsWith(temp,StringComparison.OrdinalIgnoreCase)||!Directory.Exists(output)
                ||Directory.EnumerateFileSystemEntries(output).Any())return 2;
            var checks=new List<string>();
            void Check(bool value,string name){if(!value)throw new Exception(name);checks.Add(name);}
            void Refuse(Action action,string name){bool refused=false;try{action();}catch{refused=true;}Check(refused,name);}
            Refuse(OperationalBrokerHost.RequireQualifiedDeployment,"deployment-gate-refuses-activation");
            if(!OperationalBrokerHost.TokenIsElevated())Refuse(OperationalBrokerHost.RequireElevation,"native-non-elevated-token-refused");
            else checks.Add("native-elevation-observed-no-operation");
            bool unsigned=false;try{BrokerTrust.VerifySignature(Environment.ProcessPath!,new string('0',64));}
            catch(InvalidOperationException e) when(e.Message=="SETUP_SIGNATURE_UNTRUSTED"){unsigned=true;}
            Check(unsigned,"native-unsigned-host-signature-refused");
            Refuse(()=>OperationalBrokerLauncher.Launch("", "",Array.Empty<DependencyClosure.Pin>()),"elevation-refused-before-launch");
            Refuse(()=>ApprovedPackageLease.Acquire(Path.Combine(output,"fake.msi"),new string('a',64),new string('b',64)),"temporary-package-refused");
            Guid attempt=Guid.NewGuid();string nonce=Guid.NewGuid().ToString("N");long now=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            string token="SYNTHETIC_"+new string('X',40);
            byte[] raw=OperationalSetupClient.Request("start",attempt,nonce,1,token);
            var request=OperationalRequest.Parse(raw,attempt,nonce,1,now);
            Check(!request.ToString().Contains(token),"request-diagnostic-redacted");
            Refuse(()=>OperationalRequest.Parse(raw,attempt,nonce,2,now),"replayed-sequence-refused");
            Refuse(()=>OperationalRequest.Parse(raw,attempt,"wrong",1,now),"wrong-nonce-refused");
            Refuse(()=>OperationalRequest.Parse(raw,Guid.NewGuid(),nonce,1,now),"wrong-attempt-refused");
            Refuse(()=>OperationalRequest.Parse(raw,attempt,nonce,1,now+40),"expired-frame-refused");
            string json=System.Text.Encoding.UTF8.GetString(raw);
            Refuse(()=>OperationalRequest.Parse(System.Text.Encoding.UTF8.GetBytes(json.Replace("\"protocol\":3","\"protocol\":3,\"protocol\":3")),attempt,nonce,1,now),"duplicate-field-refused");
            Refuse(()=>OperationalRequest.Parse(OperationalSetupClient.Request("status",attempt,nonce,1),attempt,nonce,1,now-20),"future-frame-refused");
            string audit=Path.Combine(output,"synthetic-operation.jsonl");var backend=new Backend();
            using(var journal=new BrokerAuditJournal(audit,attempt,_=>{}))
            {
                object reply=OperationalBrokerHost.Dispatch(request,backend,journal);
                Check(backend.Starts==1&&backend.Buffer!.All(c=>c=='\0'),"handoff-char-buffer-cleared");
                byte[] replyBytes=JsonSerializer.SerializeToUtf8Bytes(reply);
                Check(OperationalSetupClient.ParseStatus(replyBytes,request)=="evidence_pending","typed-progress-never-success");
                backend.Phase="reboot_required";var status=request with {Operation="status",Authorization=null,Sequence=2};
                Check(OperationalSetupClient.ParseStatus(JsonSerializer.SerializeToUtf8Bytes(OperationalBrokerHost.Dispatch(status,backend,journal)),status)=="reboot_required","reboot-status-preserved");
                backend.Phase="evidence_pending";
                Refuse(()=>OperationalSetupClient.ParseStatus(System.Text.Encoding.UTF8.GetBytes(System.Text.Encoding.UTF8.GetString(replyBytes).Replace("\"installation_succeeded\":false","\"installation_succeeded\":true")),request),"forged-completion-refused");
                Refuse(()=>OperationalBrokerHost.Dispatch(request,backend,journal),"durable-start-replay-refused");
            }
            Check(!File.ReadAllText(audit).Contains(token),"journal-does-not-contain-token");
            Check(BrokerAuditJournal.InspectForRecovery(audit,attempt,_=>{})=="start_dispatched","journal-recovery-inspection");
            Refuse(()=>new BrokerAuditJournal(audit,attempt,_=>{}),"restart-cannot-overwrite-attempt");
            File.AppendAllText(audit,"{");
            Refuse(()=>BrokerAuditJournal.InspectForRecovery(audit,attempt,_=>{}),"torn-journal-fails-closed");
            using(var identity=WindowsIdentity.GetCurrent())
            using(var process=Process.GetCurrentProcess())
            {
                string pipeName="LingaaSys.Operational."+Guid.NewGuid().ToString("N");
                using var pipe=OperationalBrokerHost.CreatePrivatePipe(pipeName,identity.User!.Value);
                Refuse(()=>OperationalBrokerHost.CreatePrivatePipe(pipeName,identity.User.Value),"native-first-instance-refusal");
                using var client=new NamedPipeClientStream(".",pipeName,PipeDirection.InOut,PipeOptions.Asynchronous,TokenImpersonationLevel.Impersonation);
                using var timeout=new CancellationTokenSource(5000);
                await Task.WhenAll(client.ConnectAsync(timeout.Token),pipe.WaitForConnectionAsync(timeout.Token));
                var wrong=new BrokerSessionBinding(process,"S-1-5-18","S-1-5-5-0-0",process.SessionId,
                    Environment.ProcessPath!,new string('a',64),new string('b',64),attempt,nonce);
                bool callerRejected=false;try{OperationalBrokerHost.Authenticate(pipe,wrong);}
                catch(InvalidOperationException e) when(e.Message=="SETUP_CALLER_REJECTED"){callerRejected=true;}
                Check(callerRejected,"native-impersonated-caller-mismatch-refused");
            }
            Check(!OperationalSetupClient.Available,"wizard-operational-mode-disabled");
            Array.Clear(raw);
            File.WriteAllText(Path.Combine(output,"results.json"),JsonSerializer.Serialize(new {checks,
                nativeInstall=false,crossAccountPositiveQualified=false,productionReady=false},new JsonSerializerOptions{WriteIndented=true}));
            return 0;
        }
        catch{Console.Error.WriteLine("SETUP_HOST_TEST_FAILED");return 2;}
    }
}
