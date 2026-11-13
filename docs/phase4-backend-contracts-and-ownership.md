# Phase 4 proposal and Codex/KiloCode handoff

Prepared October 16, 2026. The proposal below is historical. Phase 4B backend-only
implementation was subsequently approved and verified; see [results](ui-phase4b-results.md)
and [canonical 4B.1 handoff](contracts/phase4/README.md). Live migration/activation
and agent operations remain separate approvals. Ownership boundaries below remain in force.

Current status: Phase 4C frontend delivery and Phase 4D isolated full-stack review
are complete. See [Phase 4D evidence](ui-phase4d-results.md) and the
[frontend follow-up handoff](phase4d-kilocode-handoff.md). The original proposal and
earlier stop boundaries below remain historical; live activation and agent operations
are still unapproved. Codex did not edit frontend files during Phase 4D.

**Original planning boundary:**
No application code, live records, credentials, settings, session-cap activation,
agent startup, installation or deployment is authorized by this document.
The Phase 3 counts (440 backend / 99 frontend / 40 PostgreSQL) are historical
validation evidence, not a new test run in this planning task.

Sources reviewed: `ui-completion-checklist.md`, `ui-implementation-roadmap.md`,
`ui-phase3-results.md`, `windows-local-e2e-and-agent-production-gaps.md`,
`monitoring-boundary.md`, `employee-activity-contract.md`, actual routers,
SQLAlchemy models, agent lifecycle code and existing tests. The older gaps report
predates Phase 3: its absolute-session proposal is now implemented but live-disabled.
The older activity document also predates current department assignments; those
exist now, but historical telemetry scope remains incomplete.

## Strict ownership

| Owner                             | Exclusive write ownership after approval                                                                                                                                                                       | Boundary                                                                                                                                                                                                                                   |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Codex                             | `apps/api/**`, including `app/models/entities.py`, `app/core/**`, routers, Pydantic contracts, `migrations/**`, `tests/**`, `tests_postgres/**`, `tests_windows_postgres/**`, Python dependencies              | Backend authorization, PostgreSQL, privacy/security, migrations, API and persistence tests. Migration implementation is separate from applying it to the live database.                                                                    |
| Codex                             | `apps/agent/**`, `scripts/*.py`, `scripts/*.ps1`, `scripts/tests/**`                                                                                                                                           | Agent architecture/protocol and integration harnesses. Agent code, runtime tests, service operations and deployment each stay within the separately approved slice. No agent execution now.                                                |
| Codex                             | This plan; `docs/contracts/phase4/**` (proposed); existing completion checklist, roadmap and backend/security/agent documentation                                                                              | Canonical API contract, OpenAPI snapshots, synthetic examples, acceptance criteria and phase status. No false operational completion claims.                                                                                               |
| KiloCode                          | `apps/web/**`, including `src/lib/api/client.ts`, TypeScript DTOs, `src/App.tsx`, navigation, components, shared styles and `tests/*.mjs`; web dependency changes in root `package.json` / `package-lock.json` | Frontend implementation only after the corresponding contract is accepted. Preserve branding/navigation and current login/MFA/password UI. Reuse the existing authenticated API client; no frontend security exceptions or hardcoded data. |
| KiloCode                          | `docs/frontend/phase4-ui-results.md` (proposed)                                                                                                                                                                | UI evidence, accessibility/responsive checks and frontend handoff notes.                                                                                                                                                                   |
| Frozen unless assigned explicitly | Other root configuration, CI/workflow files, deployment files, and any path not allocated above                                                                                                                | No concurrent/shared-file edits. Assign one owner in writing before a necessary change.                                                                                                                                                    |

Both assistants may read the other owner's files. Codex does not edit React or
the TypeScript client; KiloCode does not edit backend, SQL/migrations, security,
agent or Codex integration harnesses. Neither overwrites existing dirty changes.
Before each slice, record the current dirty paths and the exact approved write
set; uncommitted work is not permission to clean, revert or reformat it.

