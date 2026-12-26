using System.Text.Json;

// Stream must already be authenticated to a held, signed qualified worker.
// It is never obtained from a UI path or accepted by the validation broker.
internal sealed class CoordinatorWorkerBackend : IOperationalInstallBackend
{
    readonly Stream stream;
    readonly Guid attempt;
    readonly string nonce;
    readonly object sync=new();
    long sequence=1;
    internal CoordinatorWorkerBackend(Stream authenticatedWorker,Guid attempt,string nonce)
    {stream=authenticatedWorker;this.attempt=attempt;this.nonce=nonce;}
    string Exchange(string operation,Guid target,string? authorization=null)
    {
        lock(sync)
        {
            if(target!=attempt)throw new InvalidOperationException("SETUP_ATTEMPT_BINDING_CHANGED");
            byte[] frame=OperationalSetupClient.Request(operation,attempt,nonce,sequence,authorization);
            using var deadline=new CancellationTokenSource(30000);
            try
            {
                var request=OperationalRequest.Parse(frame,attempt,nonce,sequence,DateTimeOffset.UtcNow.ToUnixTimeSeconds());
                sequence++;
                stream.WriteAsync(BitConverter.GetBytes(frame.Length),deadline.Token).GetAwaiter().GetResult();
                stream.WriteAsync(frame,deadline.Token).GetAwaiter().GetResult();stream.FlushAsync(deadline.Token).GetAwaiter().GetResult();
                byte[] size=new byte[4];stream.ReadExactlyAsync(size,deadline.Token).GetAwaiter().GetResult();int length=BitConverter.ToInt32(size);
                if(length<=0||length>8192)throw new InvalidOperationException("SETUP_WORKER_FRAME_REJECTED");
                byte[] reply=new byte[length];stream.ReadExactlyAsync(reply,deadline.Token).GetAwaiter().GetResult();
                return OperationalSetupClient.ParseStatus(reply,request);
            }
            finally{Array.Clear(frame);}
        }
    }
    public void Start(Guid attempt,ReadOnlyMemory<char> authorization)
        =>Exchange("start",attempt,new string(authorization.Span));
    public string Status(Guid attempt)=>Exchange("status",attempt);
    public void Cancel(Guid attempt)=>Exchange("cancel",attempt);
}
