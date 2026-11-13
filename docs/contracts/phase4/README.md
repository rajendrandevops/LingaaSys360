# Phase 4B API handoff to KiloCode

Phase 4F administration report exports are documented separately in
[the Reports contract](../reports.md). They do not enable monitoring collection
or change the Phase 4B contracts below.

Contract version **4B.1**, October 16, 2026. Backend foundation implemented;
frontend implementation and Windows Agent work are not part of this delivery.
Machine-readable requests, responses, parameters and errors:
[openapi.json](openapi.json). Source:
`apps/api/app/domains/monitoring/{foundation_schemas,foundation,foundation_router,models}.py`.

**Live deployment is not activated.** New tables require migration
`4b7e91a0c2d3` after separate approval. The actual Windows database stays at
`9a4e2c7d1b60`; both monitoring flags remain false. Test examples and stored test
observations belong only to isolated databases. They are never seeded live.

## Authentication, authorization and read auditing

Use the existing authenticated API client and HttpOnly session cookies. Preserve
its CSRF `Origin` / `X-LingaaSys-Request: browser` behavior on mutations. The
existing bearer flow remains supported. Never implement a second login/token store.

Data GETs require a short-lived, **session-bound** read authorization:

1. `POST /api/v1/monitoring/access-grants` with
   `{module,action,object_id:null,reason}`. Modules: `attendance`, `activity`,
   `usage`, `productivity`, `usb`, `screenshots`; actions: `read`, `export`, `content`.
2. Response `AccessRead`: `{id,expires_at,module,action,object_id,notice}`.
   Send this ID in **`X-Monitoring-Access`** on the matching data GETs. The ID
   is not a bearer credential: authenticated user/session, permission, module,
   action, expiry and scope must all match. Keep it in memory.
3. `content` is only for one screenshot and requires its `object_id`. List/export
   grants cannot fetch image content. Cross-session reuse, expired grants and
   wrong-module/action/object use are denied.

Authorization creation is audited by POST. **GETs perform no INSERT/UPDATE/DELETE**,
including audit writes, category seeding, expiry transitions or session renewal.
Repeated GETs within the same grant do not each append another audit row. This
is an audited read authorization window, not per-download request logging.
Sensitive screenshot/USB access and all exports require fresh MFA and grants are
capped at the earlier of five minutes from issuance or five minutes from original
MFA login. Other reads preserve ordinary-account MFA policy and existing sessions.
On `fresh_mfa_required`, use the established sign-out/sign-in verification flow.

Server permissions and explicit department assignments are authoritative:

| Surface                                               | Permission / additional controls                                                                                  |
| ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Attendance read/history                               | `attendance:view` + matching read authorization                                                                   |
| Manual attendance create/correct                      | `attendance:view` + `attendance:edit`, recent account authentication; existing mandatory MFA remains enforced     |
| Activity                                              | `activity:view`; employee profile also needs `employees:view`                                                     |
| Application/domain records                            | `apps_urls:view`                                                                                                  |
| Analytics                                             | `productivity:view`; existing configuration remains under `productivity:configure` + fresh MFA                    |
| USB                                                   | Actual `is_super_admin` flag, irrespective of ordinary role keys                                                  |
| Screenshot metadata/content                           | `screenshots:view` + fresh MFA to obtain access authorization                                                     |
| Screenshot delete                                     | `screenshots:view` + `screenshots:delete` + fresh MFA                                                             |
| CSV                                                   | Module `view` **and** existing module `export` permission + fresh MFA; USB also root-only                         |
| Operator imports / retention run / Live View controls | Super Admin; fresh MFA for import, purge, creation and approval. Stop/withdrawal does not require a new challenge |

This is a **single-organization-per-database** architecture, not a new multi-tenant
system. Client-selected `tenant_id` / `organization_id` or their corresponding
headers are rejected on foundation routes. Unknown/foreign UUIDs cannot select
another database. Department filters intersect authorization; they never grant
access. Historical observations use immutable event-time assignment/department
IDs. Legacy telemetry with unreviewed provenance is not merged or relabeled.

## Routes

Paths below omit `/api/v1`. All new routes except capability discovery require
the enabled foundation and migrated schema. Writes below were tested only with
isolated fixtures, never real Windows accounts or records.

