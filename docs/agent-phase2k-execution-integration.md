# Phase 2K: staged MSI and Setup execution bridge

22 November 2026. **Partial integration; operational installation and managed
removal remain blocked.** No approved disposable Windows endpoint exists.

## Implemented sequence

WiX now installs files/protected directories and registers LocalService with
Start=demand. ServiceControl has no Start attribute. The builder rejects automatic
registration or a reintroduced start action; compiled tables must contain
ServiceInstall StartType=3 and ServiceControl Event=162 (stop/delete only).
Permanent state/log components, GUIDs, SDDL, service account and removal settings
remain unchanged. Old MSI artifacts/caches are not modified by this source fix.

The coordinator now orders: MSI -> enrollment/credential provisioning -> service
configuration retaining demand start -> manual service start -> verified service/
backend evidence -> automatic-start configuration/readback. Every side effect
follows a journal intent. The provider must verify LocalService credential access,
authenticated heartbeat, matching device and Unassigned status before returning
from verify_evidence. Automatic startup cannot be reached after that step fails.
There is no qualified production provider for these calls. This is tested
sequencing, not attestation that those native operations occurred.

Cancellation before any work avoids reservation/provider calls. Cancellation at
subsequent stage boundaries retains the attempt and identity for recovery; it
does not interrupt a native side effect, delete credentials, undo consumed grants,
or automatically resume. Progress observers receive fixed stage names and cannot
grant authority; their exceptions are neither logged nor promoted into success.
Even complete synthetic callbacks return evidence_pending, never installation
success. Final service readback and a durable one-use completion claim are still
required. The local SQLite journal is not PostgreSQL authorization persistence.

## Actual interface/IPC integration

The existing WinForms permission screen now checks the execution gate over its
real protected pipe, with busy/cancel handling and focus returned to Next. It
sends a protocol-2 prepare_install request containing only attempt/request IDs,
nonce, pinned package digest, exact approved API and a 30-second validity window.
No enrollment value is included. Python validates a bounded, duplicate-key-free
JSON frame, exact types/fields/origin, freshness and one message per session.
Unknown authority fields and install/remove operations are refused. The C# reply
parser correlates IDs/nonce and rejects extra/duplicate fields, changed protocol
or any enrollment/success claim.

The bridge calls coordinator_preparation. The current process has no independently
attested machine context and returns SETUP_NATIVE_HOST_REQUIRED. With explicit
trusted-host context, the same bridge enters the existing coordinator's default
SETUP_QUALIFIED_BROKER_REQUIRED refusal, without a journal or credential. No wire
field can supply that context or an operations provider. The native UI test
exercises the former path; isolated Python tests exercise the latter.

This is real preparation plumbing, **not an operational install dispatch**. The
legacy masked SYNTHETIC_ validation path remains unchanged in capability. Real
credential entry stays unavailable. The temporary child and PID-authenticated,
current-user/SYSTEM pipe are not a qualified cross-account elevated broker. Its
owned-child cleanup must never be reused to kill a persistent operational broker
or MSI on cancellation. No UAC/elevation path or execution switch was added.

URL binding is checked; live TLS/server identity is not attested. No server was
contacted. Existing approved-server constants still name staging; a separately
reviewed protected lab-server policy is required before testing another endpoint.
Do not contact staging to satisfy this gate.

## Broker components

BrokerImageLease retains the publisher/hash/protected-path checks and held file.
VerifyOwnedChild now compares kernel-reported process image and held-file volume/
file identity using QueryFullProcessImageName/GetFileInformationByHandle. Native
tests compare this newly built test process and a synthetic wrong file. They do
not launch or qualify a signed broker under another account.

DependencyClosure validates an independently provisioned 1–128-file flat roster,
main-broker presence, safe unique names, hashes and publisher pins for code. It
rejects extra entries, unlisted subdirectories, reparse/untrusted ACL paths and
holds verified files without write/delete sharing. Only deps/runtimeconfig JSON
metadata may use hash-only pins. No incoming request can supply this policy.
Shape/refusal tests pass; positive signed protected deployment is unavailable.
OS/runtime loads outside this roster, dynamic loads, ancestor-handle lifetime,
elevation, revocation freshness and cross-account caller authorization remain
unqualified. These components do not authorize or launch privileged work.

## MSI authorization coverage

| Execution path                                   | Current package enforcement                       | Required qualified boundary                                                  |
| ------------------------------------------------ | ------------------------------------------------- | ---------------------------------------------------------------------------- |
| Fresh install                                    | Startup sequencing corrected; no authorization CA | Trusted package/broker placement, protected provisioning and execution claim |
| Apps & Features / interactive / silent uninstall | Absent                                            | Fresh device/credential-bound durable server start claim before mutation     |
| Cached and old MSI                               | Absent; cannot retrofit old caches                | Reviewed supported transition and release block                              |
| Feature/component removal                        | Classifier only; no gate                          | Actual native action-state checks in trusted execute sequence                |
| Repair/reinstall                                 | Absent                                            | Dedicated authorization; no implicit uninstall approval                      |
| Major upgrade / old product removal              | Absent                                            | Authenticated package/product/ordering and durable lifecycle claim           |
| Rollback / partial failure                       | Absent                                            | Durable compensation and authorized reconciliation                           |

The new compiled LAB MSI has no authorization CustomAction. Standard removal
still bypasses CLI approval. No property, checkbox, request nonce, classifier,
MSI exit code or signature supplies server authority. No placeholder custom action
was added in place of missing PostgreSQL transactions/native qualification. Current
device-specific Super Admin/recent-MFA/expiry/replay/issuer rules remain unchanged;
current session/policy transactions and durable signed outcomes remain missing.
No prevention of privileged/offline OS administration is claimed.

## Artifacts, acceptance and next gate

Builds are the corrected unsigned LAB MSI, compiled existing WinForms integration
test host/bridge, and native security test executable. There is no operational
Setup release or new preview distribution package. Sidecars are required; no
artifact is installed, approved for download or published. Exact hashes, source
inputs, static extraction and test receipts are in WINDOWS_SETUP_PHASE2K_REPORT.md
under the task's external evidence directory.

Next requires an approved fresh Windows endpoint/recovery point, isolated synthetic
HTTPS/API/PostgreSQL and protected server/CA policy, publisher/signing/dependency
policy, trusted elevation/cross-account host, real LocalService proof and durable
server lifecycle/MSI gates. Use no workstation credential export or staging schema
shortcut. Actual install/reboot/outage/upgrade/removal testing is NOT RUN.

**Operational readiness: NO. Stop after Phase 2K.**
