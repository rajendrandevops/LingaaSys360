#nullable enable
using System;
using System.Collections.Generic;
using System.Text.Json;

// Shared operational wire contract. Policy/machine/package/authority are NOT
// caller fields. No message or response boolean can grant installation success.
internal sealed record OperationalRequest(string Operation, Guid Attempt, string RequestId,
    string Nonce, long Sequence, long Issued, long Expires, string? Authorization)
{
    public override string ToString()=>"OperationalRequest [redacted]";
    internal static OperationalRequest Parse(byte[] raw, Guid attempt, string nonce, long nextSequence, long now)
    {
        if(raw.Length==0||raw.Length>8192)throw new InvalidOperationException("SETUP_FRAME_REJECTED");
        using var doc=JsonDocument.Parse(raw,new JsonDocumentOptions{MaxDepth=8});
        var root=doc.RootElement;
        if(root.ValueKind!=JsonValueKind.Object)throw new InvalidOperationException("SETUP_PROTOCOL_REJECTED");
        var seen=new HashSet<string>();
        foreach(var p in root.EnumerateObject())if(!seen.Add(p.Name))throw new InvalidOperationException("SETUP_PROTOCOL_REJECTED");
        string operation=root.GetProperty("operation").GetString()!;
        var allowed=new HashSet<string>{"protocol","operation","attempt_id","request_id","nonce","sequence","issued_at","expires_at"};
        if(operation=="start")allowed.Add("authorization");
        if(!seen.SetEquals(allowed)||root.GetProperty("protocol").GetInt32()!=3
            ||(operation!="start"&&operation!="status"&&operation!="cancel"))throw new InvalidOperationException("SETUP_OPERATION_REJECTED");
        string requestId=root.GetProperty("request_id").GetString()!;
        long issued=root.GetProperty("issued_at").GetInt64(),expires=root.GetProperty("expires_at").GetInt64();
        if(!Guid.TryParseExact(requestId,"N",out _)||root.GetProperty("attempt_id").GetString()!=attempt.ToString("D")
            ||root.GetProperty("nonce").GetString()!=nonce||root.GetProperty("sequence").GetInt64()!=nextSequence
            ||issued>now+5||issued<=0||expires<=now||expires<=issued||expires>issued+30)
            throw new InvalidOperationException("SETUP_SESSION_REJECTED");
        string? secret=operation=="start"?root.GetProperty("authorization").GetString():null;
        if(operation=="start"&&(secret==null||secret.Length<32||secret.Length>256
            ||!System.Text.RegularExpressions.Regex.IsMatch(secret,@"\A[A-Za-z0-9_-]+\z")))
            throw new InvalidOperationException("SETUP_INPUT_REJECTED");
        return new(operation,attempt,requestId,nonce,nextSequence,issued,expires,secret);
    }
}
