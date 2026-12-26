using System.Security.Cryptography;

// A file lease, not a launcher or authority grant. Dependency closure, ancestor
// handle lifetime, elevation and cross-account IPC still require qualification.
internal sealed class BrokerImageLease : IDisposable
{
    private readonly FileStream image;
    private BrokerImageLease(FileStream image) { this.image = image; }

    internal static BrokerImageLease Acquire(string path, string imageSha256, string publisherSha256)
    {
        if (imageSha256.Length != 64 || !imageSha256.All(Uri.IsHexDigit))
            throw new InvalidOperationException("SETUP_IMAGE_PIN_REQUIRED");
        // Reject unprotected paths before opening; never repair their ACLs.
        BrokerTrust.VerifyExecutable(path, publisherSha256);
        var stream = LockImage(path);
        try
        {
            // Recheck under the lease. Keep it alive until the future caller's
            // reviewed launch and child identity handshake have both completed.
            BrokerTrust.VerifyExecutable(path, publisherSha256);
            if (!CryptographicOperations.FixedTimeEquals(
                SHA256.HashData(stream), Convert.FromHexString(imageSha256)))
                throw new InvalidOperationException("SETUP_IMAGE_PIN_MISMATCH");
            return new BrokerImageLease(stream);
        }
        catch { stream.Dispose(); throw; }
    }

    private static FileStream LockImage(string path) =>
        new(path, FileMode.Open, FileAccess.Read, FileShare.Read);

    public void Dispose() { image.Dispose(); }

    internal void VerifyOwnedChild(System.Diagnostics.Process child)
    {
        if (!HeldImageIdentity.Matches(image, child))
            throw new InvalidOperationException("SETUP_CHILD_IMAGE_MISMATCH");
    }

    // Only newly created synthetic files under a task-owned test directory.
    internal static string[] SelfTest(string output)
    {
        var path = Path.Combine(output, "synthetic-image.bin");
        using (var initial = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            initial.Write(new byte[] { 1, 2, 3 });
        var checks = new List<string>();
        using (var lease = LockImage(path))
        {
            try { using var write = new FileStream(path, FileMode.Open, FileAccess.Write, FileShare.ReadWrite); throw new Exception("write allowed"); }
            catch (IOException) { checks.Add("leased-image-write-refused"); }
            try { File.Delete(path); throw new Exception("delete allowed"); }
            catch (IOException) { checks.Add("leased-image-delete-refused"); }
            using var reader = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            if (reader.Length != 3) throw new Exception();
            checks.Add("leased-image-read-allowed");
        }
        using (var write = new FileStream(path, FileMode.Open, FileAccess.Write, FileShare.None))
            write.WriteByte(4);
        checks.Add("lease-disposed-releases-file");
        using (var self = System.Diagnostics.Process.GetCurrentProcess())
        using (var selfImage = LockImage(Environment.ProcessPath!))
        using (var wrongImage = LockImage(path))
        {
            if (!HeldImageIdentity.Matches(selfImage, self) || HeldImageIdentity.Matches(wrongImage, self))
                throw new Exception();
            checks.Add("kernel-process-image-matches-held-file");
            checks.Add("different-held-file-rejected");
        }
        try { using var invalid = Acquire(path, "", ""); throw new Exception(); }
        catch (InvalidOperationException e) when (e.Message == "SETUP_IMAGE_PIN_REQUIRED")
        { checks.Add("missing-image-pin-refused"); }
        try { using var invalid = Acquire(path, new string('0', 64), new string('0', 64)); throw new Exception(); }
        catch (InvalidOperationException e) when (e.Message == "SETUP_PROTECTED_PATH_REQUIRED")
        { checks.Add("synthetic-unprotected-image-refused"); }
        return checks.ToArray();
    }
}
