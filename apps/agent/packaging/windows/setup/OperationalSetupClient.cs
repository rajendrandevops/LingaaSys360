#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

internal enum SetupMode { SyntheticValidation, OperationalInstallation }

internal static class OperationalSetupClient
{
    internal const string Unavailable="Operational installation is unavailable: signed host, native qualification and durable lifecycle authorization are required.";
    // No dynamic flag from a pipe, UI checkbox, environment or MSI property.
    internal static bool Available => false;

    internal static byte[] Request(string operation,Guid attempt,string nonce,long sequence,string? authorization=null)
    {
        if(operation!="start"&&operation!="status"&&operation!="cancel")
            throw new InvalidOperationException("SETUP_OPERATION_REJECTED");
        long now=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var frame=new Dictionary<string,object>{["protocol"]=3,["operation"]=operation,
            ["attempt_id"]=attempt.ToString("D"),["request_id"]=Guid.NewGuid().ToString("N"),
            ["nonce"]=nonce,["sequence"]=sequence,["issued_at"]=now,["expires_at"]=now+30};
        if(operation=="start")frame.Add("authorization",authorization??throw new InvalidOperationException("SETUP_INPUT_REJECTED"));
        return JsonSerializer.SerializeToUtf8Bytes(frame);
    }

    internal static string ParseStatus(byte[] raw,OperationalRequest request)
    {
        if(raw.Length==0||raw.Length>8192)throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        using var document=JsonDocument.Parse(raw);var root=document.RootElement;
        var fields=new HashSet<string>{"protocol","attempt_id","request_id","nonce","sequence","phase","installation_succeeded"};
        foreach(var property in root.EnumerateObject())
            if(!fields.Remove(property.Name))throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        if(fields.Count!=0||root.GetProperty("protocol").GetInt32()!=3
            ||root.GetProperty("attempt_id").GetString()!=request.Attempt.ToString("D")
            ||root.GetProperty("request_id").GetString()!=request.RequestId
            ||root.GetProperty("nonce").GetString()!=request.Nonce
            ||root.GetProperty("sequence").GetInt64()!=request.Sequence
            ||root.GetProperty("installation_succeeded").ValueKind!=JsonValueKind.False)
            throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        string phase=root.GetProperty("phase").GetString()??throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        if(!(new[]{"blocked","reserved","msi_intent","enrollment_intent","service_configuration_intent",
            "service_start_intent","evidence_intent","automatic_start_intent","recovery_required",
            "evidence_pending","cancelled","reboot_required"}).Contains(phase))
            throw new InvalidOperationException("SETUP_REPLY_REJECTED");
        return phase;
    }
}
