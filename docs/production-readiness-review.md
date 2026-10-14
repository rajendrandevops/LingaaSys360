# LingaaSys360 production readiness review

Reviewed locally on 2026-10-09. Release scope confirmed by the owner:
**administration, live monitoring and a Windows agent**.

Update on 2026-10-10: the refresh, idle timeout and Settings contrast defects are
addressed in [session stabilization](session-settings-stabilization.md). The
remaining release blockers in this review still apply.

## Decision

**NO-GO for production.** The repository contains a useful administration
foundation, hardened MFA, a verified local recovery baseline and an agent
enrollment/heartbeat prototype. It does not yet implement the complete monitoring
product or a validated Windows distribution and production operations system.
Passing existing tests cannot establish readiness for features those tests do not
exercise. This review includes initial fixes, not completion of the full release.

The review inspected frontend navigation/state/data access, domain routes and
permissions, authentication boundaries, agent transport/credentials/service/
packaging, migration/recovery evidence, dependencies and the Jenkins pipeline.
No production/remote system or primary database was accessed in this review.
No primary migrations, real account changes, package installation, deployment or
Git push occurred. Earlier uncommitted work was preserved.

## Verified work and its limits

| Verification                                                                                | Actual result                                                                            |
| ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Existing isolated backend/startup/agent tests before fixes                                  | 246 passed                                                                               |
| Complete isolated suite after URL-security fixes                                            | **263 passed**, 0 failures, 59.80 seconds                                                |
| Backend/startup/agent breakdown                                                             | 187 API + 19 startup + 57 agent cases                                                    |
| Existing frontend authentication/settings tests                                             | 9 + 6 passed                                                                             |
| Added route-decoding tests                                                                  | 2 passed                                                                                 |
| TypeScript, ESLint, Prettier, production frontend build                                     | PASS after fixes                                                                         |
| Ruff lint: API, agent source, new security tests and startup scripts                        | PASS                                                                                     |
| Git whitespace check                                                                        | PASS                                                                                     |
| Real Chrome: fresh login → Dashboard                                                        | PASS                                                                                     |
| Real Chrome: create department through form                                                 | PASS on synthetic database                                                               |
| Real Chrome: assign device → employee appears                                               | PASS on synthetic database                                                               |
| Seeded employee without device appears in directory                                         | **FAIL**, confirmed product gap                                                          |
| Desktop route sweep                                                                         | 11 additional screens rendered; no page-wide horizontal overflow                         |
| Mobile sweep at 390 × 844                                                                   | Dashboard, departments, employees, devices, settings rendered without page-wide overflow |
| Malformed employee URL                                                                      | PASS after fix; application shell remains rendered                                       |
| Actual Windows install/service/DPAPI/reboot/upgrade/uninstall                               | NOT RUN: no approved Windows test execution in this review                               |
| Live collection, screenshot capture, streaming and complete telemetry flow                  | NOT RUN: implementation incomplete                                                       |
| Browser MFA/recovery/admin workflows, all roles, all error states                           | NOT exhaustively tested; existing API/SSR coverage is not a browser certification        |
| Browser accessibility audit, screen reader, dark-theme matrix, cross-browser and load tests | NOT RUN comprehensively                                                                  |
| Public dependency advisory/CVE scan and production infrastructure verification              | NOT RUN; this was local-only                                                             |

Python tests used the existing isolated runner: dotenv and PostgreSQL/network
connections blocked, in-memory SQLite fixtures, and temporary agent state. The
browser used the real React frontend and FastAPI backend with a fresh, exact-path
SQLite database, generated synthetic credentials, a private Chrome profile and
separate temporary loopback ports. A per-run response marker identified the test
API. PostgreSQL connections and dotenv were blocked before app imports. Browser
external traffic was directed to an unavailable local proxy. Only newly created
test processes were stopped; the generated password file was removed.

Final browser evidence is under ignored
`apps/api/.venv-test/ui-audit-w5ilxwe1/`: `results.json` and 14 screenshots.
The harness completed successfully; **completed does not mean every expectation
passed**—its unassigned-employee check is false. Synthetic SQLite/profile/log
artifacts remain private. The ad-hoc harness source is
`apps/api/.venv-test/production_ui_audit.py`; it is not a maintained CI browser suite.
Earlier harness attempts corrected a dashboard wait, a button selector and DOM
serialization assertions; those harness failures were not authentication defects.

Test XML: `apps/api/.venv-test/production-readiness-tests-final.xml`.
The earlier 34 PostgreSQL MFA concurrency cases and verified custom backup/restore
remain historical evidence in `docs/mfa-postgresql-verification.md` and
`docs/local-stabilization.md`; they were not rerun or represented as new results.
This review does not freshly certify the primary database revision or backup age.

