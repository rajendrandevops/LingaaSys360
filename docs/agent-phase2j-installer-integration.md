# Phase 2J: installer integration components

22 November 2026. **Partial implementation; operational Setup remains blocked.**
No enrolled-state access, native installation/removal, service operation, backend
migration, staging connection, monitoring activation or publication is authorized.

## Executable components

`setup_installation.py` adds a callable orchestration sequence: trust preflight,
exclusive attempt reservation, MSI intent/result, enrollment intent/result,
service configuration/start, and service/backend evidence verification. Each
side effect follows a committed intent. Reopening an uncertain attempt cannot
retry it. MSI 3010 requires reboot review before enrollment; other failure codes,
malformed results and provider/journal errors require recovery. No automatic
uninstall, identity deletion, grant retry or credential reset occurs.

The local SQLite journal commits state and timestamped events atomically with
FULL synchronization, binds attempt/machine/package/API, excludes competing
attempts for the same machine, and binds enrolled device ID/UID before continuing.
It stores no authorization or credential. This is a local journal implementation,
not PostgreSQL removal persistence or a protected production audit store. Its
connection is explicitly caller-owned; no application database is opened. ACLs,
disk capacity, power-loss behavior, schema evolution, authenticated recovery,
backup/restore and hostile-user tamper resistance are not qualified.

`ExistingEnrollmentStep` calls the real existing enrollment implementation with
explicit stores/config/transport. Full or partial existing identity/credential
requires review. No broker-origin heartbeat is substituted for service proof.
Synthetic integration exercises the actual ASGI enrollment API and confirms that
a later service configuration failure preserves identity/credential and Unassigned
inventory. FileCredentialStore is used only in tests; operational hosting must
provide protected Windows DPAPI and verified HTTPS.

`BrokerImageLease.cs` verifies the existing protected-path/Authenticode policy,
opens the broker image without write/delete sharing, rechecks trust and verifies
the SHA-256 under the lease. The future launch host must hold it through launch
and peer handshake. Native synthetic checks test the file-sharing primitive and
unsigned rejection. No approved signed positive path, ancestor-handle lifetime,
dependency closure, elevated launcher or cross-account IPC is implemented by it.
It cannot launch software or grant installation authority.

The Python provider protocol is dependency injection, **not a security boundary**.
Production supplies no operations provider; default entry blocks before token use
or attempt reservation. Even synthetic completion of every callback returns
evidence pending and installation_succeeded=false. There is no activation flag,
operational IPC dispatch, native MSI runner or production success screen.
Authorization is passed only as an in-memory enrollment argument. Python/managed
string zeroization or resistance to privileged memory inspection is not claimed.

## MSI lifecycle remains unenforced

`msi_lifecycle.py` classifies native component action states into fresh install,
device-bound removal, repair/reinstall, authenticated upgrade/old-product removal,
or durable rollback compensation. Partial component removal is covered; caller
MSI properties never grant authority. Unknown states fail closed and every result
has execution_allowed=false. A classifier is not a CustomAction.

The unchanged actual LAB MSI has zero authorization CustomActions and starts its
service during MSI installation, before this proposed enrollment sequence. It
must not be used as an operational package. A reviewed package must separate
registration from post-provisioning service start. Qualified trusted execution
gates must precede component/service/file mutation, cover interactive/silent,
Apps & Features, feature/component removal, repair/reinstall, major upgrade,
rollback and cached/old-package transitions, and bind a durable server start claim.
Existing cached packages cannot acquire a gate retroactively. No removal bypass
is claimed fixed; local administrator/offline removal prevention is not claimed.

## Organization enrollment: implementation contract, not activation

Use a separate batch-policy/grant model; do not change the existing first-device-
bound general grant's max_uses. Proposed bounds remain subject to organization
approval: default one device, explicitly approved batches 1–100, validity at most
20 minutes. Each consume creates its own UID/device credential and Unassigned
device, without employee assignment or organizational-level inference.

Required records: organization policy ID/revision/epoch and revocation; hash-only
random grant with issuer/session/security generation, approved use limit, expiry
and used count; unique grant/device-UID redemption and attempt IDs; immutable
issuance/redemption/rejection/revocation/recovery audit. Never persist the grant
or returned device credential in installer audit metadata.

Required transactions: issuance checks current organization authority and recent
MFA; redemption locks current policy/issuer/session then grant and device scope
in one reviewed order, refreshes time after lock waits, verifies revocation,
security generation, expiry and remaining uses, and commits unique redemption,
counter, device credential binding and audit atomically. Concurrent duplicates,
rotation, revocation, policy changes, deadlocks, rollback and boundary-time expiry
need real isolated PostgreSQL tests. API paths/schema are not introduced here.

Lost enrollment responses are uncertain consumption, not permission to create a
new identity. Hash-only storage cannot redeliver the original secret. An explicit
authenticated recovery/rotation contract must be reviewed before batch activation;
neither HTTP retry nor local snapshot rollback solves this. Existing short-lived
device/current-credential-bound Super Admin/recent-MFA removal remains separate.
Durable removal attempts, current session/policy checks, atomic destructive-start
redemption and signed idempotent outcomes/recovery remain missing.

## Native and release gate

No updated Setup is built: none would contain a qualified operational dispatch.
The new compiled broker-security test executable is a diagnostic, not Setup or an
enrollment broker. Existing EXE/MSI/preview artifacts remain preserved and unsigned.
Release/download approval still defaults disabled; no catalog or trust key changes.

Next: approve one fresh disposable Windows endpoint with owner/identity/snapshot,
isolated synthetic HTTPS/API/PostgreSQL, LocalService CA trust and approved signing
or lab execution policy. Qualify service ACL/DPAPI/TLS/heartbeat/Unassigned/restart/
reboot/outage/duplicate behavior, then qualify signed broker placement/dependencies/
elevation/IPC, durable server lifecycles and MSI gates before operational Setup.
No native qualification is inferred from the isolated tests. Stop after Phase 2J.