| Method / path                                                      | Request / response schema and behavior                                                                                                                                                                             |
| ------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| GET `/monitoring/capabilities`                                     | `Envelope[CapabilitiesRead]`; modules are filtered by permission. Separates read readiness, persisted-data presence and collection. No grant required for this metadata                                            |
| POST `/monitoring/access-grants`                                   | `AccessWrite` → 201 `Envelope[AccessRead]`; audited, purpose-specific authorization                                                                                                                                |
| GET `/attendance/records`                                          | `Envelope[Page[AttendanceRead]]`                                                                                                                                                                                   |
| POST `/attendance/records`                                         | `AttendanceWrite` → 201 `Envelope[AttendanceRead]`; authorized manual source only                                                                                                                                  |
| PATCH `/attendance/records/{identity}`                             | `AttendanceCorrection` → `Envelope[AttendanceRead]`; optimistic `expected_revision`, immutable employee/work date/timezone                                                                                         |
| GET `/attendance/records/{identity}/history`                       | `Envelope[Page[AttendanceRevisionRead]]`; immutable revisions, reason, snapshot and UTC creation time                                                                                                              |
| GET `/attendance/export`                                           | CSV using an `attendance/export` grant                                                                                                                                                                             |
| POST `/monitoring/observations`                                    | `ObservationBatch` → 201 `Envelope[ImportRead]`; explicit operator import flag + root/fresh MFA. No agent ingestion endpoint or collector                                                                          |
| GET `/monitoring/activity`                                         | `Envelope[Page[ObservationRead]]`; original validated activity intervals                                                                                                                                           |
| GET `/monitoring/activity/export`                                  | CSV with an `activity/export` grant                                                                                                                                                                                |
| GET `/monitoring/employees/{employee_id}/activity?date=YYYY-MM-DD` | Existing compatible `EmployeeActivityEnvelope`; activity read grant when enabled, current employee-profile scope plus event-time record scope; maximum 10,000 intervals/day or explicit 422                        |
| GET `/monitoring/usage/directory`                                  | `Envelope[Page[ObservationRead]]`; normalized application/domain records                                                                                                                                           |
| GET `/monitoring/usage`                                            | Compatibility response: same validated source, `records` instead of `items`, exact total/page. Disabled response has `records:[]`, `total:null`, `read_status:disabled`; do not display a fictional collected zero |
| GET `/monitoring/usage/summary`                                    | `Envelope[AnalyticsRead]` under `usage/read` authorization                                                                                                                                                         |
| GET `/monitoring/usage/export`                                     | CSV with a `usage/export` grant                                                                                                                                                                                    |
| GET `/productivity/analytics`                                      | `Envelope[AnalyticsRead]` under `productivity/read` authorization                                                                                                                                                  |
| GET `/monitoring/usb-events`                                       | `Envelope[Page[ObservationRead]]`; actual root only                                                                                                                                                                |
| GET `/monitoring/usb-events/export`                                | Root-only audited CSV; serial values remain redacted                                                                                                                                                               |
| POST `/monitoring/screenshots`                                     | `ScreenshotWrite` → 201 `Envelope[ScreenshotRead]`; explicit fixture/operator import only, not a capture command                                                                                                   |
| GET `/monitoring/screenshots`                                      | `Envelope[Page[ScreenshotRead]]`; no encrypted body or private storage key is returned                                                                                                                             |
| GET `/monitoring/screenshots/{identity}/content`                   | Authenticated `image/png`, non-cacheable; optional `variant=original` or `variant=thumbnail`; requires object-bound content authorization                                                                          |
| DELETE `/monitoring/screenshots/{identity}`                        | 204; atomically clears encrypted content and retains tombstone/audit history; idempotent                                                                                                                           |
| POST `/live-view/sessions`                                         | `LiveRequest` → 201 `Envelope[LiveRead]`; idempotent `request_id`, one effective pending request/device, five-minute hard expiry                                                                                   |
| GET `/live-view/sessions/{identity}`                               | `Envelope[LiveRead]`; effective state incorporates expiry, assignment change, requester session/policy/revocation without writes                                                                                   |
| POST `/live-view/sessions/{identity}/approval`                     | `Envelope[LiveRead]`; root/fresh-MFA operator approval **does not provide endpoint consent or start streaming**                                                                                                    |
| POST `/live-view/sessions/{identity}/consent`                      | `{consent:"deny"}` withdraws/denies request. `approve` explicitly returns 409 `capability_unavailable`; a viewer cannot claim endpoint consent                                                                     |
| DELETE `/live-view/sessions/{identity}`                            | 204; idempotent termination without fresh-MFA friction                                                                                                                                                             |
| POST `/live-view/sessions/{identity}/start`                        | Explicit 409 `capability_unavailable`; no media/signaling/remote-control endpoint exists                                                                                                                           |
| POST `/monitoring/retention/run?limit=100`                         | `Envelope[RetentionRead]`; bounded root/fresh-MFA operation, 1–1,000 records per category; no scheduler installed                                                                                                  |