## Initial fixes implemented

1. **Fresh authentication screen styling.** `ops-primary` styles were loaded by
   lazy operational pages, leaving a fresh login button browser-default styled.
   `apps/web/src/main.tsx:7` now loads shared operational styles eagerly.
   Fresh-profile Chrome confirmed white text on `rgb(8, 106, 95)` with the branded
   radius. Existing branding and application architecture are retained.
2. **Malformed navigation.** `App.tsx` decoded employee/tab fragments without
   handling invalid percent/UTF-8 sequences. `apps/web/src/lib/routes.ts` now
   safely decodes or returns no segment. Two tests and an actual browser malformed
   URL verify the shell remains available.
3. **Agent HTTP origin validation.** Prefix matching accepted examples such as
   `http://localhost.example.invalid` and user-info lookalikes. Parsed validation
   now requires HTTPS or an exact loopback HTTP host, rejects URL credentials,
   query strings, fragments, whitespace/backslashes and invalid ports, and emits
   fixed diagnostics. `UrlLibTransport` validates again so a persisted server URL
   cannot bypass the check. Seventeen new pure tests perform no network access.
   This does not yet harden HTTP redirects; see R8.
4. **Test dependency declaration.** Replaced `httpx2>=2,<3` with
   `httpx>=0.28.1,<0.29` in `apps/api/pyproject.toml`. Fixtures actually import
   `httpx`; 0.28.1 is the version already verified in the isolated Python 3.14
   environment. No packages were installed or updated. A fresh dependency-resolution
   build remains a release gate.
5. **Frontend regression gate.** Added `npm run test:ui`, covering authentication,
   settings and route tests, to `npm run check`. The previous check command built
   the UI without running these tests. Existing Jenkins use of `npm run check`
   will pick up this gate once the reviewed source is available to it; Jenkins
   itself was not modified or executed.

## Prioritized findings

P0 blocks the requested release. P1 must be resolved or explicitly scoped out
before a production candidate. P2 addresses usability, scalability or maintenance
and requires an agreed acceptance threshold. Findings marked source-derived need
the specified environment tests; they were not exploited against real accounts.

### R1 — P0: department and object authorization is absent

The predefined Department Manager role exists (`admin/router.py:66`), but `User`
has roles and no user-to-department membership relation (`models/entities.py:39`).
`require_permissions` checks permission names only (`auth/dependencies.py:83`).
Department/device/employee repositories query global records or a supplied ID;
search, summary, usage, policies, productivity scopes and audit queries do not
enforce the requester's authorized department set.

Evidence: `domains/departments/repository.py:9`, `domains/departments/router.py:33`,
`domains/devices/repository.py:19`, `domains/devices/router.py:290`,
`domains/devices/router.py:335`, `domains/search/router.py:14`,
`domains/monitoring/router.py:13`, `domains/monitoring/router.py:37`,
`domains/policies/router.py:57`, `domains/productivity/router.py:57`,
`domains/admin/router.py:682` (all under `apps/api/app/`).

Implement explicit department assignments and a reusable server-side scope policy
for both collection queries and direct objects. Zero assignments must deny scoped
access; multiple assignments use only their authorized union. Unassigned devices
and unscoped historical records need a privileged administrative queue, not global
manager visibility. Historical events retain their department at event time;
moving a device must not grant its previous department's history to its new manager.
Do not infer administrative scope merely from a role-name string. Test direct IDs,
search, counts, assignment changes, reports, exports and audit access separately.
An additive migration and explicit backfill policy will be required; no migration
was created or applied in this review.

### R2 — P0: live monitoring is not implemented end to end

`MonitoringPage.tsx:291` renders empty table bodies; filters do not query telemetry.
`monitoring/router.py:37` reads observations but always returns `records: []`.
Activity, screenshots, USB, attendance, alerts, reports and Live View are not
working simply because their pages render. The agent runtime sends heartbeats,
not the requested collection/streaming workload.

Implement versioned ingestion, bounded local buffering, replay/idempotency rules,
device credential revocation/rotation, ingestion limits, processing workers,
retention jobs and scoped query APIs before connecting monitoring UI controls.
Live View needs its own authenticated, time-limited, auditable session and streaming
channel. Plan Windows user-session capture separately from the service process.
Collection must be explicitly enabled for managed endpoints, visibly documented,
and limited to approved data. Keystrokes, credentials, messages, microphone/webcam
capture and covert collection are not part of this release plan.

