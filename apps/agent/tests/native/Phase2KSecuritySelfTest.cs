using System.Text.Json;

internal static class Phase2KSecuritySelfTest
{
    private static int Main(string[] args)
    {
        if(args.Length!=1)return 2;
        try
        {
            string output=Path.GetFullPath(args[0]);
            string temp=Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
            if(!output.StartsWith(temp,StringComparison.OrdinalIgnoreCase)||!Directory.Exists(output)
                ||Directory.EnumerateFileSystemEntries(output).Any()
                ||(File.GetAttributes(output)&FileAttributes.ReparsePoint)!=0)return 2;
            var checks=BrokerImageLease.SelfTest(output).ToList();
            var valid=new DependencyClosure.Pin("LingaaSysEnrollmentBroker.exe",new string('a',64),new string('b',64));
            DependencyClosure.ValidatePolicy(new[]{valid});checks.Add("dependency-policy-shape-only");
            var cases=new Dictionary<string,DependencyClosure.Pin[]> {
                ["missing-policy"]=Array.Empty<DependencyClosure.Pin>(),
                ["path-escape"]=new[]{valid with {Name="../broker.exe"}},
                ["alternate-stream"]=new[]{valid with {Name="broker.exe:stream"}},
                ["duplicate-name"]=new[]{valid,valid with {Name=valid.Name.ToUpperInvariant()}},
                ["unsigned-code-policy"]=new[]{valid with {PublisherSha256=null}},
                ["bad-hash"]=new[]{valid with {Sha256="bad"}},
                ["missing-main-image"]=new[]{valid with {Name="dependency.dll"}},
            };
            foreach(var pair in cases)
            {
                bool refused=false;try{DependencyClosure.ValidatePolicy(pair.Value);}catch(InvalidOperationException){refused=true;}
                if(!refused)throw new Exception();checks.Add("dependency-"+pair.Key+"-refused");
            }
            try{BrokerTrust.VerifySignature(Environment.ProcessPath!,new string('0',64));throw new Exception();}
            catch(InvalidOperationException e) when(e.Message=="SETUP_SIGNATURE_UNTRUSTED")
            {checks.Add("native-winverifytrust-unsigned-refused");}
            if(BrokerTrust.ProductionActivationEnabled)throw new Exception();checks.Add("activation-disabled");
            File.WriteAllText(Path.Combine(output,"results.json"),JsonSerializer.Serialize(new {
                checks,installationExecuted=false,nativeServiceQualified=false,productionReady=false,
                positivePublisherOrDependencyAcquisitionQualified=false
            },new JsonSerializerOptions{WriteIndented=true}));
            return 0;
        }
        catch{Console.Error.WriteLine("SETUP_SECURITY_TEST_REFUSED");return 2;}
    }
}