Existing `/productivity/categories`, `/rules`, `/resolve/{category_id}` now perform
no initialization or writes on GET. Catalog initialization remains an explicit
operator/migration/fixture concern. Rule mutations retain authorization and now
require fresh MFA. `/monitoring/summary` preserves its existing shape and adds
`usage_source`; enabled monitoring counts validated observations, not legacy rows.

## Fields, validation and filters

IDs are UUID strings; timestamps are aware ISO 8601 UTC strings. `Page[T]` includes
`items,total,page,page_size,as_of,time_zone,collection_status,data_status,
applied_range,limitations`. Lists default to page 1 / 20, maximum 100. Empty
authorized lists return `items:[]`, `total:0`, `data_status:none`; no observations
is not proof of no work/application use. Collection remains `not_implemented`
even when operator-imported records exist.

- Attendance supports `date_from,date_to,employee_id,department_id,status,q,page,
page_size`. Dates are inclusive **local work dates** per record (IANA zone);
  maximum 366 dates. Search matches saved Employee ID. Other raw lists use
  inclusive UTC dates, seven dates by default, maximum 31. Analytics also uses a
  bounded 31-date window and at most 10,000 matched observations. Invalid ranges
  return 422; exports above 10,000 records fail explicitly, never truncate.
- Activity/usage/USB support `employee_id,device_id,department_id,q,state,
classification,page,page_size`; usage additionally uses `kind=all|application|domain`.
  `q` is bounded literal identity search, maximum 120 characters. Screenshot
  lists support date/employee/device/department/page filters. Stable row order
  is occurrence/capture/work date then UUID; attendance revisions use revision order.
- Attendance statuses: `present` (both ordered clock times), `incomplete` (clock-in
  only), `absent` / `leave` (no clock times). Local clock-in date must match work
  date; overnight shifts may cross midnight, maximum elapsed 36 hours. Corrections
  echo immutable identity/date/zone plus expected revision and reason; stale
  revisions/duplicates return 409. One record per employee/work date; split shifts
  are not implemented. Department is snapshotted at authorized manual entry and
  is never silently changed on transfer; it is not reconstructed historical HR
  membership. Legacy attendance conflicts require provenance review, not replacement.
- `ObservationWrite` permits only explicit fields, no arbitrary context payload.
  Types: activity (`ACTIVE,IDLE,BREAK,OFFLINE,UNKNOWN`), application, domain, USB
  (`attached,detached`). Interval events require ordered bounds, 1 second–24 hours.
  Domain is a normalized IDNA hostname, never a URL/path/query. Application identity
  is case-folded with whitespace collapsed and cannot contain a path/URL. USB
  serial input is write-only, never stored; response
  is `[redacted]` or null. No window titles, page bodies, credentials or file contents.
  Unknown fields, including forged employee/department/tenant/source, return 422.
- Event-time identity is resolved from one unambiguous device assignment covering
  the interval. Unassigned, ambiguous, future/expired and cross-assignment intervals
  are rejected. `(device_id,event_id)` deduplicates retries; conflicting replay
  returns 409. A batch is atomic. Source is `operator_import`, not verified agent
  telemetry. Recorded classifications persist despite later rule changes.
- Analytics deduplicates time per employee, counts conflicting overlap as neutral
  and reports coverage limitations. Per-identity totals can overlap and must not be
  summed into a work-time total. `coverage_percent` and `employee_productivity_score`
  are null: no measured work denominator or employee score is claimed.