### R3 — P0: employee lifecycle is tied to devices

`data/operational.ts:80` derives employees solely from assigned devices, while
`hydrateOperationalData` fetches only departments and devices. The API employee
list also selects only assigned employees (`devices/repository.py:46`). There is
no independent employee POST/PATCH/DELETE lifecycle in the route inventory.

Browser proof: a synthetic employee persisted in an existing department was
absent from Employees and the department's displayed employee count. Assigning a
device creates another employee and makes that employee visible. An employee-only
viewer without device permission also receives no device-derived directory.

Implement independent employee CRUD/list/detail with unassigned/disabled states,
authoritative server counts and explicit device relationships. Departments →
Employee → optional device assignment must work without enrolling a device first.
Apply R1 scope checks as part of this work.

### R4 — P0: Windows enrollment and service cannot be signed off

Source-derived integration gaps:

- Console default state uses `%ProgramData%/LingaaSys360/Agent`
  (`agent/config.py:16`), while service configuration uses its `state/` child
  (`agent/windows/service.py:26`, `agent/paths.py`).
- DPAPI calls use flags 0 in the enrolling user's context
  (`agent/credentials.py:60`). MSI requests LocalService, while Python
  `InstallService` does not explicitly choose the same account. An administrator's
  enrollment and a different service identity have no verified decryption handoff.
- MSI `ServiceInstall` starts the executable with no command, while
  `agent/__main__.py` requires a subcommand. No frozen-executable SCM dispatcher
  entry point is wired into that startup path.
- State/log directory declarations do not demonstrate enforced Windows ACLs.
  `ensure_windows_state_layout` only creates directories.
- `wait_or_stop` sleeps rather than waiting interruptibly; service stop can be
  delayed by the heartbeat/backoff interval (`agent/service_runtime.py:48`).
- The service loads state once; an initially unenrolled runtime does not reload
  a later enrollment automatically.

These are source findings, not observed Windows runtime outcomes. Resolve them
as one lifecycle design with a consistent state directory, service identity,
credential ownership and SCM-compatible executable. Do not change DPAPI to
machine-wide scope without restrictive ACLs and an explicit threat review.
Execute the real Windows checklist before accepting an installer.

### R5 — P0: agent enrollment redemption has no concurrency guard

`domains/devices/service.py:38` reads an enrollment, checks consumption, creates a
device, then updates the enrollment. It has neither `FOR UPDATE` nor conditional
single-use update. Two transactions with different device UIDs can pass the same
initial unused check. Existing MFA locking does not protect this separate flow.

Use a locked enrollment row or atomic conditional consumption, recheck expiry
after acquiring the lock, and commit device creation/consumption together. Handle
lost responses and retry/re-enrollment safely without duplicating identities.
Require real PostgreSQL two-connection tests; SQLite success is insufficient.
No concurrent attack or primary test was performed in this review.

### R6 — P1: login abuse controls are process-local

`auth/router.py:47,146` uses an in-memory dictionary keyed by IP and username.
Limits reset on restart, differ across workers, and unique keys can accumulate.
Protect authentication/enrollment endpoints with shared bounded rate limits,
account-aware controls, trusted proxy handling and operational alerting. Verify
that recovery remains possible and that attacker traffic cannot indefinitely
lock legitimate accounts out.

### R7 — P1: read endpoints perform configuration mutations

`admin/router.py:89,193` creates/resets default role permissions during role reads
and commits them. `settings/router.py:43,66` creates/commits organization settings
during a public GET. Device-list GET refreshes and commits statuses
(`devices/router.py:210`). These are not all safe read-only inspection endpoints.
Move provisioning/permission seeding to an explicit controlled step, preserve
customizations, audit security mutations and derive/update heartbeat status through
a defined process. Authentication activity timestamps are a separate intentional
session write and must be documented as such.

### R8 — P1: agent transport and credential lifecycle need further hardening

Parsed base URL validation is fixed. `agent/transport.py:69` still uses the default
urllib redirect behavior; no explicit same-origin/HTTPS redirect policy is present.
Require rejection of cross-origin or downgrade redirects before sending credentials,
bounded response sizes, safe malformed-response handling, rotating/revocable device
credentials and server-confirmed decommissioning. Test through a local synthetic
transport; never use real credentials as probes.

### R9 — P1: assignment updates overwrite history

`devices/service.py:227` mutates an active assignment's employee and department
instead of closing it and appending a new relationship. Assigning another device
to an existing employee can also change that employee's department while older
device assignments retain their prior department. Define one authoritative
department relationship and immutable assignment history, with transactions and
scope checks for transfers. Test multiple devices, movement and historical access.

