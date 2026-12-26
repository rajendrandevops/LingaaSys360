using System.Text.Json;

internal static class BrokerSecuritySelfTest
{
    private static int Main(string[] args)
    {
        if (args.Length != 1) return 2;
        try
        {
            var output = Path.GetFullPath(args[0]);
            var temp = Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            if (!output.StartsWith(temp, StringComparison.OrdinalIgnoreCase)
                || !Directory.Exists(output) || Directory.EnumerateFileSystemEntries(output).Any()
                || (File.GetAttributes(output) & FileAttributes.ReparsePoint) != 0) return 2;
            var checks = BrokerImageLease.SelfTest(output).ToList();
            try { BrokerTrust.VerifySignature(Environment.ProcessPath!, new string('0', 64)); throw new Exception(); }
            catch (InvalidOperationException e) when (e.Message == "SETUP_SIGNATURE_UNTRUSTED")
            { checks.Add("native-winverifytrust-unsigned-refused"); }
            if (BrokerTrust.ProductionActivationEnabled) throw new Exception();
            checks.Add("production-activation-disabled");
            File.WriteAllText(Path.Combine(output, "results.json"), JsonSerializer.Serialize(new {
                checks, installationExecuted = false, nativeServiceQualified = false,
                productionReady = false
            }, new JsonSerializerOptions { WriteIndented = true }));
            return 0;
        }
        catch { Console.Error.WriteLine("SETUP_SECURITY_SELF_TEST_FAILED"); return 2; }
    }
}