- Images are bounded PNG/JPEG imports (2 MiB input/output, 4 megapixels and 4,096px
  per dimension), decoded and re-encoded as metadata-free RGB PNG. JSON body budgets
  apply even to streamed/chunked input. PostgreSQL stores only encrypted content,
  not public files. List/purge queries defer the encrypted body. Use an authenticated
  Blob request with the content header, create a temporary object URL and revoke it
  on logout, authorization expiry and component unmount;
  a plain `<img src>` cannot send the required custom header. Never put grants or
  credentials in download URLs or browser persistent storage.
- Live states: `pending_consent,denied,ended,expired,failed`; no `active` or
  `connecting` claim. Operator approval and endpoint consent are different. The
  root-only context response includes requester UUID and purpose for review.

## Retention and unavailable behavior

Source defaults are inactive examples, not live configuration changes:
`MONITORING_FOUNDATION_ENABLED=false`, `MONITORING_IMPORT_ENABLED=false` with the
normal `LINGAASYS_` prefix. New imported observations receive a 90-day maximum;
images seven days. Expiry is persisted at import and excludes reads immediately.
Configuration changes apply to new imports; changing an existing retention policy
needs an explicit approved rollout. Stored-row/payload purge is a bounded manual action,
not an automatic background job. Attendance/history and audit records are retained
pending an approved business retention policy. Capability status says this explicitly.
The encrypted image store shares the existing server encryption key; changing that
key needs a separately planned re-encryption/recovery process, never a fallback.
Database WAL, backups and storage-level erasure require separate retention controls;
clearing a row is not a claim of secure erasure from every storage layer.

Existing authentication is always required. Foundation-disabled operations return
409 `capability_unavailable`; enabled with old schema returns `migration_required`.
Unauthorized objects return 404 without identity disclosure. Root/permission denial
is 403. Stale/incorrect read authorizations return 403 `read_authorization_required`.
Validation is 422; payload budgets 413; conflicts 409; unavailable media 503.
Errors retain `{error:{code,message,details?}}`; input values/secrets are omitted.

No automatic attendance, endpoint activity/domain/USB collection, capture command,
positive endpoint-consent channel, streaming, remote control or background recording
is implemented. Do not show an operational monitoring state from these contracts.
Windows Agent collectors/helpers, real consent transport and VM validation remain
separate approvals. The absolute session cap remains untouched/off live.

## Migration and ownership

Six additive tables: `monitoring_attendance`, `monitoring_attendance_revisions`,
`monitoring_observations`, `monitoring_read_authorizations`,
`monitoring_private_screenshots`, `monitoring_live_view_sessions`. Migration does
not backfill/delete legacy records, seed accounts, change permissions or activate
features. Foreign keys protect identity/history rather than cascading their loss.
Downgrade deletes new foundation data; it is tested only in disposable PostgreSQL
and is not approved against the live database.

Codex owns backend, migrations, contract export, tests and the backend startup gate.
The gate explicitly permits the old schema only while monitoring is disabled;
unknown/divergent revisions still fail closed. **No live migration is applied.**
Backup/restore revision allowlists still target the legacy schema and must be
reviewed and tested before any live migration or activation.
KiloCode owns all `apps/web/**`, including DTO/client additions. Contract changes
return to Codex; no frontend workaround for an authorization or missing API.
Use this snapshot for isolated frontend fixtures. Phase 4C frontend delivery is
verified by Phase 4D below. Live migration/activation and any Windows Agent operation
await separate approval.

## Phase 4D integration status

Phase 4C frontend and real Phase 4D Chrome/FastAPI/disposable-PostgreSQL verification
are delivered; see [integration evidence](../../ui-phase4d-results.md) and
[KiloCode follow-up](../../phase4d-kilocode-handoff.md). The 4B.1 API snapshot is
unchanged and matched the fixture server. Native dump/restore verified rows,
structure, ownership/ACLs and encrypted media; PostgreSQL 18 CHECK-text rewrites
were verified by server-parser equivalence, not by disabling checks.

Live migration/activation remains pending: the existing Linux-oriented operator
backup/restore helper is not a supported Windows recovery workflow. Terminal Live
View request-id reuse and unsupported Activity/USB identity search require frontend
follow-up. No collection, positive endpoint consent, stream or agent deployment
is implied by passing isolated tests. Phase 4D stopped; later phases need approval.
