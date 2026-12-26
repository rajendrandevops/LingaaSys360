# Phase 2E: native Setup wizard LAB preview

This phase produces an actual Windows Forms wizard executable and a working local
validation-broker channel. **It is not an operational installer.** Installation,
live enrollment and normal managed removal remain blocked. No service, enrolled
state/credential, staging API or database was accessed by the preview tests.

## Implemented and blocked components

| Component                                                                                                               | Actual status                                                                                                                  |
| ----------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Branded welcome, permission information, privacy disclosure, approved server, masked input, progress and result screens | Implemented and tested in actual WinForms controls; original infinity PNG embedded unchanged                                   |
| Administrator check                                                                                                     | Reads current token membership; preview runs asInvoker and never requests elevation                                            |
| Enrollment input                                                                                                        | Masked, bounded, preview accepts only SYNTHETIC_ values; real authorization is not accepted for operational use                |
| Protected local handoff                                                                                                 | Implemented and tested with a real native pipe/broker process and synthetic values                                             |
| Existing enrollment + heartbeat integration                                                                             | New callable reuses real Agent/API contracts; tested over the in-process API with synthetic stores; not exposed by preview IPC |
| Service registration/account inspection                                                                                 | Read-only implementation, tested with fake SCM; not run against the enrolled workstation                                       |
| Service-account credential readability / authenticated service heartbeat receipt                                        | Not attested; current Agent has no qualified Setup proof channel                                                               |
| Unassigned status                                                                                                       | Actual enrollment receipt and memory-API inventory tested; live portal confirmation still required                             |
| MSI installation / live enrollment broker activation                                                                    | Not implemented/activated in this unsigned preview                                                                             |
| Installation-success screen                                                                                             | Intentionally unavailable; validation success never becomes installation success                                               |
| Signing, safe MSI removal, trusted production broker                                                                    | Blocked; no new readiness flag or authority is granted                                                                         |

## Selected architecture and build

The checked Burn custom-bootstrapper packages/extension cache were absent. No
NuGet dependency was downloaded or installed to fabricate a Burn BA. The installed
SDK 10.0.404 includes Windows Desktop references/runtime 10.0.15, so the build uses
a native .NET10 WinForms host and a separately built Python validation broker.
This is explicitly **not a WiX Burn bundle**. WiX 4.0.4 is pinned/checked and the
existing compiled LAB MSI is embedded unchanged; it is not executed.

Single-file publishing initially required missing ILLink/runtime packages. Package
sources remained disabled. The actual deliverable is framework-dependent: keep
the EXE, DLL, deps.json and runtimeconfig.json together and use an already approved
.NET10 Desktop Runtime. The small EXE alone is not the complete wizard. Its managed
DLL contains the unchanged MSI, broker bundle and approved logo resources.

The new build script is `apps/agent/scripts/build_setup_preview.py`. It requires
explicit .NET/WiX executable pins, the existing MSI hash and a fresh external output.
It uses installed PyInstaller 6.22.3, an offline NuGet configuration with cleared
package sources and no PackageReference. Original Agent build/spec/MSI/runtime
files are not edited or overwritten. The output remains unsigned and cannot be
published as a production package.

## Local channel security and limitations

The wizard verifies its embedded broker bundle and executable SHA-256 before
launch. It creates a random, private session directory for broker binaries only.
When elevated, the directory owner/DACL is Administrators + SYSTEM; otherwise it
is current-user + SYSTEM. No enrollment value is written there.

The native pipe uses a protected SYSTEM/current-user DACL, random address,
FILE_FLAG_FIRST_PIPE_INSTANCE, PIPE_REJECT_REMOTE_CLIENTS, one connection and
bounded length-prefixed JSON. The wizard checks the kernel-reported client PID
against the child it launched before sending any input. The broker checks the
kernel-reported server PID against its expected parent before reading input.
Request/reply IDs are correlated, frames are bounded and one request is consumed
per process. This is local transport validation, not a replacement authentication
protocol or a persistent replay/issuer policy contract.

The broker initially used PyInstaller one-file mode. Its bootloader child PID was
correctly rejected. It now uses one-directory mode rather than weakening the PID
check. The wizard embeds that complete pinned bundle and extracts it into its own
restricted session directory, then cleans only that owned directory. No Agent
state or operational temporary credential file is involved.

Only pipe name and parent PID are in process arguments. Authorization bytes travel
only inside the pipe, not argv, environment, MSI properties/transforms or logs.
The textbox is cleared after handoff, request byte arrays are cleared and broker
failures emit fixed diagnostics. Managed strings may still exist transiently in
RAM; memory-dump/privileged attacker resistance is not claimed. Signing/publisher
trust, cross-account and hostile-user qualification remain required. Tests ran
under the current user, not LocalService or a second physical user account.

