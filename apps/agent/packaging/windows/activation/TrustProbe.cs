using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Security.Principal;
using System.Text.Json;

// Read-only, never executes the subject. NOT an elevated installer/broker host.
internal static class BrokerTrust
{
    [StructLayout(LayoutKind.Sequential)] private struct GuidValue
    {
        public uint A; public ushort B, C;
        [MarshalAs(UnmanagedType.ByValArray, SizeConst = 8)] public byte[] D;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] private struct FileInfoNative
    {
        public uint Size; public string Path; public IntPtr Handle, KnownSubject;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] private struct TrustData
    {
        public uint Size; public IntPtr Callback, Client; public uint UI, Revocation, Choice;
        public IntPtr File; public uint State; public IntPtr StateData;
        public string? URL; public uint Flags, Context; public IntPtr SignatureSettings;
    }
    [DllImport("wintrust.dll", ExactSpelling = true)]
    private static extern int WinVerifyTrust(IntPtr window, ref GuidValue action, ref TrustData data);

    internal static bool ProductionActivationEnabled => false;
    internal static string ApprovedRoot => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "LingaaSys360", "InstallerBroker");

    internal static void VerifySignature(string path, string certificateSha256)
    {
        if (certificateSha256.Length != 64 || !certificateSha256.All(Uri.IsHexDigit))
            throw new InvalidOperationException("SETUP_PUBLISHER_POLICY_REQUIRED");
        var action = new GuidValue { A = 0x00aac56b, B = 0xcd44, C = 0x11d0,
            D = new byte[] { 0x8c, 0xc2, 0x00, 0xc0, 0x4f, 0xc2, 0x95, 0xee } };
        var file = new FileInfoNative { Size = (uint)Marshal.SizeOf<FileInfoNative>(), Path = path };
        IntPtr pointer = Marshal.AllocHGlobal(Marshal.SizeOf<FileInfoNative>());
        var data = new TrustData { Size = (uint)Marshal.SizeOf<TrustData>(), UI = 2,
            Revocation = 1, Choice = 1, File = pointer, State = 1,
            // Chain except root + cached-only retrieval. Offline unknown trust fails;
            // production still needs its separately qualified fresh revocation policy.
            Flags = 0x80 | 0x1000 | 0x2000 };
        try
        {
            Marshal.StructureToPtr(file, pointer, false);
            if (WinVerifyTrust(IntPtr.Zero, ref action, ref data) != 0)
                throw new InvalidOperationException("SETUP_SIGNATURE_UNTRUSTED");
#pragma warning disable SYSLIB0057
            using var certificate = new X509Certificate2(X509Certificate.CreateFromSignedFile(path));
#pragma warning restore SYSLIB0057
            if (!Convert.ToHexString(SHA256.HashData(certificate.RawData)).Equals(
                certificateSha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("SETUP_PUBLISHER_MISMATCH");
        }
        finally
        {
            data.State = 2; WinVerifyTrust(IntPtr.Zero, ref action, ref data);
            Marshal.DestroyStructure<FileInfoNative>(pointer); Marshal.FreeHGlobal(pointer);
        }
    }

    internal static void VerifyAcl(string path, bool directory)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidOperationException("SETUP_REPARSE_REJECTED");
        FileSystemSecurity acl = directory ? new DirectoryInfo(path).GetAccessControl()
            : new FileInfo(path).GetAccessControl();
        var trusted = new HashSet<string> { "S-1-5-18", "S-1-5-32-544",
            ((SecurityIdentifier)new NTAccount("NT SERVICE", "TrustedInstaller").Translate(typeof(SecurityIdentifier))).Value };
        var owner = acl.GetOwner(typeof(SecurityIdentifier)) as SecurityIdentifier;
        if (owner == null || !trusted.Contains(owner.Value))
            throw new InvalidOperationException("SETUP_OWNER_UNTRUSTED");
        var raw = new RawSecurityDescriptor(acl.GetSecurityDescriptorBinaryForm(), 0);
        if (raw.DiscretionaryAcl == null || raw.DiscretionaryAcl.Count == 0)
            throw new InvalidOperationException("SETUP_DACL_REQUIRED");
        // Callback/object ACEs require a separate review; do not silently omit them.
        foreach (GenericAce ace in raw.DiscretionaryAcl)
            if (ace.AceType != AceType.AccessAllowed && ace.AceType != AceType.AccessDenied)
                throw new InvalidOperationException("SETUP_ACL_TYPE_UNQUALIFIED");
        var write = FileSystemRights.Write | FileSystemRights.Delete | FileSystemRights.DeleteSubdirectoriesAndFiles
            | FileSystemRights.ChangePermissions | FileSystemRights.TakeOwnership;
        foreach (FileSystemAccessRule rule in acl.GetAccessRules(true, true, typeof(SecurityIdentifier)))
        {
            if ((rule.PropagationFlags & PropagationFlags.InheritOnly) != 0) continue;
            if (rule.AccessControlType == AccessControlType.Allow &&
                !trusted.Contains(((SecurityIdentifier)rule.IdentityReference).Value) &&
                ((rule.FileSystemRights & write) != 0 ||
                 ((uint)rule.FileSystemRights & 0x50000000) != 0))
                throw new InvalidOperationException("SETUP_WRITABLE_CODE_REJECTED");
        }
    }

    internal static void VerifyExecutable(string path, string certificateSha256)
    {
        var full = Path.GetFullPath(path);
        var expected = Path.Combine(ApprovedRoot, "LingaaSysEnrollmentBroker.exe");
        if (!Path.IsPathFullyQualified(path) || !full.Equals(expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("SETUP_PROTECTED_PATH_REQUIRED");
        // No gap at a writable ancestor. Query only, never fixes ACLs/ownership.
        VerifyAcl(full, false);
        for (var dir = new DirectoryInfo(Path.GetDirectoryName(full)!); dir != null; dir = dir.Parent)
            VerifyAcl(dir.FullName, true);
        VerifySignature(full, certificateSha256);
    }
}

internal static class Program
{
    private static int Main(string[] args)
    {
        // No arbitrary inspect/launch argument and no operational activation.
        if (args.Length != 2 || args[0] != "--self-test") return 2;
        try
        {
            var passed = new List<string>();
            if (BrokerTrust.ProductionActivationEnabled) throw new Exception();
            passed.Add("production-activation-disabled");
            try { BrokerTrust.VerifyExecutable(Path.Combine(Path.GetTempPath(), "broker.exe"), new string('0', 64)); throw new Exception(); }
            catch (InvalidOperationException e) when (e.Message == "SETUP_PROTECTED_PATH_REQUIRED")
            { passed.Add("temporary-code-path-rejected"); }
            // Only inspect this newly built unsigned test executable, not installed Agent files.
            try { BrokerTrust.VerifySignature(Environment.ProcessPath!, new string('0', 64)); throw new Exception(); }
            catch (InvalidOperationException e) when (e.Message == "SETUP_SIGNATURE_UNTRUSTED")
            { passed.Add("real-winverifytrust-unsigned-rejected"); }
            try { BrokerTrust.VerifySignature(Environment.ProcessPath!, ""); throw new Exception(); }
            catch (InvalidOperationException e) when (e.Message == "SETUP_PUBLISHER_POLICY_REQUIRED")
            { passed.Add("missing-publisher-policy-rejected"); }
            // The output directory must already exist; this test only writes its own result.
            var output = Path.GetFullPath(args[1]);
            var temp = Path.GetFullPath(Path.GetTempPath());
            if (!output.StartsWith(temp, StringComparison.OrdinalIgnoreCase) || !Directory.Exists(output)) return 2;
            File.WriteAllText(Path.Combine(output, "trust-tests.json"), JsonSerializer.Serialize(new {
                passed, productionReady = false, installation = false, serviceAccess = false,
                note = "No approved signed/protected broker available; positive trust unqualified."
            }));
            return 0;
        }
        catch { Console.Error.WriteLine("SETUP_TRUST_TEST_REFUSED"); return 2; }
    }
}
