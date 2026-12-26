# Windows Agent Phase 1: enrollment and heartbeat diagnostics

14 November 2026. Source and isolated integration verified. Staging enrollment,
native LocalService/DPAPI operation and production end-to-end connectivity are
not certified by these results. No staging request or installed-service operation
was performed during this phase.

## Contracts retained

- Configure the complete API base: `https://172.16.49.59/api/v1`. The agent appends
  `agent-enrollments/consume` for enrollment and `agent/heartbeat` for heartbeat.
  It does not guess or repair the configured prefix.
- The persisted UUID `device_uid` identifies the endpoint; server `Device.id` is
  separate. Hostname/IP and employee assignment are not endpoint identity.
- Enrollment consumes server-issued authorization. Current API acceptance is
  HTTP 201 with a validated device/credential receipt; legacy HTTP 200 receipts
  remain accepted. Any other status fails before local credential persistence.
- Heartbeat requires the device credential and matching UID, HTTP 200, the same
  device ID and an online receipt. It updates the existing device, never enrolls
  a new one. Server-received heartbeat time drives cached connectivity status;
  it is not an independent live reachability or SCM health query.
- Windows credentials remain machine-scope DPAPI protected, with existing ACL
  requirements. TLS certificate and hostname verification and redirect refusal
  remain enabled. No credential/token is put into the new diagnostic messages.
- A rejected credential waits for administrator recovery; it is not automatically
  reenrolled. Replacement requires explicit intent and a valid device-bound
  administrator-issued grant, retaining the enrolled server and identity.

## Interpret enrollment errors safely

The previous generic message hid distinct failure classes. No runtime evidence
establishes which one caused the reported staging failure. New messages contain
only a finite agent code, numeric HTTP status when known, and a fixed local hint.
Response bodies, server messages, URLs, headers, tokens and exception reasons
are not rendered.

| Diagnostic                                                | Possible cause / next review                                                                                                           |
| --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `AGENT_HTTP_400`                                          | Invalid, expired, revoked, exhausted or incorrectly bound enrollment authorization; ask the issuer to inspect it.                      |
| `AGENT_HTTP_404`                                          | Incorrect API prefix/proxy route, or missing resource; verify the complete base URL.                                                   |
| `AGENT_HTTP_409`                                          | Existing UID, unavailable employee or assignment limit; inspect authorized server records and keep local identity.                     |
| `AGENT_HTTP_422`                                          | Request/schema mismatch or metadata field limits; inspect agent/API versions using sanitized diagnostics.                              |
| `AGENT_HTTP_401` / `403`                                  | Credential/authentication or authorization refusal; do not reset or re-enroll automatically.                                           |
| `AGENT_TLS_VERIFY_FAILED`                                 | Certificate validity, matching IP SAN or approved CA trust; do not bypass verification.                                                |
| `AGENT_TLS_HANDSHAKE_FAILED` / `AGENT_TLS_CONFIG_INVALID` | TLS negotiation or local trust configuration failure.                                                                                  |
| `AGENT_NETWORK_UNAVAILABLE` / `AGENT_TIMEOUT`             | DNS/connectivity/timeout; a lost enrollment response can have an unknown server outcome.                                               |
| `AGENT_HTTP_429` / `AGENT_HTTP_SERVER_ERROR`              | Rate limit or server/proxy failure; the heartbeat loop backs off. Enrollment makes one attempt and never automatically reuses a grant. |
| `AGENT_HTTP_REDIRECT`                                     | Redirect refused to protect credentials; use the exact approved HTTPS API URL.                                                         |
| `AGENT_RESPONSE_INVALID` / `AGENT_RESPONSE_TOO_LARGE`     | Invalid/oversized receipt; do not infer success or blindly repeat enrollment.                                                          |
| `AGENT_LOCAL_STATE_ERROR`                                 | Local persistence failed; server acceptance may already have occurred. Administrator review is required.                               |

Windows error 1060 now returns exit 2 and `AGENT_SERVICE_NOT_INSTALLED` rather than
an uncaught pywin32 traceback. It never installs, repairs, deletes identity or
reports authorized removal success. Other numeric SCM errors retain their code
under `AGENT_SERVICE_ERROR`; access denied is not reported as missing service.

