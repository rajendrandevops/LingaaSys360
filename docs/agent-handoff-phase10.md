# Agent handoff after the Phase 10 web quality gate

21 November 2026. Handoff only. No Agent development, installed-state access,
native installation, service operation, migration or staging action is authorized
or performed by this document.

## Current source identity

| Component              | Source version / qualification                                                                                                |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| Web application        | 0.1.0; LingaaSys∞ product branding; React 19.3 dependency contract retained                                                   |
| Web build tools        | Vite 6.4.6; typescript-eslint 8.73.0; TypeScript 5.8 contract retained                                                        |
| API                    | 0.1.0; Python >=3.12; existing reviewed 43-package Linux lock retained                                                        |
| Agent protocol/package | 0.1.0; no Phase 10 runtime changes                                                                                            |
| Qualification host     | Node 24.20.0 / Windows; fresh isolated frontend dependencies                                                                  |
| Docker build target    | Existing pinned Node 22.23.5; declared dependency engine compatibility checked, actual Linux image/runtime not qualified here |

Repository HEAD remains the pre-existing working-tree baseline. No commit/tag or
release publication identifies these local changes. Use the Phase 10 report's
source hashes and task patch for review.

Shared development node_modules/.venv remain unchanged and may contain older
dependencies. Provision a clean reviewed environment from the updated manifests;
do not treat the enrolled workstation's shared environment as remediated. The
external API overlay is not an Agent build environment.

## Enrollment and heartbeat baseline

The operator previously reported successful enrollment against
https://172.16.49.59/api/v1, a console Heartbeat accepted result and one online
device. Phase 10 does not independently reattest that native/staging state and
does not read its identity, credential or DPAPI blob.

The retained contract uses persistent device_uid, separate server Device.id,
device-bound credential authentication, verified HTTPS and redirect refusal.
Enrollment consumes server authorization; heartbeat updates the existing device
through /api/v1/agent/heartbeat and never creates another identity. A recent
server-received heartbeat is not proof of a live collector or SCM health.

Phase 2A's source has LocalService, boot startup, shutdown handling, bounded network
backoff, default 60-second heartbeat and cooperative per-state file locking.
Actual LocalService DPAPI/ACL/TLS access, reboot/crash recovery and one-process
behavior still need an approved disposable native guest. Do not reset, export or
regenerate the enrolled workstation's state to make a test pass.

## Installer status and release blockers

Last recorded artifacts, not newly rebuilt or signed in Phase 10:

- Diagnostic service EXE label 0.1.0-service-2a.1, SHA-256
  661c05ee870f03c8594502ca54e215236888402d9430861f5d5bb77b4bb04131.
- Genuine LAB MSI, SHA-256
  1fd817512d0c231cd27818f147cdbeb6afc9570c900efb3f1cc778e46241058d.
  Compilation/table/payload checks are not native installation qualification.
- Framework-dependent WinForms preview ZIP, SHA-256
  4cf1dc253aa460316fed6ef6e751e5c4f5fc452f4d9886f235625f84e0589685.
  Keep its sidecars together. It is a validation preview, not an operational Setup.

The preview accepts synthetic input only. Its protected pipe tests are real local
transport tests, but no trusted elevated enrollment/install broker is activated.
Phase 2F supplies a trust probe and signed evidence contract; positive publisher
trust, dependency closure, launch-handle/TOCTOU, cross-account IPC and real service
proof remain unqualified. Its evidence verifier cannot report installation success.

The ordinary MSI removal path still bypasses CLI removal approval. Existing
device-bound grants retain Super Admin/recent-MFA, expiry, one-use and revocation
checks; issuer revalidation rejects retired authority. Durable attempts/outcomes,
current session/policy coordination, atomic redemption/start, signed idempotent
completion and partial recovery remain missing.

Every interactive/silent/component removal, repair, reinstall, upgrade, rollback
and cached-MSI path needs qualified execute-sequence enforcement. UI properties
are not authority. No absolute protection against local administrators or offline
OS removal exists. Signing and approved publisher/enterprise deployment policy
remain release requirements. Keep production downloads empty/draft until qualified.

## Missing monitoring capabilities

Active/idle, screenshot capture, USB detection, application/URL collection and
Live View streaming/remote control/endpoint-consent transport remain unavailable.
Stored observations, manual attendance, configuration and synthetic browser data
do not establish endpoint collection. Employee category is not organizational level.
No collector or production WebAuthn feature was activated during the UI sprint.

## Safe next development order

1. Approve an independently isolated PostgreSQL target with unique identity,
   synthetic data, private networking/storage and verified cleanup boundaries.
   No qualified target was supplied here. Historical Docker-engine absence is not
   a current engine assessment; do not start existing services to obtain a pass.
2. Qualify intended migration ancestry/catalogs and real PG locking/concurrency,
   rollback, authority changes and durable outcomes. Do not stamp or apply schema
   to staging, weaken e6/f4 guards or substitute SQLite for PostgreSQL evidence.
3. Provide a fresh approved Windows guest/snapshot, synthetic identity and trusted
   HTTPS lab API. Never export the enrolled workstation's credential into it.
4. Qualify LocalService state ACLs, DPAPI, TLS trust, shutdown/boot/recovery and
   duplicate-process prevention before operational installer activation.
5. Implement/review signed broker placement, protected cross-account IPC, durable
   removal lifecycle and all MSI execute gates. Require real service/backend
   receipts for matching identity and Unassigned inventory before success.
6. Qualify signed install/upgrade/repair/removal/offline/partial-failure paths in
   that disposable guest, then seek separate release/deployment approval.
7. Only after these gates, review multi-user active/idle architecture: Session 0
   separation, locked/disconnected/RDP sessions, attribution, privacy/consent and
   narrowly scoped IPC. Do not add other collectors automatically.

Operational Agent/installer readiness: **BLOCKED**. Staging deployment/native
qualification: **NOT VERIFIED in Phase 10**. No follow-up development starts
automatically. See the retained Phase 2A–2F documents for the detailed lab boundaries.
