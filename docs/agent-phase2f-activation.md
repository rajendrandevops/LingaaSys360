# Phase 2F: secure installer activation foundation

15 November 2026. **Production activation remains disabled.** No installed Agent,
enrolled identity/credential, staging API, database or MSI lifecycle was operated.

## Implemented source safeguards

- The existing removal API now reloads the recorded issuer at redemption. Grants
  from a demoted, inactive, deleted or password-reset-required issuer are rejected
  and retired. Restoring that account does not revive the rejected grant. Four
  actual in-process API tests failed before the fix and pass afterwards. The
  existing rejection audit is committed with retirement. No new API or permission
  was added. This does not prove current issuing-session or policy validity.
- `apps/agent/packaging/windows/activation/TrustProbe.cs` implements read-only
  protected-location, ancestor reparse/owner/DACL, Authenticode and pinned signer
  certificate checks. Code must occupy the exact Program Files broker path;
  untrusted writers, unknown ACL types and missing trust fail closed. This is not
  a launcher, UAC helper or installer. The compiled self-test uses Windows
  WinVerifyTrust to reject its own unsigned executable. No approved signed broker
  exists to qualify the positive path, full dependency closure or publisher policy.
- `installation_evidence.py` verifies six P-256-signed, role-separated, bounded
  results: MSI completion, service registration, LocalService credential access,
  authenticated heartbeat, matching device and Unassigned inventory. Every claim
  binds the expected attempt, device ID/UID, package, API, nonce and service
  instance. Future/expired claims, missing stages, wrong roles/signatures, changed
  identities and partial/duplicate evidence fail. Trusted keys come from trusted
  provisioning, never from an incoming receipt. Tests use synthetic keys/claims.

The evidence verifier deliberately returns `installation_succeeded=false`, even
when all contract signatures verify. Actual privileged collectors, backend signing
and a durable one-use receipt claim do not exist yet. A valid synthetic contract
is not native evidence. Rechecking a receipt is not an authorization mutation;
this verifier alone provides no persistent replay protection or execution grant.

## Broker readiness and recovery

The existing standard-user WinForms preview and protected named-pipe validation
remain unchanged. The preview rejects real credentials and install/enroll/uninstall
operations. Native tests repeat real synthetic pipe handoff and unexpected peer/
parent refusal. No new flag, elevated dispatch or unsigned enrollment path exists.
The new trust component is separately compiled and not wired into operational IPC.

The trust code checks protected paths but does not yet hold file/directory handles
through launch or qualify TOCTOU, loaded dependency trust, hostile-user impersonation,
cross-account pipes or elevation. Certificate verification is cache-only and fails
closed; a fresh enterprise revocation policy still needs qualification. A positive
signature alone is insufficient. Do not enable installation from these checks.

Existing enrollment/DPAPI/TLS/heartbeat code is reused unchanged. Its tested
post-enrollment outage preserves identity/credentials; server consumption and local
writes are not atomic. A partial install/enrollment must remain recovery-required,
retain state and obtain a fresh authorized recovery decision. Never reset state,
retry a consumed grant or report success from MSI exit/SCM-running alone.

## Durable uninstall transactions: BLOCKED, not implemented

The user authorized a new isolated Docker PostgreSQL instance, if safely available.
The explicit local Linux-engine `docker info` query failed because its named pipe
was absent. No engine was started and no container/volume/credential was created.
The normal host PostgreSQL, staging and historical clusters were not accessed.

There is no qualified disposable PG target. No operational migration, replacement
schema, new endpoint or mock durable provider was introduced. SQLite API regressions
are not durability/concurrency evidence for PostgreSQL. The existing grant adapter
still returns readiness false. Issuer checking above does not fill these gaps.

Minimum persistence/API work after target qualification:

| Record         | Required binding and constraints                                                                                                                                                                                                                        |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Removal policy | One disabled-by-default policy, monotonically increasing epoch; separate from organization/delegation rollout                                                                                                                                           |
| Approval       | Separate opaque/hash-only removal authorization; device/current credential, issuer/user/session/security generation, policy epoch, attempt/product/operation, expiry, revoked/used times; unique token hash and one pending approval per device/product |
| Attempt        | UUID, approval FK unique, device/product/operation, state/version, completion public key, current receipt sequence/digest, created/start/deadline/finish times; unique open attempt per device/product; checked states and monotonic transitions        |
| Event          | Attempt FK, unique attempt/sequence, event kind, previous/content digest, fixed sanitized error code, timestamp and actor reference; immutable events and atomic audit writes                                                                           |
| Outcome        | Attempt, unique receipt identity/sequence, signed digest/outcome and acknowledgement; identical duplicates return the original receipt, conflicting duplicates fail                                                                                     |

