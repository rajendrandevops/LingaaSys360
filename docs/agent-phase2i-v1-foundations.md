# Phase 2I: Agent foundations, release approval and Downloads integration

22 November 2026. Operational installer, native service/collectors and production
distribution remain **BLOCKED**. Compilation does not require Proxmox or a VM.
No enrolled state, installed service, staging or operational database was accessed.

## Implemented

- Agent Downloads is a software-download page at the existing agent-management
  route. It no longer mounts AgentInventory, fetches directory data, repeats device
  rows or presents empty history/readiness boxes. Devices retains its inventory,
  assignment/history and heartbeat workflows. Existing records are untouched.
- One primary download action selects an approved Windows release/architecture.
  Empty or unqualified catalogs show an explicit unavailable state. Error/retry,
  busy/duplicate-submit protection and permission/session changes are handled.
  The approved infinity artwork/theme remain unchanged.
- The actual download blob, expected size, catalog SHA-256 and response digest
  must agree before an object URL/save is created. The filename is constrained to
  the safe catalog name. No unverified bytes are offered for saving.
- Existing artifact APIs retain agents:view and private/no-store/nosniff behavior.
  A published catalog entry alone no longer authorizes download. New
  release_approved metadata requires a valid, current, byte/version/ID-bound signed
  release decision. Unapproved/invalid downloads return the existing generic 404.
  This intentionally tightens compatibility for legacy published records.
- New session, queue and offline update-preflight modules are testable without a
  desktop, network, credentials, services or a VM. They are not wired into runtime.
- A pinned pipeline runs guarded tests, compiles a separately named EXE, calls the
  existing WiX LAB MSI builder, records hashes/metadata and leaves every production
  gate false. Original build scripts/spec, service name/paths and binaries remain.

## Release authority boundary

The protected server manifest may carry `release_approval` with exactly `payload`
and base64 DER ECDSA `signature`. Signing canonicalization is sorted-key compact
ASCII JSON, using P-256/SHA-256. Payload fields are:

```text
schema=1, approval_id(UUID), artifact_id, platform, architecture, version,
filename, size, sha256, format(msi|setup-exe), signer_certificate_sha256,
evidence_sha256, gates, issued_at, expires_at
```

All five gates must be actual booleans true: native_installation, broker_trust,
service_identity_proof, msi_removal_paths and release_review. Approval must currently
be valid, issued no later than now and last at most 90 days. The payload binds the
actual resolved artifact bytes/size and metadata. Unknown fields, wrong format,
bad signature/digest/key pin, missing/false gate and expired approval fail closed.

Trust comes **only** from separately provisioned, protected operator configuration:

```text
LINGAASYS_AGENT_RELEASE_APPROVER_KEY_FILE=<approved public P-256 PEM file>
LINGAASYS_AGENT_RELEASE_APPROVER_KEY_SHA256=<exact public-file SHA-256>
```

Both default empty. No private signing key, certificate credential or manifest-
supplied trust key is loaded by the API. No runtime configuration was set here.
The manifest and trust configuration must be read-only to the API and managed by
the approved release process. Withdraw a record or remove/rotate the trusted key
to deny later downloads. Approval is reusable for the same bytes while current;
it is not a device enrollment/removal grant.

This signature verifies the trusted authority's **release decision**. Linux API
code does not independently run Authenticode, witness a native installation or
prove that the authority told the truth. The separate approver must verify real
publisher signatures, protected broker/dependency closure, native service/backend
proof and every MSI removal path before signing. Test keys and synthetic PASS
claims are not release authorization. No approved authority/key/native evidence
exists yet; no diagnostic artifact was inserted in a production manifest.

External signing credentials must stay in the approved certificate store/HSM/
signing provider. The pipeline neither accepts nor embeds private keys, tokens or
passwords, and does not invoke an unapproved signer. No SDK signtool was found on
PATH or in the checked standard Windows Kits location. A signing provider and
its deployment policy remain prerequisites. Authenticode signing changes bytes:
recompute hashes, validate the signed package/payload and obtain a new bound
release approval afterwards. A self-signed test key cannot authorize production.