Handoff sequence: Codex publishes request/response/error schemas, permission
matrix, synthetic fixtures and passing API/SQL evidence. KiloCode accepts that
version, implements only its frontend paths and returns UI evidence. Codex runs
cross-module integration checks. Contract changes return to Codex first; do not
work around API gaps in the browser. No external message was sent to KiloCode;
this document is the reviewable handoff packet.

## Shared proposed contracts and safeguards

All paths below are relative to `/api/v1`. Except the explicitly identified
existing endpoints, these are **proposals, not callable APIs**.

- Add `GET /monitoring/capabilities` for authorized employee/device context.
  Report each module's `read_status`, `collection_status`, `data_status`,
  `retention_status`, supported actions and a safe reason code. Keep API readiness,
  stored-data presence and collector availability separate. Unsupported collection
  remains `not_implemented`; a fixture row never makes a collector operational.
  Proposed enums: `read_status=available|not_implemented|disabled`,
  `collection_status=not_implemented|disabled|available|degraded`,
  `data_status=none|available|partial`, and
  `retention_status=not_enforced|enforced|degraded`. Capability state must be
  server-verified; an online heartbeat alone cannot set collection to available.
- New list responses use `{data:{items,total,page,page_size,as_of,time_zone,
collection_status,data_status,applied_range}}`. Default `page=1`,
  `page_size=20`, maximum 100; `q` maximum 120; stable timestamp/UUID ordering.
  Dates use inclusive UTC `date_from` / `date_to`, echoed in `applied_range`.
  Propose seven UTC days by default, maximum 31 days for raw-event queries and
  366 for daily aggregates. Validate/echo sort and module-specific filters.
  Attendance additionally needs the approved organization's IANA work-date zone.
  IDs are UUID strings, instants ISO 8601 UTC strings, work dates `YYYY-MM-DD`,
  durations nonnegative integer seconds and percentages nullable numbers in
  `[0,100]`. Nullable unknown metrics stay null. KiloCode consumes these DTOs
  through the existing API client, not an independent token/session implementation.
- Preserve existing activity envelope compatibility. Avoid silently changing
  `/monitoring/usage` from `records` to `items`: add `/monitoring/usage/directory`
  and repair/document the compatibility endpoint separately.
- Existing error envelope remains `{error:{code,message,...}}`; no raw SQL,
  credentials, private object keys or arbitrary agent payloads. Use 401 for no valid
  session, 403 for denied operation, 404 for inaccessible objects, 409 for conflicts,
  422 for validation and 429 for limits. Unsupported read capabilities are explicit
  empty/unavailable responses; unsupported mutations fail closed with 409
  `capability_unavailable`, never a success acknowledgment.
- Enforce module permissions and explicit department assignments on the server
  before filtering, counting or exporting. Employee-profile routes retain
  `employees:view` plus the module permission. Embedded identity/detail fields
  must respect their own permissions; a context selector is not authorization.
  Empty scope denies workforce data. Legacy rows without trustworthy event-time
  scope remain root-only or quarantined, never attributed from today's assignment.
- Preserve MFA, idle timeout, CSRF, session revocation, rate limits and hashing.
  Require fresh MFA for sensitive capture/stream authorization, deletion, export
  of sensitive content and privacy/classification configuration changes. Ordinary
  reads remain within the existing authenticated session. Stopping a live session
  must remain possible without a new MFA challenge. The absolute cap stays off live.
- Reuse audited, scoped CSV safeguards from Phase 3: explicit export permission,
  formula neutralization, bounded exports and accurate empty headers. Add new
  export permissions only through an approved catalog/grant rollout, never GET
  initialization or automatic changes to real user roles.

