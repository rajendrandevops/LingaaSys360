# Phase 2M: durable managed-installer lifecycle

23 November 2026. Source implementation; **PostgreSQL/native qualification blocked**.
No policy/key is seeded, migration applied, MSI run, or operational host enabled.

The API adds four tables: installer_lifecycle_policy, installer_operations,
installer_start_claims and installer_operation_receipts. Draft revision
a2m2026112301 follows the existing guarded f4a83b29d610 revision. Neither that
ancestry nor the new PostgreSQL triggers is qualified by SQLite tests. Migration
downgrade refuses automatic history deletion; archival recovery needs approval.

## Transaction contract

POST /api/v1/installer-lifecycle/operations requires root Super Admin and recent
MFA. It issues a five-minute approval bound to issuer/session/security generation,
policy revision, machine ID, package digest and operation kind. Existing-device
operations additionally bind Device UUID/UID and current credential hash. General
enrollment/removal grants and device credentials retain their existing meanings.
This separate approval is not an extension of a legacy removal code.

start, bind, outcome and status are POSTs carrying a strict, canonical P-256
broker-signed message with 30-second validity and operation/machine/package/kind/
claim binding. Only an independently provisioned server policy key is trusted.
There is no trust-key upload or enable endpoint. Device credentials are input-only
masked values, never journal/audit/response fields. The existing verified HTTPS
transport and redirect refusal are reused; no staging default is introduced.

Locks follow issuer -> session -> singleton policy -> device -> operation.
Current root authority, active session, security generation, absolute/idle expiry,
MFA freshness, authentication policy, approval expiry/revocation, policy revision
and current device credentials are checked at the first start. The policy lock
serializes this subsystem, including initially absent machine reservations.
Uniqueness covers request IDs, active machine/device, operation start and claim ID.
State, claim and audit commit together before any future execution acknowledgement.

Same-ID retries reconcile the existing claim; a new destructive claim is denied.
After a lost reply, use a fresh signed status request, not a fresh approval/claim.
Failed, completion-pending and recovery-required attempts retain reservations.
Only an approved, never-started operation can be revoked to release its reservation.
Revocation after start records recovery-required and retains the consumed claim.
Revocation currently requires the issuing root account; cross-issuer recovery is
not implemented. Receipt IDs/digests are idempotent; conflicting outcomes are denied.

Install binding requires an existing newly consumed general enrollment belonging
to the issuer, current device credential, matching UUID/UID and Unassigned state.
It never resets identity or consumes a single-device grant on another host.
Signed broker completion is recorded only as completion_pending. Every response
has installation_success=false and execution_allowed=false. Real native/service
proof, a signed execution capability and final durable completion are still missing.

## Broker and MSI boundary

lifecycle_backend.py implements signed start/status/bind/outcome requests and reuses
UrlLibTransport through an exact HTTPS target check. Its signer/transport are trusted
host dependencies, not a security boundary established by interface conformance.
DurableInstallerAuthority connects to the Phase 2L require interface but always
refuses native activation. OperationalBrokerHost and Wizard remain unchanged.

ManagedLifecycleGate.wxs is a **non-shipping integration fragment**, excluded from
the LAB builder. It declares checked unconditional preparation, deferred begin,
rollback recording and commit recording with no impersonation and hidden deferred
targets. It requires an independently qualified signed native custom-action DLL;
the DLL exports and broker/server invocation are **not implemented**. No caller
property, client acknowledgement or classifier can authorize mutation.

msi_execute_authorization.py checks extracted action types and sequence order,
including begin before ProcessComponents, StopServices, file/service/registry/
folder changes and RemoveExistingProducts. It rejects an early major-upgrade
removal. Its scope check reuses msi_lifecycle.py. Static validation never permits
execution. The existing LAB MSI still has no CA. Interactive/silent/feature/repair/
upgrade/removal/rollback native coverage remains blocked; old cached packages
cannot be retrofitted. No claim of secure standard uninstall is made.

The sequence boundary follows Microsoft's [deferred-action rules](https://learn.microsoft.com/en-us/windows/win32/msi/deferred-execution-custom-actions)
and [system-change sequencing requirements](https://learn.microsoft.com/en-us/windows/win32/msi/installinitialize-action).
Native qualification must also address ownership across MSI script execution,
old-product sequencing, rollback without network availability and durable outcomes.

## Enterprise recovery and release gate

Do not ship a blocking MSI until an independently approved enterprise recovery
route is qualified. If the server is unavailable: stop new mutations, preserve
signed package/attempt/claim and local journal evidence, isolate the endpoint as
approved, and escalate to named enterprise security and endpoint owners. Record
their out-of-band identity checks, exact device/operation/package, time-bounded
approval and recovery action independently of the unavailable service. A separately
reviewed offline recovery tool/permit is not implemented here. No public MSI
property, reusable bypass password, TLS exception or automatic unlock is supplied.
Existing enterprise OS recovery/reimage remains subject to that organization's
approval; preserve/reconcile backend audit and consumed grants on restoration.
Do not clear identity or blindly re-enroll. A disposable guest snapshot restore is
not managed uninstall qualification. Local/offline administrators cannot be
absolutely prevented from removing software.

Required before activation: approved disposable Windows and PG/HTTPS targets;
reviewed migration ancestry/roles; real PG locking, rollback, crash/durability and
revocation races; publisher/protected-path/signing bootstrap and cross-account IPC;
native CA exports/compiled tables/all MSI paths; service/backend proof producers;
server-signed execution/final receipts; and tested independently authorized recovery.
No installer/diagnostic build or automatic follow-up phase is part of Phase 2M.
