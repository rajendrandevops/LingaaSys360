<#
Read-only Phase 2H collector for a FUTURE approved guest. Default is offline plan.
No installation/enrollment/service control/API call/credential/state/log access.
Review and pin this script and validator independently before lab use.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Manifest,
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$Validator,
    [switch]$CollectReadOnly,
    [string]$OutputDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
try {
    if (-not $CollectReadOnly) {
        & $Python -B $Validator plan --manifest $Manifest
        if ($LASTEXITCODE -ne 0) { throw 'Plan refused' }
        exit 0
    }
    $out = [IO.Path]::GetFullPath($OutputDirectory)
    $temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
    if ([IO.Path]::GetDirectoryName($out) -ine $temp -or
        [IO.Path]::GetFileName($out) -notmatch '^LingaaSysLabEvidence-[a-f0-9]{32}$' -or
        (Test-Path -LiteralPath $out)) { throw 'Output refused' }
    for ($dir = [IO.DirectoryInfo]$temp; $null -ne $dir; $dir = $dir.Parent) {
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Output refused' }
    }
    $guid = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid).MachineGuid.ToLowerInvariant()
    $hash = [Security.Cryptography.SHA256]::Create()
    try { $fingerprint = ([BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($guid)))).Replace('-','').ToLowerInvariant() }
    finally { $hash.Dispose() }
    $context = [ordered]@{
        hostname = [Environment]::MachineName
        machine_fingerprint = $fingerprint
        operator_sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    }
    New-Item -ItemType Directory -Path $out | Out-Null
    $utf8 = New-Object Text.UTF8Encoding($false)
    $contextPath = Join-Path $out 'context.json'
    [IO.File]::WriteAllText($contextPath, ($context | ConvertTo-Json), $utf8)
    $stream = [IO.File]::OpenRead($Manifest)
    try {
        $buffer = New-Object byte[] 131073
        $total = 0
        while ($total -lt $buffer.Length) {
            $n = $stream.Read($buffer, $total, $buffer.Length - $total)
            if ($n -eq 0) { break }
            $total += $n
        }
        if ($total -gt 131072) { throw 'Manifest too large' }
        $raw = New-Object byte[] $total
        [Array]::Copy($buffer, $raw, $total)
    } finally { $stream.Dispose() }
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $manifestHash = ([BitConverter]::ToString($sha.ComputeHash($raw))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
    $m = [Text.Encoding]::UTF8.GetString($raw).TrimStart([char]0xfeff) | ConvertFrom-Json
    & $Python -B $Validator authorize-collection --manifest $Manifest --manifest-sha256 $manifestHash --context $contextPath
    if ($LASTEXITCODE -ne 0) { throw 'Target refused' }
    # No Agent/service/ACL query above this gate.
    $artifact = $m.artifact.path
    if (-not (Test-Path -LiteralPath $artifact -PathType Leaf)) { throw 'Artifact absent' }
    if ((Get-Item -LiteralPath $artifact).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Artifact refused' }
    for ($dir = [IO.DirectoryInfo]([IO.Path]::GetDirectoryName($artifact)); $null -ne $dir; $dir = $dir.Parent) {
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Artifact refused' }
    }
    $artifactHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $artifact).Hash.ToLowerInvariant()
    if ($artifactHash -ne $m.artifact.sha256) { throw 'Artifact mismatch' }
    $svc = @(Get-CimInstance Win32_Service -Filter "Name='LingaaSys360Agent'")
    if ($svc.Count -gt 1) { throw 'Service ambiguity' }
    $registration = [ordered]@{registered=$false; running=$false; localservice=$false; automatic=$false; own_process=$false; binary_matches=$false; pid=0}
    if ($svc.Count -eq 1) {
        $s = $svc[0]
        $registration.registered = $true
        $registration.running = $s.State -eq 'Running'
        $registration.localservice = $s.StartName -ieq 'NT AUTHORITY\LocalService'
        $registration.automatic = $s.StartMode -eq 'Auto'
        $registration.own_process = $s.ServiceType -eq 'Own Process'
        $registration.binary_matches = $s.PathName.Trim().Trim('"') -ieq $artifact
        $registration.pid = [int]$s.ProcessId
    }
    $acls = @()
    foreach ($path in @('C:\ProgramData\LingaaSys360\Agent\state','C:\ProgramData\LingaaSys360\Agent\logs')) {
        # Descriptor only. Never enumerate/read files in these directories.
        $d = Get-Acl -LiteralPath $path
        $rules = @($d.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]) | ForEach-Object {
            [ordered]@{sid=$_.IdentityReference.Value;type=$_.AccessControlType.ToString();rights=[int]$_.FileSystemRights;propagation=$_.PropagationFlags.ToString();inherited=$_.IsInherited}
        })
        $acls += [ordered]@{directory=[IO.Path]::GetFileName($path);protected=$d.AreAccessRulesProtected;rules=$rules}
    }
    $os = Get-CimInstance Win32_OperatingSystem
    $receipt = [ordered]@{
        schema=1; collection_id=[guid]::NewGuid().ToString(); lab_id=$m.lab_id
        manifest_sha256=$manifestHash
        observed_utc=[DateTime]::UtcNow.ToString('o'); context=$context
        last_boot_utc=$os.LastBootUpTime.ToUniversalTime().ToString('o')
        artifact_sha256=$artifactHash
        signature_status=(Get-AuthenticodeSignature -LiteralPath $artifact).Status.ToString()
        registration=$registration; directory_acls=$acls
        localservice_dpapi='NOT_VERIFIED'; authenticated_heartbeat='NOT_VERIFIED'
        unassigned_inventory='NOT_VERIFIED'; installation_succeeded=$false; production_ready=$false
    }
    [IO.File]::WriteAllText((Join-Path $out 'collection.json'), ($receipt | ConvertTo-Json -Depth 8), $utf8)
    Write-Output 'LAB_READ_ONLY_COLLECTION_WRITTEN; NATIVE_ACCEPTANCE_NOT_INFERRED'
    exit 0
} catch {
    # No raw exceptions, paths, commands, service command lines or log contents.
    Write-Output 'LAB_COLLECTION_REFUSED; NO_INSTALLATION_OR_REPAIR_ATTEMPTED'
    exit 2
}