Shared persistence work: trustworthy event-time `employee_id`, `department_id`,
`assignment_id` where applicable, aware UTC occurrence/start/end times, server
receipt time, source, protocol version and `(device_id,event_id)` uniqueness.
Resolve identity against assignment history at occurrence time. Late, duplicated,
overlapping, unassigned and ambiguous multi-session observations need explicit
deduplication/quarantine rules. Never rewrite history when assignments change.
Review the existing device-deletion cascade on `UsageObservation` before exposing
retained telemetry; history-preserving deletion must not silently destroy it.

Future ingestion proposal: bounded device-authenticated `POST /agent/events`, with
reviewed per-module event schemas, collection authorization and rate limits.
Existing enrollment/heartbeat credentials authorize only the supported protocol;
they do not imply permission for new monitoring. Test ingestion with isolated
fixtures first and keep new live collection disabled. Do not add telemetry to the
heartbeat response or start collectors implicitly.

Privacy/retention design must precede live collection. Current `PrivacyUpdate`
stores flags and a candidate 90-day retention value; it does not enforce retention.
Require approved per-module durations, bounded retention jobs, deletion retries,
media/metadata consistency and audit evidence before marking enforcement enabled.
Propose a shorter screenshot cap, such as seven days, for explicit review; do not
activate it. Attendance retention needs a separately agreed business policy.
Live View has no recording by default. Audit access/export/configuration/deletion
using IDs, scope, actor and reason, not content, URLs, serials, passwords or tokens.
No keystrokes, page bodies, messages, credentials, webcam/microphone or covert capture.

## Module contracts

### 1. Attendance — implementable with an approved non-agent source

Existing: `AttendanceRecord` in `app/models/entities.py` stores employee, work date,
clock-in/out and status, unique per employee/date. There is **no attendance API**.
Existing permission keys: `attendance:view`, `attendance:edit`, `attendance:export`.

Propose `GET /attendance/records`, `POST /attendance/records`,
`PATCH /attendance/records/{id}` and `GET /attendance/export`. Fields: `id`,
employee/event-time department, `work_date`, `time_zone`, nullable aware clock
times, approved status, `source`, `revision`, correction reason and update time.
Filters: employee, department, status, source and dates. Mutations require edit
permission, scope, reason and an expected revision; conflicts return 409.
Create body: `{employee_id,work_date,time_zone,clock_in_at,clock_out_at,status,
correction_reason}`; source/department/actor are server-derived. Edit body:
`{expected_revision,clock_in_at,clock_out_at,status,correction_reason}`. The
accepted status enum and timezone/work-date rules are a contract approval gate,
not frontend-invented labels.

Recommend manually entered, authorized records/corrections as the first source,
subject to approval. Add provenance, event-time scope, timezone and append-only
correction history; retain the original record identity. Define overnight shifts
and the existing one-record-per-work-date limitation before enabling writes.
No hard-delete workflow, automatic absence calculation or self-clock-in without
an approved user-to-employee mapping. Device uptime/heartbeat is not attendance.

Accept: date/time/DST and overnight validation, duplicate/conflict rejection,
scoped list/export, audited corrections, concurrency and independent PostgreSQL
commit/reload. Automatic attendance remains blocked on an approved source and rules.

### 2. Activity — read/persistence foundation now; collection blocked

Existing: `GET /monitoring/employees/{employee_id}/activity?date=YYYY-MM-DD`
requires `employees:view` + `activity:view`, returns UTC-day fields and empty
intervals with `collection_status=not_implemented`. `ActivityEvent` stores device,
optional observed session, occurrence/state/duration; it lacks employee/department
scope, idempotency and explicit interval bounds. Tests: `test_employee_activity_contract.py`.

Add scoped `GET /monitoring/activity` and a persisted projection for the existing
day endpoint. Retain interval fields `id,state,started_at,ended_at,detail` and states
`ACTIVE,IDLE,BREAK,OFFLINE,UNKNOWN`; paginate global rows, bound daily responses
explicitly and never truncate silently. Extend persistence additively with the
shared identity/provenance fields and validated intervals, rather than guessing
old event semantics. New collector/session events remain a separate milestone.