Before creating DDL, pin complete ancestry and intended target. Current source head
is f4 with parent e6; do not create an e6 sibling, stamp, change f4 or widen WebAuthn
guards. Qualify exact e6 then intended f4, catalogs, backup/restore and existing auth
contracts on disposable PG. A new removal child requires its own reviewed DDL.

Issuance, redemption/start and outcome are separate transactions. In a single
reviewed lock order coordinate policy, issuer/session, scope/device/assignment,
approval and attempt; refresh time after lock waits. Recheck current root, strong
recent MFA, session/revocation/security generation, policy epoch and device credential
atomically with one-use claim and audit/events. A last-moment start check is needed.
Existing handlers own commits/acquire locks, so bolting on later checks does not
qualify concurrency. Test concurrent redemption/revoke/rotation, authority/policy
changes, expiry while waiting, deadlock/timeouts, rollback and idempotent outcomes.

Completion identity must survive device-credential retirement. Signed attempt-bound
outcomes require protected key/journal storage, canonical bytes, sequence/nonce,
durable acknowledgement and timeout/partial-failure recovery. Offline/uncertain
outcome remains pending/recovery-required. Recovery requires new current authority;
it must not replay destructive work or accept a client success boolean.

## MSI execution boundary

Read-only inspection of the preserved actual LAB MSI found **zero CustomAction
rows** and its unchanged standard service lifecycle. None of these paths has a
qualified authorization gate:

| Path                                             | Required native boundary, currently absent                                                                                      |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| Apps & Features / interactive / silent uninstall | Execute-sequence authorization before service/component/file mutation, independent of UI                                        |
| Feature/component removal                        | Evaluate actual component action states; do not rely only on REMOVE=ALL                                                         |
| Repair/reinstall                                 | Dedicated approved lifecycle; no silent authorization inheritance                                                               |
| Major upgrade                                    | Authenticate package/product and old-product removal ordering; caller properties such as UPGRADINGPRODUCTCODE are not authority |
| Rollback                                         | Qualified durable compensation/recovery, not a fresh uncontrolled removal                                                       |
| Cached/old MSI                                   | Existing cached packages do not retroactively acquire a gate; explicitly handle supported transition and release block          |

Immediate preflight alone is insufficient: a trusted deferred boundary must precede
ProcessComponents/StopServices/DeleteServices/RemoveFiles as applicable. No caller
property, checkbox, argument or package signature replaces fresh server approval.
Production remains blocked across all paths. Privileged/offline OS removal cannot
be prevented by this workflow and is not claimed as tamper protection.

## Controlled qualification and stop

1. Supply a running approved Linux builder/engine that can create a new isolated
   no-published-port PG instance with unique volume/credentials and synthetic-only
   owner/system-ID manifest. Do not start existing services to obtain a pass.
2. Qualify schema/transaction/restore contracts before implementing operational
   migration/API coordination and durable signed outcomes.
3. Supply signing/publisher policy and an independently approved protected broker
   deployment. Review all dependencies, elevation, IPC and launch handle lifetime.
4. Use a new snapshot-capable Windows guest, synthetic identity and controlled
   trusted HTTPS lab API. Never export the enrolled workstation's credential.
5. Only after separate operational approval, qualify install/ACL/LocalService DPAPI,
   boot/restart, real signed service/backend receipts and current Unassigned status;
   then remove/offline/replay/expiry/repair/upgrade/rollback and partial recovery.

**Production readiness: NO.** This phase corrects a real API authorization defect
and supplies tested trust/result-contract components. Durable uninstall transactions,
MSI enforcement, operational broker activation and real installation remain blocked.
No unsigned package is published. Stop after Phase 2F.

References: [Microsoft WinVerifyTrust](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust),
[WINTRUST_DATA flags](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_data).
