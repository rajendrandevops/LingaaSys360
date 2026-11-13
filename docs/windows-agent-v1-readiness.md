# Windows Agent V1 — first service milestone

Assessment date: October 14, 2026. This is a validated code/build milestone,
not a production release or a completed Windows Service installation rehearsal.
The existing recovery changes and application features were preserved. No service
was installed on the development workstation, and no changes were committed/pushed.

## Gap analysis

| Area                  | Existing foundation                                                              | First milestone / remaining gap                                                                                                                                           |
| --------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Foreground protocol   | Enrollment, inventory, heartbeat, reconnect verified live                        | Preserved; built EXE also sent a real heartbeat                                                                                                                           |
| Service lifecycle     | LocalService wrapper; start/stop/remove without transition waits                 | Restart added; start/stop wait for SCM; removal requires successful stop; shutdown notification handled                                                                   |
| Credential recovery   | Machine-scope DPAPI, mutable state reload                                        | DPAPI errors now wait safely without network traffic or plaintext fallback; explicit replacement enrollment remains future work                                           |
| Credential ACL        | Documentation only, installer directories had no components/permissions          | WiX now owns restricted retained state/log folders; service startup checks allowed principals and required rights, including existing state/credential files              |
| Logging               | Rotated text; marker redaction leaked the following value                        | Structured UTC JSON; full sensitive messages redacted; replaced handlers closed                                                                                           |
| Resource/retry limits | Bounded inventory and backoff, unbounded response read                           | JSON replies capped at 64 KiB; DPAPI blob reads capped at 16 KiB; HTTP 429 retryable; permanent protocol errors use maximum delay                                         |
| Packaging             | Relative-import entrypoint; recursive package-version binding; PS7-only OS check | Absolute-import entrypoint; Windows EXE built/smoke-tested; x64 Program Files target; explicit MSI version; PS5-compatible OS check; build stops after tool/test failures |
| Distribution          | Build marked artifacts published immediately                                     | Build manifest is draft; no automatic publication; signing and MSI build still pending                                                                                    |

## Executed evidence

- 92 agent tests passed on Windows; no failed or skipped tests. This includes
  the existing API integration test and 18 new service/security regressions.
- Agent source/test lint and Python dependency consistency passed.
- Full backend suite: 260 passed, with seven existing deprecation warnings.
  Repeated protocol checks exposed a clock-boundary fixture and heartbeat receipt
  ordering race. The fixture now stays beyond the configured offline boundary.
  Actual heartbeat writes share one receipt timestamp, advance by a microsecond
  when clock ticks tie, and serialize per device through PostgreSQL row locks.
  A deterministic same-tick health regression passes. No migration was required.
- Native machine-scope DPAPI round trip passed with UI forbidden; protected file
  contains no plaintext fixture credential. Cross-account LocalService decryption
  is not established by this same-account test.
- SCM operations were tested with mocked Windows APIs: ordered stop/wait/start/wait,
  refusal to remove after stop failure, and rejection of source service deployment.
  A real stop-event thread test interrupted a one-hour wait within one second.
- PyInstaller 6.22.3 built `apps/agent/dist/windows/LingaaSys360Agent-0.1.0-x64.exe`.
  The EXE's help and foreground heartbeat passed on Windows. It is **unsigned**.
  SHA-256: `6235f8dedd81547eba97da204196118932c73f36d949b9de0133bc5424984dfa`.
- The source retains agent version 0.1.0; “V1” describes this development phase,
  not a fabricated 1.0 release version. No MSI or signed release was produced.
- Live Devices API naturally transitioned stale -> offline after the configured
  two-threshold window, then online after the service runtime reconnected. No
  database timestamps, clock or policy were modified. The service runtime made
  an actual failed loopback HTTP connection, retried successfully using native
  DPAPI, wrote rotated JSON logs and stopped through its interruptible event.
  This was the service runtime in foreground, not a registered SCM service.
  `scripts/verify_service_v1_live.py` reproduces it only when all test-device
  heartbeat senders have deliberately been stopped first.

## Service identity and security

