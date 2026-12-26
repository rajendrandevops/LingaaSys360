using System;
using System.Collections.Generic;
using System.Text.Json;

// Secret-free preparation only. No caller boolean, MSI property or reply enables
// execution. A separate qualified host is required before real credential entry.
internal sealed class SetupPreparation
{
    internal string RequestId { get; } = Guid.NewGuid().ToString("N");
    internal string AttemptId { get; } = Guid.NewGuid().ToString("D");
    internal string Nonce { get; } = Guid.NewGuid().ToString("N");
    readonly long issued = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
    internal object ToWire() => new {protocol=2, operation="prepare_install",
        request_id=RequestId, attempt_id=AttemptId, nonce=Nonce, api_base=Wizard.Api,
        package_sha256=BuildPins.MsiSha256, issued_at=issued, expires_at=issued+30};

    internal string ParseReply(JsonElement root)
    {
        var required = new HashSet<string> {"protocol","request_id","attempt_id","nonce",
            "state","code","installation_succeeded","enrollment_performed"};
        if (root.ValueKind != JsonValueKind.Object) throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        foreach (var property in root.EnumerateObject())
            if (!required.Remove(property.Name)) throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        if (required.Count != 0 || root.GetProperty("protocol").GetInt32()!=2
            || root.GetProperty("request_id").GetString()!=RequestId
            || root.GetProperty("attempt_id").GetString()!=AttemptId
            || root.GetProperty("nonce").GetString()!=Nonce
            || root.GetProperty("state").GetString()!="blocked"
            || root.GetProperty("installation_succeeded").ValueKind!=JsonValueKind.False
            || root.GetProperty("enrollment_performed").ValueKind!=JsonValueKind.False)
            throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        string code=root.GetProperty("code").GetString();
        if (code!="SETUP_NATIVE_HOST_REQUIRED" && code!="SETUP_QUALIFIED_BROKER_REQUIRED")
            throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        return code;
    }

    internal static string[] SelfTest()
    {
        var request=new SetupPreparation();
        var good=new Dictionary<string,object> { ["protocol"]=2,["request_id"]=request.RequestId,
            ["attempt_id"]=request.AttemptId,["nonce"]=request.Nonce,["state"]="blocked",
            ["code"]="SETUP_NATIVE_HOST_REQUIRED",["installation_succeeded"]=false,["enrollment_performed"]=false };
        using(var parsed=JsonDocument.Parse(JsonSerializer.Serialize(good)))
            if(request.ParseReply(parsed.RootElement)!="SETUP_NATIVE_HOST_REQUIRED")throw new Exception();
        var checks=new List<string>{"typed-blocked-reply-correlated"};
        foreach(var pair in new Dictionary<string,object>{["protocol"]=1,["request_id"]="wrong",
            ["attempt_id"]=Guid.NewGuid().ToString(),["nonce"]="wrong",["state"]="installed",
            ["code"]="INSTALLATION_SUCCESS",["installation_succeeded"]=true,["enrollment_performed"]=true,
            ["release_approved"]=true})
        {
            var bad=new Dictionary<string,object>(good);bad[pair.Key]=pair.Value;
            using var parsed=JsonDocument.Parse(JsonSerializer.Serialize(bad));bool refused=false;
            try{request.ParseReply(parsed.RootElement);}catch(InvalidOperationException){refused=true;}
            if(!refused)throw new Exception();checks.Add("typed-reply-"+pair.Key+"-refused");
        }
        string duplicate=JsonSerializer.Serialize(good).Replace("\"protocol\":2","\"protocol\":2,\"protocol\":2");
        using(var parsed=JsonDocument.Parse(duplicate))
        {bool refused=false;try{request.ParseReply(parsed.RootElement);}catch(InvalidOperationException){refused=true;}
         if(!refused)throw new Exception();checks.Add("duplicate-reply-property-refused");}
        return checks.ToArray();
    }
}
