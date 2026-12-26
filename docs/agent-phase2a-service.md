# Phase 2A: Windows Agent service candidate and native lab procedure

14 November 2026. Source/isolated qualification only. The user reports successful
staging enrollment and a console heartbeat for the existing workstation. This
phase does not independently attest that runtime, install its service, read its
enrolled state/DPAPI blob, or change staging.

## Service behavior

The existing `LingaaSys360Agent` service remains visible in Services, SCM and
process management tools. It runs as `NT AUTHORITY\LocalService`, automatically
starts at boot and uses the frozen executable's existing SCM dispatcher. Normal
service operation does not need an interactive PowerShell terminal. The console
subsystem remains available for diagnostic commands; this is not a hidden agent.

Explicit CLI installation now configures and reads back SCM recovery: restart
after 60 seconds, 120 seconds, then 300 seconds; reset the failure count after
3,600 seconds. Windows repeats the last action for subsequent failures. No reboot
action, command execution or elevation helper is configured. Non-crash failure
recovery is enabled; the native host must report a nonzero failure. Failed or
partial installation returns an error and is not automatically removed/repaired.
Never assume registration succeeded simply because a service entry exists.

SCM startup stays pending while the service verifies its protected state/log ACLs,
reads enrolled state and checks credential readability under its actual account.
Only then does it report running. That status means the local loop has started,
not that the server is reachable or a heartbeat accepted. Missing/unreadable
credentials fail startup without resetting identity. Runtime network errors use
existing bounded backoff; temporary failure is not a service crash. Revoked
credentials remain suppressed until authorized recovery provides a new credential.

Orderly stop/shutdown signals a threading event, interrupts interval/backoff waits
and releases the heartbeat lock. An in-flight urllib request must finish/fail;
the request timeout remains 10 seconds, not a hard whole-service shutdown deadline.
Unexpected runtime return or exception is a sanitized failure propagated to the
pywin32 host. The host owns final stopped/error reporting; normal stop remains
successful. Interrogation reports startup/running/stopping accurately.

`heartbeat.lock` provides OS file-lock ownership shared by console `run`, foreground
`service run` and SCM runtime for the same state directory. A second loop fails
closed. The handle stays open for the entire loop and process exit releases it.
The file is never deleted to avoid splitting ownership across file objects.
Different state directories or older EXEs do not participate in this coordination;
never use overrides or old binaries to run concurrent agents for the same identity.
This is cooperative concurrency control, not privileged tamper protection.

## State, account and interval

Service state is the existing protected
`C:\ProgramData\LingaaSys360\Agent\state`, with logs in the sibling `logs` folder.
It does not adopt an arbitrary user profile or a console-only state override.
Do not copy/reset/export credentials to make service startup work. Existing
machine-scope DPAPI and required SYSTEM/Administrators/LocalService ACL rules
remain unchanged. Their actual cross-account operation needs the native test below.

Default heartbeat interval is 60 seconds. An approved operator may supply a
separate ACL-protected `state\service-config.json` containing only:

```json
{ "heartbeat_interval_seconds": 60 }
```

Only integer intervals 5–3,600 seconds are accepted; booleans, unknown keys,
malformed JSON and invalid ACLs fail startup. This file is read at service startup,
not hot-reloaded. It does not modify enrollment state, select a new server, store
credentials or override TLS. Provision/change it only through the approved lab or
enterprise configuration process. No such file was created on this workstation.

Startup errors use `AGENT_SERVICE_ACL_UNSAFE`,
`AGENT_SERVICE_CONFIG_UNAVAILABLE` or `AGENT_SERVICE_CREDENTIAL_UNAVAILABLE`.
Duplicate/unavailable ownership uses `AGENT_ALREADY_RUNNING` or
`AGENT_LOCK_UNAVAILABLE`. Event logging uses sanitized local diagnostics; arbitrary
exception details and credentials are not logged. SCM 1060 and other numeric
errors retain the Phase 1 safe handling. Logs remain bounded and rotated.

## Installer and release boundary

The versioned EXE candidate is unsigned, not an MSI or a production release. Its
artifact label is `0.1.0-service-2a.1`; protocol agent version remains `0.1.0`.
Use the external Phase 2A report for the exact candidate path and SHA-256. Prior
EXEs, repository spec/version, build script and WiX source are preserved.

The existing build script installs dependencies and overwrites its ordinary output;
it was not used. This phase used the already installed toolchain and an external
spec changing only the output name. No WiX/dotnet/signtool installation or approved
signing environment was verified, so no MSI candidate was produced.

Current WiX authoring installs an automatic LocalService service and protected
permanent state/log directories, but it does **not** invoke the new CLI recovery
configuration. It also unconditionally stops/removes the service during MSI removal,
without redeeming a server grant. Cached MSI, repair, upgrade and rollback behavior
remain unqualified. CLI uninstall authorization is not OS/MSI tamper protection.
Do not bypass these limitations with a custom MSI property or direct service deletion.
Signed package/broker and approved enterprise deployment qualification remain gates.

## Controlled native qualification — NOT EXECUTED

