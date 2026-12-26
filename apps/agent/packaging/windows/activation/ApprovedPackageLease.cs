using System.Security.Cryptography;

// Trusted deployment policy supplies path/pins, never an installation message.
internal sealed class ApprovedPackageLease : IDisposable
{
    readonly FileStream file;
    private ApprovedPackageLease(FileStream file){this.file=file;}
    internal static ApprovedPackageLease Acquire(string path,string digest,string publisher)
    {
        string full=Path.GetFullPath(path);
        string root=Path.Combine(Path.GetDirectoryName(BrokerTrust.ApprovedRoot)!,"InstallerPackages")+Path.DirectorySeparatorChar;
        if(!Path.IsPathFullyQualified(path)||!full.StartsWith(root,StringComparison.OrdinalIgnoreCase)
            ||!Path.GetExtension(full).Equals(".msi",StringComparison.OrdinalIgnoreCase)
            ||digest.Length!=64||!digest.All(Uri.IsHexDigit))
            throw new InvalidOperationException("SETUP_PACKAGE_POLICY_REQUIRED");
        BrokerTrust.VerifyAcl(full,false);
        for(var directory=new DirectoryInfo(Path.GetDirectoryName(full)!);directory!=null;directory=directory.Parent)
            BrokerTrust.VerifyAcl(directory.FullName,true);
        var file=new FileStream(full,FileMode.Open,FileAccess.Read,FileShare.Read);
        try
        {
            if(file.Length<=0||file.Length>256*1024*1024)throw new InvalidOperationException("SETUP_PACKAGE_SIZE_REJECTED");
            BrokerTrust.VerifySignature(full,publisher);
            if(!CryptographicOperations.FixedTimeEquals(SHA256.HashData(file),Convert.FromHexString(digest)))
                throw new InvalidOperationException("SETUP_PACKAGE_HASH_REJECTED");
            return new(file);
        }
        catch{file.Dispose();throw;}
    }
    public void Dispose()=>file.Dispose();
}