This broker is honestly a **validation broker**, not a production enrollment
broker. It rejects enroll/install/uninstall operations and non-synthetic input.
It cannot run the MSI, query the installed Agent, load its credential, contact the
server or grant removal authority. There is no switch that enables those operations.

## Enrollment and verification code

`setup_enrollment.enroll_and_probe` takes explicit caller-owned state/store/transport
objects, validates the exact approved HTTPS API and authorization format, and reuses
the existing enroll/send_heartbeat implementations. Existing identities are refused
for review. Server consumption followed by a heartbeat outage retains state and
credential for authorized recovery rather than deleting or silently reenrolling.

The real in-process API tests verify successful enrollment and heartbeat, stable
IDs and Unassigned inventory. They use synthetic authorization, transient SQLite,
an ASGI transport and FileCredentialStore; no real TLS, DPAPI or staging enrollment
is claimed. Existing production enrollment paths are unchanged.

`setup_verification.inspect_service_registration` uses query-only SCM access to
inspect binary/account/start mode/state, but it is not invoked by preview IPC.
Running/configured LocalService does not attest credential readability under that
account or an authenticated heartbeat from its process. These fields explicitly
remain not_attested and installation_succeeded remains false. No caller checkbox,
MSI exit code or SCM running flag can produce installation success here.

## Artifacts and tests

The complete unsigned preview is:

```text
C:\Users\Admin\AppData\Local\Temp\LingaaSys360-Setup-Phase2E-20261114-223753\artifacts\LingaaSysSetup-LAB-0.1.0-preview.1.zip
```

Size: **17,771,809 bytes**

SHA-256: `4cf1dc253aa460316fed6ef6e751e5c4f5fc452f4d9886f235625f84e0589685`

The ZIP includes all required program sidecars, README and member checksums.
No production distribution, installation or signing is authorized by this preview.
The original MSI remains SHA-256
`1fd817512d0c231cd27818f147cdbeb6afc9570c900efb3f1cc778e46241058d`.

Native self-tests exercise actual WinForms navigation/consent/validation, Back,
masked input, original embedded MSI and broker pins, real local handoff, unexpected
client/server PID refusal and no installation-success claim. They capture only
synthetic, masked controls. The extracted preview repeats those tests successfully.
Python regressions cover protocol/operation refusal, redaction, input boundaries,
read-only verification and real API enrollment/heartbeat integration. These are
separate from installed-service qualification.

## Controlled native follow-up — not executed

1. Provide a new approved snapshot-capable Windows guest, trusted lab HTTPS/API/
   persistence and synthetic account. Never export this workstation's identity or
   credentials. Approve required runtime/signing/broker tooling separately.
2. Verify the ZIP and each member. With an already approved desktop runtime, the
   preview may be opened with all sidecars; it still cannot install/enroll. Use only
   synthetic input, not a real grant. Do not bypass endpoint execution policy to run
   an unsigned package.
3. Before operational activation, supply signed trusted code placement/publisher
   verification and independently review the pipe/peer/ACL protocol. Qualify hostile
   user, cross-account, timeout, disconnect and repeated-message cases. The current
   single-user PID tests are not a complete production IPC audit.
4. Implement a qualified service-account proof/receipt channel and authenticated
   current inventory confirmation. A broker's own credential read/heartbeat cannot
   substitute for evidence from the real LocalService process. Qualify identity and
   partial-failure recovery, with no automatic rollback of consumed authorization.
5. Resolve the existing normal MSI removal bypass with qualified durable attempts,
   issuer/session/policy validation, one-use redemption, trusted execute-sequence
   gating and authenticated completion/recovery. Preserve root/recent-MFA/device/
   expiry/replay checks. No UI flag or package property supplies removal authority.
6. Only after separate authorization and implementation may a fresh guest exercise
   actual install/elevation/enrollment/service boot/DPAPI/TLS/heartbeat/Unassigned,
   then offline/replay/expiry/removal/repair/upgrade/rollback paths. No such action
   was performed or enabled by this phase.

**Production verdict: NOT READY.** The wizard/validation channel are real components;
the operational installer and trusted enrollment activation are still incomplete.
The known MSI removal bypass remains. No process hiding, tamper enforcement,
monitoring collectors, passkey or infrastructure work is included.

References: [Burn bootstrapper capabilities](https://docs.firegiant.com/wix/tools/burn/),
[Windows named-pipe flags](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-createnamedpipew).
