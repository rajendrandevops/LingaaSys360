using System.Diagnostics;

// Only trusted bootstrap composition may supply these pins. This method is NOT
// called by the unsigned validation bridge or by a wire-provided enable flag.
internal sealed class OperationalBrokerLauncher : IDisposable
{
    readonly BrokerImageLease image;
    readonly DependencyClosure dependencies;
    internal Process Child { get; }
    private OperationalBrokerLauncher(Process child,BrokerImageLease image,DependencyClosure dependencies)
    {Child=child;this.image=image;this.dependencies=dependencies;}

    internal static OperationalBrokerLauncher Launch(string imageSha256,string publisherSha256,
        IReadOnlyList<DependencyClosure.Pin> roster)
    {
        OperationalBrokerHost.RequireQualifiedDeployment();
        string path=Path.Combine(BrokerTrust.ApprovedRoot,"LingaaSysEnrollmentBroker.exe");
        var closure=DependencyClosure.Acquire(roster);
        BrokerImageLease? lease=null;Process? child=null;
        try
        {
            lease=BrokerImageLease.Acquire(path,imageSha256,publisherSha256);
            var start=new ProcessStartInfo(path){UseShellExecute=true,Verb="runas"};
            start.ArgumentList.Add("--serve"); // Public operation only; no credentials/nonce in argv.
            child=Process.Start(start)??throw new InvalidOperationException("SETUP_ELEVATION_CANCELLED");
            lease.VerifyOwnedChild(child);
            return new(child,lease,closure);
        }
        catch{child?.Dispose();lease?.Dispose();closure.Dispose();throw;}
    }
    public void Dispose()
    {
        // Disconnect must not kill a broker, active MSI or destroy recovery state.
        Child.Dispose();image.Dispose();dependencies.Dispose();
    }
}