The service uses `NT AUTHORITY\LocalService`, not LocalSystem or an interactive
user account. This account has minimum local privileges and anonymous network
credentials; the application uses its separate device credential over HTTPS.
See [Microsoft LocalService documentation](https://learn.microsoft.com/en-us/windows/win32/services/localservice-account).

The installer SDDL grants SYSTEM/Administrators full control and LocalService
modify rights to state/log folders. Users/Everyone receive no access. Modify is
needed for credential/state replacement and rotating logs; it does not grant
LocalService ownership or DACL administration. Machine-scope DPAPI is intentionally
shared between administrator enrollment and service execution on this machine.
The ACL is therefore part of the credential boundary, not an optional hardening.
Per-service SID isolation is future work. The current account scope is least
privilege relative to SYSTEM, but is not isolation from other LocalService services.

Runtime refuses unsafe directory/file ACLs and junction/symlink traversal. ACL
repair must occur through an explicitly authorized installer/operator action;
runtime does not change permissions. Corrupt/missing/undecryptable credentials
retain the device identity, log a fixed diagnostic and wait. Never delete state,
reset credentials, disable certificate verification or fall back to plaintext.
Credential replacement must be administrator-authorized and device-bound; the
current enrolled-console guard still needs a deliberate replacement workflow.

Stop interrupts the heartbeat/backoff wait; an already running HTTP request can
take up to the existing ten-second request timeout. Cancellation of in-flight
socket I/O, hung local inventory calls and explicit SCM crash-recovery settings
remain follow-up work. No HTTP request should become an unbounded response read.

## VM installation gate

No callable Hyper-V/VMware/VirtualBox VM tools, WiX or dotnet were found on PATH.
Do not treat mocked SCM tests or a successful EXE heartbeat as a service-install
test. Use a dedicated authorized Windows 11 VM before installing the service.
WiX source was inspected and its ACL declaration was based on the
[official PermissionEx schema](https://docs.firegiant.com/wix/schema/wxs/permissionex/);
it has not been compiled or MSI-validated in this session.

The next lab milestone must verify: visible install/uninstall, x64 binary path,
directory and file ACLs, automatic LocalService startup, administrator-to-service
DPAPI sharing, real SCM start/stop/restart/remove, reboot, upgrade/rollback,
failure-recovery policy, physical network disconnects and stable Devices identity.
Complete `docs/agent/windows-validation-checklist.md` before distribution. Normal
uninstall stops/removes the service and binaries but retains identity/credentials
for approved recovery. Purging retained state requires explicit approval.

## npm advisory review — proposed changes only

Refreshed `npm audit` reports 10 high-severity affected package entries arising
from two advisory roots, not ten independent root vulnerabilities:

| Root                                                                                        | Compatible proposal                                                                       | Validation needed                                                                                      |
| ------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| braces nested-pattern denial of service, propagated through fast-glob and typescript-eslint | Update pinned typescript-eslint 8.46.0 to 8.71.2 within major 8, as proposed by npm audit | Regenerate lockfile, inspect tree to ensure vulnerable chain is gone, run lint/type/UI/build and audit |
| source-map-js indexed-map denial of service                                                 | Update transitive source-map-js from 1.2.1 to patched 1.2.2 within major 1                | Inspect resolved PostCSS/Vite tree and audit, run production build                                     |

Published peer metadata confirms typescript-eslint 8.71.2 accepts ESLint 9,
TypeScript 5.8 and Node 24. source-map-js 1.2.2's Node requirement is also met.
Peer compatibility is not runtime validation. These changes were **not applied**;
the existing frontend package manifest/lockfile remain unchanged for this phase.
No `npm audit fix --force` or ESLint major upgrade is proposed.
Advisories: [braces](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm),
[source-map-js](https://github.com/advisories/GHSA-68fv-2mgg-jv7q).

## Release blockers

V1 remains a lab candidate until MSI compilation, signing, VM lifecycle/ACL/DPAPI
tests, explicit replacement enrollment and SCM crash recovery are complete.
Online/offline transition and foreground-runtime reconnect evidence are now
complete; physical disconnection and reboot remain VM checks.
Existing MFA, department authorization,
one-time enrollment, TLS and redirect rejection remain intact. No monitoring,
surveillance, screen capture, credential collection or stealth persistence was added.