## Diagnostic executable

Build label: `0.1.0-enrollment-diag.1`. Wire/protocol agent version remains
`0.1.0`; this is an explicitly labelled diagnostic build, not a signed release
or an installer. The external build specification changes the output filename
only; the repository specification, version and previous executables are intact.
Use the task report for the exact artifact path and SHA-256.

The EXE is unsigned. Help-only execution was tested. No native service, reboot,
real TLS handshake, DPAPI cross-account access or staging enrollment was tested.
The existing `ServiceRecoveryPolicy` describes intended failure handling; source
inspection does not establish installed SCM automatic-restart configuration.
Runtime network backoff and mocked start/stop/wait paths are tested separately.

## Operator test commands for an approved disposable Windows endpoint

These commands are instructions, not evidence of staging access or authorization
to operate an employee endpoint. Obtain approval for one synthetic staging device
and a fresh root/recent-MFA enrollment grant first. Confirm staging is using its
intended qualified persistence and that no existing service/console instance is
already heartbeating for this identity. Do not change state directories to evade
an existing enrollment. Never copy, display or delete device credential/state files.

Set `$agent` to the separately supplied diagnostic EXE, then verify its checksum
against the task report before execution:

```powershell
$agent = 'C:\ApprovedLab\LingaaSys360Agent-0.1.0-enrollment-diag.1-x64.exe'
Get-FileHash -Algorithm SHA256 -LiteralPath $agent
& $agent --help
& $agent enroll --help
& $agent service --help
```

The certificate must have the IP SAN `172.16.49.59`, be currently valid and chain
to an approved CA trusted by the agent's Python/Windows context. Browser trust
alone does not attest LocalService trust. Certificate distribution/trust changes
and native service installation require their own approved procedure. Do not use
HTTP, disable verification or accept browser/certificate exceptions.

For an approved _new_ synthetic device only, use the hidden prompt:

```powershell
& $agent --server-url 'https://172.16.49.59/api/v1' enroll
$LASTEXITCODE
```

Never pass the grant using `--token`, put it in a shell variable/history, capture
it on screen, or save it in a report. A timeout/invalid receipt can occur after
server consumption. Stop and ask the authorized issuer to inspect device/grant
metadata instead of blindly retrying or deleting identity.

After actual enrollment, and only with no concurrent service/console instance:

```powershell
& $agent run --once
$LASTEXITCODE
```

This uses the **persisted enrolled server**, not a new `--server-url` override.
Success is exit 0 and `Heartbeat accepted`; rejection/failure is nonzero.
An authorized operator should compare the same server device ID/UID in Device
Inventory and its assigned Employee 360 view. Refresh the existing Overview
snapshot as needed; a recent receipt is not continuous connectivity evidence.

For a previously enrolled identity needing authorized credential recovery only:

```powershell
& $agent enroll --replace-credential
$LASTEXITCODE
```

The hidden prompt must receive a fresh device-bound replacement grant. Ordinary
enrollment grants do not authorize replacement. Missing/lost UID/state is not
recoverable by inventing another identity. Never replace credentials while
assuming the remote and local writes are an atomic transaction.

On a separately approved disposable service test machine, this read-only command
can distinguish not installed from other SCM errors:

```powershell
& $agent service status
$LASTEXITCODE
```

Do not run `service install/start/stop/restart/remove/run` or bare EXE launch as
part of this phase. Bare frozen launch enters the service dispatcher. Existing
authorization on uninstall remains in force. Share only diagnostic code, HTTP
status and sanitized result, never grants, headers, DPAPI blobs or raw requests.

## Remaining qualification and Phase 2 recommendation

Provide an approved disposable Windows VM plus a controlled HTTPS lab API and
qualified isolated PostgreSQL target. Verify real packaged enrollment, LocalService
DPAPI/ACL access, SCM restart/shutdown/reboot and heartbeat/read consistency before
adding monitoring collectors. PostgreSQL migration/concurrency and signed release
MSI qualification remain separate gates; no migration or dependency installation
is included here. Device credentials currently support revocation/rotation, not
an expiry TTL. Grant expiry tests must not be relabelled as credential-expiry tests.
No screenshot, USB, Live View or tamper enforcement is added.