Use a newly approved snapshot-capable Windows VM and authorized synthetic lab
account/device. No disposable VM was supplied for this phase. Do not export the
existing workstation's identity/credential into a VM. Obtain explicit approval for
the lab API records and each install/crash/reboot/removal test before execution.
Use trusted HTTPS with the correct IP SAN and CA; do not disable verification,
accept certificate warnings or weaken endpoint execution/signing policy.

1. Record VM/snapshot, OS, Python build provenance, artifact checksum, API target,
   approved account and test scope. Review code and security policy for the unsigned
   candidate. If policy forbids it, stop for an approved signed build.
2. Use an approved lab setup to place the EXE under
   `C:\Program Files\LingaaSys360\Agent` and provision the documented restrictive
   state/log ACLs. This phase supplies no automatic ACL repair or provisioning
   script. Stop if trusted binary placement and ACLs cannot be attested.
3. Enroll a fresh synthetic lab device through the hidden prompt using the existing
   authorized flow. Verify one console heartbeat and the same Device ID/UID in
   Inventory and the assigned Employee 360 view. Record private fingerprints of
   lab state/ciphertext to detect changes; never display plaintext or copy secrets.
4. End the manual heartbeat loop. In an approved elevated **VM** terminal only,
   set `$agent` to the installed candidate and perform registration/readback:

```powershell
$agent = 'C:\Program Files\LingaaSys360\Agent\LingaaSys360Agent-0.1.0-service-2a.1-x64.exe'
& $agent service install
# Stop on any nonzero exit: registration may be partial.
sc.exe qc LingaaSys360Agent
sc.exe qfailure LingaaSys360Agent
sc.exe qfailureflag LingaaSys360Agent
```

5. Confirm automatic start, own-process/noninteractive service, LocalService,
   exact approved binary path, 60/120/300-second restart delays, 3,600-second reset
   period and non-crash failure flag. Then start and inspect only the lab service:

```powershell
& $agent service start
& $agent service status
Get-CimInstance Win32_Service -Filter "Name='LingaaSys360Agent'" |
  Select-Object Name,State,StartMode,StartName,ProcessId,PathName
```

6. Verify protected log/event diagnostics and actual API receipts under LocalService.
   Confirm credentials decrypt without prompts, file rights remain restricted,
   identity/ciphertext are unchanged, and the same single server device is updated.
   A running status alone is insufficient. Stop on DPAPI/ACL/TLS failure; no reset,
   trust exception, credential export or service-account elevation workaround.
7. While the service owns the state, `& $agent run --once` must return nonzero
   `AGENT_ALREADY_RUNNING` without a second heartbeat. Exercise clean stop/restart
   using the existing commands and verify one loop/PID at a time and released
   ownership. Repeat start/stop/shutdown and pending-operation cases.
8. Interrupt only the VM's authorized lab network path. Verify bounded retries,
   interruptible backoff and same-identity recovery when restored. Do not alter
   staging, host networking or production firewall policy. Verify cached offline
   status with the documented cutoff; heartbeat absence does not prove uninstall.
9. Under separately approved destructive lab testing, terminate only the recorded
   lab service process, observe configured SCM restart delays and same-identity
   recovery, and test a crash while ownership is held. Never kill a host/employee
   process or use a guessed PID. Inspect partial-startup failure and event-log
   failure behavior. Respect backoff rather than repeatedly restarting manually.
10. Reboot **the approved guest through its VM console**, then verify automatic
    LocalService startup, one loop, DPAPI/TLS access and stable server identity
    without an open terminal. Confirm no foreground interactive window is needed.
11. Test enrollment-token expiry/revocation, credential revocation and authorized
    recovery only for approved synthetic records. Never revoke the existing
    workstation's credential. Stop/review any mismatch rather than hiding failures
    with re-enrollment. Verify manual orderly stop does not trigger crash recovery.
12. Leave uninstall/repair/upgrade/MSI negative and positive paths blocked until
    their separate authorization/broker/signing scope. Do not substitute Apps &
    Features, `sc delete`, direct file deletion or state cleanup for authorized
    removal. Retain lab evidence and use the approved VM snapshot procedure for
    disposal; do not adapt it to an employee device.

## Readiness for Phase 2B

Source/isolation progress supports native service qualification. It does not yet
qualify unattended production deployment or multi-user monitoring. Complete the
VM gates, signed installer/recovery integration and security review first.
LocalService runs in Session 0; a future Active/Idle design must explicitly handle
multiple interactive sessions, disconnected/locked/RDP sessions, user consent and
privacy, attribution and narrowly scoped session IPC. Do not infer a logged-in
user's activity from the service's own Session 0 input state. No Active/Idle,
screenshot, USB or Live View collector is implemented or enabled in Phase 2A.

References: [pywin32 failure-action configuration](https://mhammond.github.io/pywin32/win32service__ChangeServiceConfig2_meth.html),
[Microsoft failure-action semantics](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-service_failure_actions_flag),
[pywin32 native service host](https://github.com/mhammond/pywin32/blob/main/win32/src/PythonService.cpp).