Agent dependencies: visible authorized session observation, lock/unlock and
active/idle events, explicit break source, offline buffering/replay. Session 0
service heartbeat cannot observe interactive activity by itself.
Accept: overlap/gap handling, UTC day clipping, late/duplicate events and assignment
transfers without leaks or double counting. Unknown gaps stay UNKNOWN; boot/login
time is not active work and idle is not inferred break. Use `activity:export` for
bounded audited exports; apply approved raw-event retention.

### 3. Applications & URLs — persisted reads now; collectors blocked

Existing: `/monitoring/usage` reads up to 100 scoped `UsageObservation` rows but
returns `records:[]` and a capped count. Models: `ApplicationUsage`, `DomainUsage`,
`ApplicationIdentity` (including executable name), `DomainIdentity` and
`UsageObservation`. No ingestion/read-directory contract or identity-management API.

Propose `GET /monitoring/usage/directory?kind=application|domain`,
`GET /monitoring/usage/summary` and `GET /monitoring/usage/export`.
Rows: stable ID, event-time identity/scope, canonical application/executable/publisher
or normalized domain, interval/duration, category and recorded classification,
rule source/version. Filters include identity/category/classification and common
scope/date/search parameters. Require `apps_urls:view` / `apps_urls:export`.

Use `UsageObservation` as the canonical source after validating its semantics;
do not merge legacy application/domain tables into totals without an explicit
normalization/deduplication plan. Add idempotency/receipt/assignment provenance,
duration constraints and query indexes. Historical null-scope rows remain protected.
Agent dependency: authorized foreground-application events; domain observations
need a separately approved browser/source design, not encrypted-traffic interception.
Normalize domains only; no full paths/query strings, titles or page content.
Accept: actual filtered totals, multi-page reads, normalization, safe CSV, scoped
history and non-overlapping duration accounting. Zero rows means no observations,
not proof of zero application use.

### 4. Productivity analytics — aggregation now; operational metrics blocked

Existing `/productivity/categories`, `/rules`, `/rules/{category_id}` (PUT/DELETE)
and `/resolve/{category_id}` persist `ProductivityCategory` / `ProductivityRule`.
Resolution is department override, organization default, neutral. Categories/rules/
resolve GET paths currently call `ensure_categories`, which writes and commits.
There is no observed analytics endpoint. Tests include `test_operations.py` and
`test_department_scope.py`.

First make catalog/rule reads non-mutating; any catalog initialization needs an
explicit reviewed migration/operator action, never a UI read. Add paginated rule
reads and `GET /productivity/analytics` over validated `UsageObservation` only.
Fields: group/date, productive/neutral/unproductive observed seconds, unclassified
seconds, coverage/overlap warnings, denominator, nullable percentages and
classification basis/version. Group by day, employee, department or application.
Require `productivity:view`, scoped history and fresh MFA for configuration under
`productivity:configure`; preserve organization-write root protection.

Preserve recorded classification snapshots; distinguish any current-rule preview
from recorded history. No automatic historical reclassification. Deduplicate
overlapping intervals/multiple devices; no observations or reliable denominator
means unavailable percentages, not fictional zero/100% scores or a person ranking.
Agent dependency: real, attributed usage and sufficient coverage. Accept exact
fixture aggregates, rule precedence, overlap limits, null/empty handling, scoping
and audit integrity. Retain no longer than approved source observations.

### 5. USB Events — scoped/root-only reads now; collection blocked

Existing `UsbEvent` stores device/session, occurrence/type and optional vendor,
name, serial and drive letter. No API. Product policy and
`test_super_admin_only_surfaces.py` require actual root flag via `require_super_admin`;
ordinary roles carrying `usb_events:*` are still denied.