### R10 — P1: readiness and production deployment are incomplete

`domains/health.py:7` always returns OK and does not test database readiness.
`app/main.py:19` configures CORS but is not a production ingress/security setup.
The frontend defaults to a loopback API (`lib/api/client.ts:265`); shipping that
build would target each browser user's computer. The development launcher uses
Uvicorn reload and Vite and must not be the production service.

Provide separate liveness/readiness, a deployment artifact with explicit API origin
or same-origin reverse proxy, HTTPS, trusted-host/proxy rules, deliberate CSP and
response headers, request/connection limits, supervised services, bounded DB pools,
logging redaction, metrics and alerts. Verify these in disposable staging. No
infrastructure configuration was contacted or changed here.
Complete initial administrator provisioning before public exposure: the current
bootstrap endpoint is unauthenticated while the user table is empty. A production
installation needs an operator-controlled bootstrap gate and tests for first-run
ownership; the existing-account closed state alone does not protect a fresh install.

### R11 — P1: Windows distribution and CI evidence are incomplete

`apps/agent/scripts/build_windows.ps1` creates an EXE/checksum manifest, not a
verified signed MSI release. Its fresh build environment installs agent extras
but agent/backend integration tests import API dependencies. Native command
failures need explicit fail-fast checks. The executable specification's package
entry point also needs validation in the built artifact, not merely source tests.

The Jenkinsfile has frontend/backend checks and test-release transfer stages;
this is not a validated production promotion/health/rollback process. No Windows
build, signing, hardware-backed credential handling, upgrade rollback or full
browser suite is demonstrated by it. Existing release code includes untracked MFA
files; review and preserve a reproducible source revision before building releases.
No Jenkins execution, SSH connection or commit/push was performed.

### R12 — P1: production recovery and secret operations need operational gates

The prior local custom-format backup was restored successfully. That validates a
local snapshot, not ongoing disaster recovery. Define backup frequency, protected
off-machine storage, WAL/PITR if required, retention, restore ownership, encryption
key recovery, rotation and measured recovery objectives. Exercise the deployment
artifact and matching secrets against a disposable restored database. Preserve
mandatory MFA through recovery. Prior local backup evidence must not be treated as
authorization to migrate or restore the primary database.
Production startup should reject missing or weak encryption configuration.
`app/core/security.py` accepts non-Fernet strings by hashing them into a key;
that fallback does not add entropy to a weak secret. Preserve compatibility for
existing encrypted data through a reviewed key migration rather than silently
replacing the configured key.

### R13 — P2: incomplete UI state, accessibility and scaling contracts

- Preserve the current teal branding; repair behavior before redesigning the shell.
- Show unavailable/not configured/collecting/stale/error separately. “No alerts”
  or “No screenshots” should not imply active collection when no pipeline exists.
- Department/device/employee mutations need consistent save-pending protection,
  field errors, retry and conflict handling. Several forms remain clickable during
  requests. Server constraints and transactions must still enforce correctness.
- Employees/device caches are snapshots without automatic cross-screen refresh;
  use authoritative lists and explicit invalidation after mutations.
- Desktop screens rendered cleanly in this review. On mobile, device tables put
  long internal UUIDs before useful hostname/status/actions and require substantial
  sideways scrolling. Use a compact row/card treatment with human-facing identity.
- Tabs can scroll on mobile, but need discoverable overflow and keyboard behavior.
  Audit focus restoration/trapping, error association, keyboard-only use, 200%
  zoom, dark mode and screen-reader output before claiming accessibility compliance.
- Primary lists load whole collections; add server pagination, indexes and explicit
  capacity/load targets. Dashboard freshness must be computed consistently from
  heartbeat age rather than depending on a visit to the devices endpoint.
- Password-manager support, deliberate reauthentication on refresh and clear
  session-expiry feedback need browser acceptance tests. Tokens correctly remain
  in memory; do not move them into persistent storage just to hide reload behavior.
- Documentation is inconsistent: older readiness checklists cite the initial
  migration/test totals, and the agent README first denies then describes service
  scaffolding. Publish one versioned capability matrix tied to actual tests.
- Audit update schemas for explicit null handling. For example, nullable fields
  in `UserUpdate` can reach `.strip()`, role iteration or non-null database columns
  in `admin/router.py:327`; field-path-safe 422 responses should replace unexpected
  500s. Include omitted-versus-null cases in the API contract suite.

## Release implementation sequence and acceptance gates