## Session helper and delivery foundations

`telemetry_foundation.py` separates a service-owned Session binding (ID, SID,
generation, connected/unlocked/RDP state) from helper frames. A future trusted WTS
adapter must establish the binding, rotate generation and retire keys/channels at
lock, disconnect, logoff or policy changes. Session 0 is rejected. RDP is denied
unless explicitly enabled. Policy defaults disabled and undisclosed.

Frames have a strict schema, 2-KiB bound, HMAC-SHA256 with a separate 32-byte
ephemeral key, exact device/session/SID/generation/policy binding, ordered sequence,
fresh timestamp and 1–60-second interval. Replay, mismatch and unknown content are
refused. Only ACTIVE/IDLE aggregates, explicitly allowlisted application basenames
and allowlisted normalized domains are accepted. No paths, window titles, URLs,
query strings, keystrokes, passwords, USB serials, screenshots or Live View frames.
Screenshots are refused even during active time, so none can occur while idle.

This is authentication **inside a future already-authenticated local channel**;
it does not implement native peer identity, protected key provisioning, elevation,
WTS lifecycle or a production named-pipe broker. No key is the device credential.
The existing Setup pipe remains validation-only/SYNTHETIC-only and is unchanged.
Privileged/memory-dump attacker resistance and key zeroization are not claimed.

The bounded outbox defaults to 64 events / 128 KiB, caps configuration, copies
events, refuses full queues without silently evicting unacknowledged events,
counts expired drops, binds device/policy, batches stable event IDs and rejects
unknown acknowledgements. Retry delay grows 1/2/4/8/16/32/60 seconds and stays bounded.
Checkpoint/restore requires explicit authenticated protection callbacks and AAD
binding. Tests use synthetic AES-GCM keys in memory. No plaintext fallback,
filesystem persistence, encryption-key provisioning, uploader or endpoint is
activated. Real DPAPI/ACL/atomic-journal/crash/disk-full behavior is unqualified.

`update_preflight.py` rejects malformed versions, equal/older versions and changed
bytes before native review. It never installs an update and always reports
execution_allowed=false. Positive publisher/native rollback, rollout authority,
atomic service replacement and current-identity preservation remain unimplemented.

## Backend compatibility and dependency order

| Capability      | Existing backend contract                        | Phase 2I / remaining gate                                                                                          |
| --------------- | ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ |
| Heartbeat       | Device credential + UID, existing device updates | Retained; native LocalService/TLS/reboot evidence still required                                                   |
| Active/idle     | Scoped stored activity intervals                 | Synthetic session/auth/frame/queue foundation; native helper/WTS adapter and device-authenticated ingestion absent |
| Foreground apps | Scoped stored application observations           | Allowlisted basename contract only; no native foreground collector or window-title collection                      |
| Domain usage    | Normalized stored domain observations            | Allowlist/domain-only contract; browser/OS transport, consent and attribution absent                               |
| USB             | Scoped stored attach/detach observations         | No native USB collector; do not infer serial collection from stored schemas                                        |
| Screenshots     | Protected sanitized media/retention/access rules | No capture; idle-time capture impossible because all capture frames are rejected                                   |
| Attendance      | Manual stored attendance/corrections             | No automatic attendance inference from a service heartbeat                                                         |
| Live View       | Authorized session/control-plane records         | No streaming, endpoint-consent transport or automatic activation                                                   |

The current `/monitoring/observations` write path is an authorized operator import,
not a device-credential ingestion endpoint. Do not send Agent events there using
administrator credentials or bypass its guards. Windows SID/session ID is not an
Employee UUID or organizational level. No mapping is inferred from username,
hostname, IP or employee category.

