# Phase 2G: service source corrections and native qualification gate

21 November 2026. Source/isolated regression progress only. No disposable Windows
guest is approved; the operator explicitly confirmed this. No service installation,
removal, startup, shutdown, reboot or staging operation was performed. Existing
enrollment state and credentials were not inspected or modified.

## Confirmed corrections

The running service reloaded state without retaining its initial enrollment
binding. Its transport separately reloaded the same file for URL and loopback
policy. Synthetic before tests demonstrate changed UID/device/server acceptance
or a response mismatch after transmission, and additional independent state reads.
This is a source defect, not a confirmed incident on the enrolled workstation.

`AgentServiceRuntime` now binds device UID, server device ID, API destination and
loopback policy. A different binding pauses before credential access or transport
creation with fixed `AGENT_SERVICE_IDENTITY_CHANGED` diagnostics. No new identity
is saved and no enrollment is attempted. The initial unenrolled waiting state can
bind its first enrollment. Same-identity credential recovery and nonidentity
metadata updates still work. Restoring the original state permits its heartbeat;
the service never performs that restoration itself. A restart establishes a new
binding only after the existing protected startup checks; this is not protection
against a privileged state-file writer.

The service transport now uses the same checked runtime snapshot as the payload,
without extra state-file reads. This does not provide transactional credential
rotation, tamper protection or a persistent signed-state contract.

The Windows ACL checker counted inherit-only ACEs toward access to the current
directory. It now excludes them from effective rights while retaining its strict
principal/type allowlist. Three genuine Windows security-descriptor fixtures failed
before correction and pass afterwards. No real filesystem ACL was changed. This
follows [Microsoft ACE semantics](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-ace_header).

## Evidence and artifact

The external Phase 2G report folder contains the exact current hashes, absolute
backups, task patch, guard receipts, build inputs and artifact verification:

`%TEMP%\LingaaSys360-Agent-Phase2G-20261121-113315`

The original Phase 2A EXE, first LAB MSI and Phase 2E ZIP were rehashed and match
the Phase 10 handoff. EXE and MSI remain NotSigned. The ZIP is an archive; its
historical preview qualification is not a new positive publisher-trust result.

New candidate: `candidate\LingaaSys360Agent-0.1.0-service-2g.1-x64.exe` under the
report folder. It is an unsigned diagnostic service EXE, not Setup or MSI.
Protocol/package version remains 0.1.0. Static PE/PyInstaller checks verify AMD64,
the changed code markers and absence of credential/state members. The original
spec, protocol version, earlier outputs and MSI are unchanged. No new MSI is
needed to conceal the still-unqualified installation/removal boundary. No candidate
was published, installed or executed.

Tests: 375 Agent/API/installer security regressions pass, including 13 new focused
cases. The first seven cases produced six before failures; three additional ACL
cases all failed before correction. Native SCM entry points are blocked by the
runner; tests replace them with fakes. HTTP uses ASGI and memory SQLite, not TLS
or PostgreSQL. Existing tests also exercise machine-scope DPAPI with a newly
generated synthetic value in a temporary directory under the current user. This
limited native primitive result does not attest LocalService/cross-account access.
No installed Agent credential is involved. The report distinguishes those results.

## Native target: blocked

Read-only host inventory reports Dell hardware with HypervisorPresent true,
vmcompute stopped, no Get-VM command and no checked standard VMware/VirtualBox
installation. This does not prove that every virtualization option is absent or
that nested virtualization works. No VM disk or enrolled workstation state was
searched. No feature, service, VM or virtualization setting was changed.

Current .NET SDK 10.0.404 and WiX 4.0.4 were checked by explicit paths. The Agent
build used installed Python 3.12.10, PyInstaller 6.22.3, pywin32 312 and psutil 7.2.2.
No dependencies or runtimes were installed or upgraded.

Required before real service tests: an explicitly approved fresh Windows guest
with owner/VM identity, clean snapshot/recovery reference, host/network isolation,
separate state/storage and synthetic lab device. Supply trusted HTTPS with the
correct SAN and CA for LocalService, a qualified isolated API/PG target, approved
binary/signing policy and separately approved native test scope. Never import this
workstation's device state or credentials. Existing host hypervisor metadata is
not such approval. Follow Phase 2A's controlled procedure only after these gates.

Blocked real tests are installation/readback, actual LocalService ACL and DPAPI,
service-account TLS, authenticated heartbeat from that process, startup/shutdown,
restart/crash recovery, reboot autostart and cross-process one-loop operation in
the installed deployment. Existing isolated loop/backoff/stop/SCM mocks pass but
do not qualify these native results.

## Enrollment and removal remain separate

Current general enrollment has a 20-minute lifetime and normally one use. It
creates an Unassigned device with its own persistent UID and unique credential.
Employee-bound enrollment has a separate remaining-device limit (up to five) and
assignment behavior; it is not an organization-wide deployment policy. General
enrollment sets its device binding on first use, so merely raising max_uses is
incorrect. Existing authority, recent-MFA checks, audit and replacement rules are
unchanged.

Proposed next organization policy contract, **not implemented or activated**:

- Explicit reviewed organization scope and policy revision; approved issuer scope
  independent of employee category/hostname. Policy administration requires current
  Super Admin and recent strong MFA. Retain existing issuance authority until a
  replacement contract is approved.
- Default one use; explicitly approved batches bounded to 1–100 devices, maximum
  20-minute validity, no unlimited grants. These are proposed review bounds, not
  current server behavior or a caller-controlled bypass.
- Hash-only opaque authorization, unique UID and random credential per device;
  general enrollment always Unassigned. No shared device credential, Employee ID
  prerequisite, command-line token or automatic reuse after an uncertain response.
- Current issuer/session/policy checks, explicit batch revocation and expiry/use
  limits rechecked atomically after locks; audit issuance/redemption/rejection and
  each device result without secrets. Coordinate competing use/UID/credential
  changes under real PostgreSQL tests. Lost receipts enter explicit recovery.

This needs a reviewed organization/policy model/API contract, supported schema
ancestry and disposable PostgreSQL concurrency/rollback evidence. No schema,
migration or production enrollment authorization was changed here.

Removal remains a separate five-minute device/current-credential-bound one-use
approval with Super Admin/recent-MFA and existing expiry/replay/issuer checks.
Durable attempts/outcomes, current session/policy coordination, atomic start and
signed idempotent completion remain blocked. The ordinary MSI removal bypass is
not fixed. Every interactive/silent/component/cached/repair/reinstall/upgrade/
rollback path still requires a qualified trusted execute boundary. Do not claim
prevention of privileged Windows or offline removal.

## Installer and monitoring order

The branded wizard and protected pipe are synthetic validation only. Signed
protected broker placement, positive publisher/dependency trust, handle-lifetime
TOCTOU, elevation/cross-account IPC, LocalService proof and actual backend receipts
remain missing. No live operation was connected to the preview. MSI exit or SCM
running cannot establish installation success.

First qualify the disposable Windows/HTTPS/PG environments; then real service
identity/DPAPI/TLS/boot/recovery; then durable authorization and signed broker/MSI
gates, and only then native installer release tests. Active/idle follows as a
separately approved multi-session design covering Session 0, RDP/locked/disconnected
sessions, privacy and attribution. Application monitoring follows only after that
contract, with explicit disclosure/minimization and scoped IPC. No collector,
screenshot or Live View capability was added.

**Production readiness: BLOCKED.** Source corrections and a separately versioned
binary exist; reliable installed service and operational installer are not yet
qualified. Preserve all prior phases. Stop after Phase 2G.
