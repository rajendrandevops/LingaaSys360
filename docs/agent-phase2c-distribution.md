# Phase 2C: Agent distribution and Unassigned Devices

This phase preserves the existing Agent, enrolled workstation and staging. It
does not install, stop, upgrade or remove anything there. Portal/API corrections
are source changes; staging still needs a separately approved deployment.

## Current functionality

- Agent Management already reads published artifacts through authenticated
  `agents:view` APIs. Downloads serve server files, not URLs containing enrollment
  grants. The Downloads panel now includes byte size, platform/architecture and
  explicit unavailable signature/Windows-version qualification, alongside version,
  status, publication time and SHA-256. No diagnostic candidate was published.
- A supplied manifest SHA-256 is now enforced rather than silently recomputed.
  Download validates the actual response bytes against the resolved size/digest,
  including drift after lookup. Missing/mismatched artifacts return the same 404
  response; private/no-store and nosniff headers are supplied. Invalid manifest
  members are ignored. Existing containment and permission checks remain.
- Legacy published records without a pin still calculate a current digest. This
  is backwards compatibility, **not** release approval or tamper attestation.
  The manifest is trusted operator configuration and must remain read-only to the
  API. The backend does not cryptographically verify Authenticode or certify native
  installer/uninstall behavior. Never promote a diagnostic binary by changing its
  status to published. Production distribution remains blocked below.
- General enrollment creates an Unassigned device unless a valid explicit
  employee-bound grant applies. The server never creates an employee from endpoint
  metadata. Heartbeat updates the existing device and does not assign an employee.
- Devices already supports assigned/unassigned/connectivity views, department and
  employee filters, stable hostname/UUID pagination, hostname/UID/employee search,
  and primary/latest-reported local-IP search. Network facts, received timestamp,
  enrollment and heartbeat status, full IDs, version and assignment/history are
  available in its existing drawer. These are stored observations, not live probes.
- Assignment already requires department selection, employee-ID/EC/name search,
  explicit UUID selection, name/department confirmation and a checkbox. Missing
  or ambiguous text cannot silently resolve to an employee. Server scope and root
  requirements for unassigned devices remain. History and audit are retained.
- Selected employee category is now displayed. Organizational level explicitly
  says it is not provided by the employee directory; category is not a level.
  The current Employee model/response has no qualified level mapping. Do not invent
  one from f4 organization structures, hostnames or Windows session usernames.

## Installer candidate: BLOCKED

The existing Phase 2A service EXE is an actual unsigned, versioned diagnostic
candidate. It is not Setup.exe, an MSI bootstrapper or a wizard. No new Agent
runtime code changed in Phase 2C, so the candidate was rehashed rather than rebuilt
under a misleading new installer name. See the task report for its path/hash.

The existing WiX source is a per-machine MSI with automatic LocalService and
protected state/log folders. It is not an EXE bootstrapper. It has no secure
enrollment wizard/broker, does not invoke the new CLI recovery configuration, and
its standard ServiceControl path can stop/remove the service without a grant.
No verified WiX/SDK/signing toolchain, signing identity or spare approved disposable
Windows guest was provided. The sole enrolled development VM is preserved.

Production release is blocked. An unsigned diagnostic must not be relabelled as a
professional installer or added to the published manifest to make Downloads work.
The UI honestly remains empty when no actual approved artifact is present.

## Required Setup architecture, not implemented

A future reviewed EXE bootstrapper may provide LingaaSys∞ branding using the
unchanged approved artwork, a clear list of actually implemented capabilities,
administrator elevation and a masked enrollment input. It must disclose existing
inventory/heartbeat behavior and unavailable collectors, without claiming active
monitoring, screenshots, Live View or tamper protection.

Use the exact approved HTTPS API base and existing authorization, stable UID and
machine DPAPI contracts. Do not require Employee ID for general enrollment; show
that assignment is an administrator action after enrollment. Certificate trust,
IP SAN, hostname and redirect verification remain mandatory.