Implement in order: native core service proof; reviewed disclosure/retention and
WTS session/key provisioning; device-authenticated ingestion with current policy,
scope/idempotency/retention and durable PG transactions; protected recoverable
journal; actual active/idle helper; application/domain adapters; separately scoped
USB and media/Live View work only with explicit approval. Native evidence must
precede any operational-collector claim. Stored test observations remain synthetic.

## Organization enrollment remains disabled

Phase 2G's reviewed proposal remains the next contract: administratively owned
organization policy/revision, bounded 20-minute validity and approved 1–100-device
limits (default one), unique UID/random credential per device, hash-only grants,
revocation/audit and atomic current issuer/session/policy/limit checks. Machines
start Unassigned and mapping is a separate portal action. The existing general
grant binds to its first device; raising max_uses alone is incorrect.

No organization-policy endpoint/model/migration or activation was introduced.
Authority/scope decisions and actual isolated PostgreSQL concurrency/schema
qualification are still prerequisites. Existing grants/removal rules are retained.

## Build and installer status

`build_phase2i_candidate.py --plan` describes the stages without compiling. Actual
LAB compilation requires a fresh external output directory, explicit LAB-only
acknowledgement, a reviewed isolation runner and SHA-256, exact WiX/.NET binaries
and SHA-256 pins, installed WiX4.0.4/SDK10.0.404/PyInstaller6.22.3. It never installs
dependencies, runs Agent/Setup/MSI, calls msiexec, signs, publishes or contacts API.
Tests and immutable source hashes are checked before/after compilation.

The source/input recipe is reproducible and records exact outputs. Random MSI
identities/timestamps/compiler behavior mean byte-identical rebuilds are not
claimed. The result is a diagnostic EXE and **LAB MSI**, not an operational Setup.
The existing MSI family/service/path/security boundaries remain. It is unsafe
side-by-side with an existing Agent. A VM is unnecessary to compile, but native
installation needs a separately approved Windows endpoint.

The existing branded WinForms preview was reused as source architecture and was
not relabelled/rebuilt as a real installer. Trusted signed broker activation,
protected installation paths/handle lifetime, cross-account IPC, actual
LocalService credential proof, authenticated service/backend receipts and normal
MSI removal enforcement remain incomplete. Current MSI has no authorization custom
action and does not integrate CLI recovery setup. No success screen was enabled.

All native installer execute paths (interactive/silent/component/cached/repair/
upgrade/rollback) still need durable managed-removal authorization. Current CLI
device-bound Super Admin/recent-MFA/expiry/one-use/issuer checks remain intact.
Durable attempts/outcomes/current session-policy coordination, atomic destructive
start and authenticated idempotent completion remain missing. No absolute defense
against local Windows administrators or offline removal is claimed.

## Qualification boundary

Use the external Phase 2I report for exact artifacts, hashes/signatures, tests,
source-only task patch and original backup hashes. Source edits do not remediate
the shared build environment or deploy any service. Existing artifacts/credentials,
schema, source changes, branding and devices are preserved.

The isolated API tests explicitly use cryptography 50.0.2, Pillow 13.0.0 and pyOpenSSL 26.4.0
from the existing qualified library overlay with repository source ahead of its old
API wheel. The shared build environment was not replaced. The frozen TLS DLLs match
the existing Python interpreter (OpenSSL 3.0.16); its vulnerability/release baseline
is not certified here. No pyca cryptography module was bundled in the new EXE.
Dependency manifests/locks are unchanged. Automatic approval review rejected an
external advisory query because it would disclose project dependency names and
versions; the user chose to keep that re-audit blocked. No alternate advisory
service was queried and no current zero-vulnerability claim is made.

No production key, release approval, published package or monitoring policy was
created. A missing VM does not stop compilation or independent source tests; it
does block claims about installed service and real collection. Shortest next step:
approve one disposable Windows target plus synthetic trusted HTTPS/PG backend and
execution policy, then run Phase 2H's core service procedure. Signing/broker/removal
gates must be resolved before operational Setup/distribution. Stop after Phase 2I.