Propose `GET /monitoring/usb-events` and `/export`, with date/device/type/search
filters, paging and event-time identity. Preserve root-only enforcement at every
API; export also uses the existing export permission/fresh MFA. Add provenance,
scope/idempotency and normalized event types before ingestion. Mask serials by
default; do not collect USB file names or file contents. Audit sensitive access
without raw identifiers and apply approved raw-event retention.
Agent dependency: authorized attach/detach observation, not device blocking.
Accept root-vs-role boundary tests, event normalization, duplicates, masked exports,
history preservation and PostgreSQL reloads.

### 6. Screenshots — storage/security foundation now; capture blocked

Existing `ScreenshotMetadata`: device/session, capture time, private object key,
SHA-256 and content type. No read/upload/content/delete pipeline or retention worker.
Propose `GET /monitoring/screenshots`, `GET /monitoring/screenshots/{id}/content`
(`variant=thumbnail|original`) and `DELETE /monitoring/screenshots/{id}`.
List fields: ID, event-time identity/scope, capture time, dimensions, byte size,
expiry and availability/deletion status; **never return object storage keys**.
Serve authorized media through an authenticated, non-cacheable proxy; no public
bucket, credential in URL, or permanent public download link.

Require `screenshots:view`, scope and audited content access; delete uses
`screenshots:delete` + fresh MFA, tombstone and retried object/metadata cleanup.
Add private storage abstraction, size/type/hash/dimension checks, event-time scope,
consent/policy version and retention lifecycle. Decode only allowed raster formats.
Test storage using disposable fixture objects, not real desktop captures.
Agent dependency: separately authorized visible per-user capture helper; no Session
0, secure-desktop or hidden capture. No collection until notice/consent, access and
deletion are verified. Accept cross-scope media denial, expired/deleted media
inaccessibility, malformed uploads, orphan cleanup/retry and redacted audits.

### 7. Live View — control-contract design now; streaming blocked

No stream/signaling/session API or model exists. Current UI is unavailable context
only; `devices:view` lets a user reach that information screen, not start a stream.
Propose `POST /live-view/sessions`, `GET /live-view/sessions/{id}`,
`DELETE /live-view/sessions/{id}`, then a separately reviewed authenticated
signaling transport. Fields: session/device/requester IDs, state, consent status,
start/expiry/end times and safe end reason. No media/tokens in logs or browser
persistent storage. Add session + consent/audit persistence, active-viewer/resource
limits, short hard expiry and termination on logout/revocation/disconnect.
Create body: `{device_id,purpose}`; server supplies requester, scope, expiry and
consent challenge. Proposed states:
`pending_consent|connecting|active|denied|ended|expired|failed`. Requesters cannot
set state/consent directly; repeat creation uses an idempotency key. DELETE is
idempotent and does not erase the audit/session record.

Recommend root + fresh MFA + device authorization + visible endpoint consent for
initial creation; ordinary `devices:view` alone must never authorize media. Dedicated
delegated permissions would require another approved policy/grant rollout. Consent
withdrawal/stop must always work; no recording by default. TLS, authenticated
signaling, protected relay credentials and reconnect authorization precede rollout.
Agent dependency: explicit interactive-session helper and reviewed streaming stack;
heartbeat presence is insufficient. Accept fixture state-machine, expiry, replay,
parallel-viewer limits, revocation/stop and consent-denial tests before any real
stream. Actual quality/latency and visible notification require an approved Windows
VM test; this module stays Blocked by Agent.

## Execution order and acceptance gates

1. **Contract/security foundation:** accept the module DTOs, capability semantics,
   source/identity rules and ownership. Codex supplies additive migration designs,
   typed schemas, permission matrix and isolated examples. Resolve attendance
   source/timezone/correction rules and retention policy before their write slice.
2. **Non-agent administration and useful reads:** remove productivity GET writes;
   Attendance manual workflow after source approval; Activity/usage/USB scoped
   read directories; trustworthy empty states. Codex verifies each contract, then
   KiloCode implements its corresponding page. No need to wait for collectors.
3. **Analytics and exports:** usage aggregates and productivity over fixtures/real
   authorized persisted observations; maintain recorded classification and coverage.
