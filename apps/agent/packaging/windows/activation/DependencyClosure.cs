using System.Security.Cryptography;

// Policy must come from independently protected provisioning, never pipe JSON.
// This validates a declared static closure, not all possible dynamic/OS loads.
internal sealed class DependencyClosure : IDisposable
{
    internal sealed record Pin(string Name, string Sha256, string? PublisherSha256);
    private readonly List<FileStream> files = new();
    private DependencyClosure() { }

    internal static void ValidatePolicy(IReadOnlyList<Pin> policy)
    {
        if (policy.Count < 1 || policy.Count > 128)
            throw new InvalidOperationException("SETUP_DEPENDENCY_POLICY_REQUIRED");
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var pin in policy)
        {
            if (string.IsNullOrEmpty(pin.Name) || Path.GetFileName(pin.Name) != pin.Name
                || pin.Name.Contains(':') || pin.Name.Contains('/') || pin.Name.Contains('\\')
                || pin.Name is "." or ".." || !names.Add(pin.Name)
                || pin.Sha256.Length != 64 || !pin.Sha256.All(Uri.IsHexDigit))
                throw new InvalidOperationException("SETUP_DEPENDENCY_POLICY_REJECTED");
            bool metadata = pin.Name.EndsWith(".deps.json", StringComparison.OrdinalIgnoreCase)
                || pin.Name.EndsWith(".runtimeconfig.json", StringComparison.OrdinalIgnoreCase);
            if (!metadata && (pin.PublisherSha256 == null || pin.PublisherSha256.Length != 64
                || !pin.PublisherSha256.All(Uri.IsHexDigit)))
                throw new InvalidOperationException("SETUP_DEPENDENCY_PUBLISHER_REQUIRED");
        }
        if (!names.Contains("LingaaSysEnrollmentBroker.exe"))
            throw new InvalidOperationException("SETUP_DEPENDENCY_BROKER_REQUIRED");
    }

    internal static DependencyClosure Acquire(IReadOnlyList<Pin> policy)
    {
        // Copy immutable records before checks; caller owns no mutable roster here.
        var pins = policy.ToArray(); ValidatePolicy(pins);
        string root = BrokerTrust.ApprovedRoot;
        for (var dir = new DirectoryInfo(root); dir != null; dir = dir.Parent)
            BrokerTrust.VerifyAcl(dir.FullName, true);
        // Flat deployment only. Reject extra files/subdirectories, never traverse
        // unknown reparse directories or silently omit unlisted dependencies.
        var entries = Directory.GetFileSystemEntries(root);
        var expected = new HashSet<string>(pins.Select(p => p.Name), StringComparer.OrdinalIgnoreCase);
        if (entries.Length != pins.Length || entries.Any(p => !expected.Contains(Path.GetFileName(p))))
            throw new InvalidOperationException("SETUP_DEPENDENCY_CLOSURE_REJECTED");
        var result = new DependencyClosure();
        try
        {
            foreach (var pin in pins)
            {
                string path = Path.Combine(root, pin.Name);
                BrokerTrust.VerifyAcl(path, false);
                var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
                result.files.Add(stream);
                BrokerTrust.VerifyAcl(path, false);
                if (!CryptographicOperations.FixedTimeEquals(SHA256.HashData(stream), Convert.FromHexString(pin.Sha256)))
                    throw new InvalidOperationException("SETUP_DEPENDENCY_HASH_MISMATCH");
                if (pin.PublisherSha256 != null) BrokerTrust.VerifySignature(path, pin.PublisherSha256);
            }
            return result;
        }
        catch { result.Dispose(); throw; }
    }

    public void Dispose() { foreach (var file in files) file.Dispose(); files.Clear(); }
}