Enrollment authorization must never be passed through MSI properties, command
lines, environment variables, transforms, response files or installer logs. A
trusted signed native broker with authenticated/protected IPC must deliver it to
the existing enrollment logic only after package/target approval. Masked input
alone does not prevent MSI logging. No such broker was fabricated in this phase.

The installer must establish protected binary/state/log placement and ACLs, use
LocalService, configure/read back recovery and verify the real service's backend
receipt for the same device before reporting success. SCM running alone is not
success. Server consumption and local persistence are not atomic: a lost response,
DPAPI failure or service failure must retain identity and enter explicit recovery.
Automatic deletion/re-enrollment/revocation is not a safe rollback substitute.

## Managed removal gate

Existing root/recent-MFA issuance gives device/credential-bound five-minute one-use
CLI removal grants with audit, expiry/replay/revocation checks. It does not gate
MSI/Apps & Features or privileged OS removal. Current installer-boundary adapter
still refuses readiness. No claim of protection against local administrators or
offline removal is made.

Before any production installer release, qualify durable uninstall attempt/outcome
persistence, current issuer/session/policy invalidation, one-use redemption/start
transactions, authenticated idempotent completion and explicit partial recovery.
No operational migration is authorized here. Then gate the trusted MSI execute
sequence before StopServices/DeleteServices/RemoveFiles, covering interactive,
silent, feature/component removal, repair/reinstall, major upgrade and rollback.
UI-only checks or caller-supplied properties are insufficient. Signed broker/IPC,
package identity and cached installer behavior require separate native review.
No enforcement code was invented around missing persistence/VM prerequisites.

## Employee import / HRMS prerequisites

The current authorized Employee directory/create/update APIs use unique employee
code, optional unique EC number, stable internal UUID, department, name, status and
category. There is no qualified CSV import or HRMS synchronization connector.
A future approved import needs field/department mapping, ownership/scope, explicit
external-system identifiers, dry-run validation, ambiguity/duplicate rejection,
inactive/transfer rules, idempotency, audit, atomic batches and rollback reporting.
Organizational level needs a reviewed persisted mapping/API contract. Do not make
an employee record or assignment from hostname, IP or the logged-in Windows user.

## Separate staging deployment plan — approval required

1. Review task-only changes, tests and preservation evidence. Keep current staging
   services/data and all enrolled endpoints unchanged during review.
2. Build versioned API/frontend images on an approved Linux builder, recording
   manifests/digests and source identity. No Docker image was built or published
   in this phase; the frontend host build is not a container qualification.
3. Qualify in a genuinely isolated HTTPS/PG environment with synthetic data: auth,
   artifact refusal/integrity, unassigned enrollment, assignment conflicts/scope,
   latest-IP search, stable paging, audit/history and same-device status.
4. Keep the Windows production artifact catalog empty/draft until signing, native
   wizard/service/reboot, recovery and MSI removal-gate evidence is approved. Use
   protected versioned storage, pinned checksum, independent Authenticode review,
   supported-OS matrix and release approval. No credentials belong in artifacts.
5. Only under separate staging authorization, back up/attest the target and deploy
   the reviewed API/frontend image digests using the existing runbook and HTTPS
   staging overlay. No schema change is required by this phase. Do not run normal
   startup migrations or reset existing volumes/state.
6. Use authorized synthetic accounts to smoke-test actual same-origin sessions,
   permissions, empty downloads and Unassigned/assignment/history. A production
   installer download must wait for its approved bytes and native evidence.
7. Roll back only the reviewed application images if necessary; do not roll back
   or delete device identities, credentials or assignment/audit history.

Native testing requires a separately approved disposable guest/snapshot, trusted
lab HTTPS/API/persistence, fresh synthetic identity, signed build policy and
reviewed service/installer/uninstall test scope. The existing enrolled VM and
staging database are not substitutes. Phase 2C stops here; no collectors, passkey
or Zimbra implementation follows automatically.