4. **Sensitive media foundation:** private screenshot storage/access/deletion tests,
   then Live View control-plane design. KiloCode can implement unavailable/consent/
   session states against fixtures; no fake gallery or pretend stream.
5. **Separate operational approval:** restore the existing local servers/retained
   foreground agent if authorized; later approve collector implementation and clean
   Windows VM service/capture/stream tests. Installation/deployment is a distinct gate.

For every approved slice: backend auth/permission/scope tests (root, scoped manager,
empty-scope, read-only, custom roles), SQL constraints/concurrency/idempotency/time
boundaries, explicit legacy handling, redaction, audit and bounded-query tests.
Use disposable PostgreSQL schema/cluster or the existing verified connection-private
TEMP-table harness; migration upgrade/downgrade tests need a separate disposable
schema/cluster and must not touch live public tables. No live seeding or migrations.

Codex owns isolated Chrome API interception and cross-module regression checks;
KiloCode owns UI unit tests and TypeScript/lint/build/accessibility evidence.
Verify single-submit requests, persistence across app recreation, filters/page
totals, 390/1024/1366 widths, keyboard access and unavailable-vs-empty states.
Readiness requires both backend evidence and frontend evidence. Fixture success
does not change the status of a collector, retention worker or stream to operational.

## Read-only Windows agent diagnosis

Observed October 16, 2026 at approximately **01:56 PDT**:

- PostgreSQL service running; exact local DB `lingaasys360`, dedicated role
  `lingaasys360_app`, read-only transaction and revision `9a4e2c7d1b60` verified.
  Absolute-session opt-in is **false**.
- Zero matching agent processes, installed `LingaaSys360Agent` services,
  LingaaSys scheduled tasks or startup entries. No matching Application error
  events were found in the queried three-day / latest-1,000-error window.
- One registered device; retained credential hash exists. Latest of 2,601 stored
  heartbeat receipts: **2026-10-16 08:09:00.532486 UTC / 01:09:00 PDT**, about
  47 minutes before the check. Server interval is 60s, online threshold 300s.
  No authenticated heartbeat was sent during diagnostics.
  Device enrollment status is `unassigned`, with a retained credential hash;
  unassigned is not evidence of a rejected or missing enrollment. Heartbeat age
  puts connectivity in derived Offline state without any status-row update.
- `.local-recovery/agent/state.json` exists, matches the registered device and
  points to the expected loopback API. Its DPAPI blob exists; it was **not read or
  decrypted**, so credential validity was not tested. Documented AgentLab and
  default service-state locations have no enrollment state/blob. Do not re-enroll
  or launch with the wrong default state directory.
- Allowlisted lab log messages show a historical runtime start, accepted heartbeat
  and clean stop on October 14, not the cause of the October 16 exit. Default
  service logs are absent. Raw log messages and credential files were not exposed.
- FastAPI `127.0.0.1:8000` and Vite `127.0.0.1:5173` currently refuse connections;
  only the PostgreSQL port is listening among the three checked ports.
  No server or agent was started to change this observation.
- All seven telemetry/attendance tables examined have zero rows: attendance,
  activity, application usage, domain usage, normalized usage, screenshots and USB.

Immediate explanation: **there is no running heartbeat sender and the local API
is unavailable**. Foreground execution has no automatic startup supervisor by
design; the app launcher starts FastAPI/Vite, not the agent. Terminal/tool-session
termination is consistent with this state, but the exact original stop/exit cause
is unproven without retained console/process-exit evidence. No evidence from these
checks establishes password/MFA failure, credential revocation, DPAPI failure or
an agent crash. No persistence or credential repair is justified automatically.

After separate authorization, the smallest diagnostic next step is to resume the
existing local app launcher and existing enrolled foreground agent with its retained
state directory, then observe a fresh accepted heartbeat and unchanged identity.
Do not install a service, enroll again, rotate credentials or change live security
settings as a substitute. **Wait for approval before implementation or startup.**