| Order | Deliverable                                                  | Required acceptance evidence                                                                                                                                                                             |
| ----- | ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1     | Department/object scope and role governance                  | Additive migration reviewed; scope assignments explicit; every list/detail/search/count/history/export negative test passes for zero/one/multiple departments; root recovery preserved                   |
| 2     | Independent employee lifecycle and transactional assignments | Department → employee without device → assign → move → unassign → archived history works in real browser; unassigned employees remain visible to authorized users                                        |
| 3     | Windows service and agent identity foundation                | Same state/credential context for console/service; correct SCM entry point; install, first enrollment, heartbeat, network loss, stop/start, reboot, upgrade and uninstall pass on approved Windows VMs   |
| 4     | Secure enrollment and ingestion                              | PostgreSQL concurrency/replay tests; credential revocation/rotation; bounded offline queue; idempotent batches; validation redaction; TLS/redirect/size/rate-limit tests                                 |
| 5     | Monitoring vertical slices                                   | Each approved signal travels real test endpoint → ingestion → storage → scoped API → UI with freshness/error states; live sessions expire and are audited; retention actually deletes eligible test data |
| 6     | Complete UI acceptance                                       | Real browser roles, keyboard, responsive/dark mode, slow/offline/API failure, validation, double-submit and empty/populated states; approved desktop/mobile screenshots                                  |
| 7     | Reproducible release and staging                             | Pinned/hash-verified dependency resolution, current vulnerability scan, signed artifacts, staged migration/recovery rehearsal, supervised HTTPS deployment and monitored load test                       |
| 8     | Production go/no-go                                          | All P0 and required P1 closed; operational owner, rollback/recovery, staged rollout and support procedures accepted; explicit deployment authorization                                                   |

Do not build the monitoring pipeline around globally visible records and add
department isolation afterward. Implement scope first so ingestion, history and
UI queries share a consistent security model.

## End-to-end release test matrix

| Area             | Minimum scenarios before sign-off                                                                                                                                                            |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Authentication   | Optional MFA, mandatory enrollment, password change → enrollment, recovery-code login, expiry/replay, admin reset preserving policy, lockout/recovery, session generation invalidation       |
| Authorization    | Root/admin/manager/auditor; unknown IDs; forged department IDs; zero/multiple assignments; search/count/export/history leaks; cross-department device transfer                               |
| Organization     | Department create/edit/disable/in-use delete; employee create without device/edit/archive; duplicate IDs; stale forms and concurrent edits                                                   |
| Agent            | Fresh install, correct ACLs/DPAPI, enrollment single use, lost-response recovery, heartbeat, reconnect, revocation, reboot, service stop latency, signed upgrade/rollback, uninstall cleanup |
| Collection       | Approved active/idle/app/domain signals; timestamps/timezone; locked/logged-out/multiple Windows sessions; bounded offline buffering; duplicate/out-of-order batches; resource overhead      |
| Screenshots/live | Explicit policy, authorized access, short-lived viewer grants, stream termination/expiry, audit, sensitive-data boundary, retention, reconnect and bandwidth limits                          |
| UI               | Login/MFA → department → employee → device → monitoring → report; loading/error/empty/populated states; fresh load/deep link/back/refresh; keyboard, mobile, dark theme                      |
| Operations       | DB outage readiness failure, worker failure, cert/key rotation, load/backpressure, disk pressure, alert delivery, restore from protected backup, rollback with preserved MFA policy          |

A minimum of approved Windows test machines and disposable staging infrastructure
is still needed. Platform versions, endpoint count, event volume, recovery targets,
hosting/domain/TLS, collection policy and retention periods are release-design
inputs, not values this audit can safely invent. Single-organization operation is
assumed for planning; a multi-tenant SaaS release needs a separate tenant isolation
design and tests in addition to department scope.

## Files changed in this review

- `apps/web/src/main.tsx`: eager shared action styling.
- `apps/web/src/App.tsx`: safe employee/tab route decoding.
- `apps/web/src/lib/routes.ts`: new pure route helper.
- `apps/web/tests/routes.test.mjs`: malformed/valid route regression tests.
- `apps/agent/src/lingaasys_agent/config.py`: parsed server URL validation.
- `apps/agent/src/lingaasys_agent/transport.py`: enforce validation at transport creation.
- `apps/agent/tests/test_server_url_security.py`: 17 network-free security cases.
- `apps/api/pyproject.toml`: correct the HTTPX dev dependency declaration.
- `package.json`: include UI regression tests in the check command.
- `docs/production-readiness-review.md`: findings, evidence, fixes and release gates.

Ignored local test harness/results/screenshots were also created. Production
deployment, primary migrations, Windows installation, live collection and the
remaining security/product work were not performed by this review.
