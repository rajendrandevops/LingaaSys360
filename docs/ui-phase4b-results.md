# Phase 4B backend monitoring foundation

Implemented and verified October 16, 2026. **Backend foundation only; not deployed
or activated against the live database.** KiloCode's frontend tree was not edited.
Phase 4C and Windows Agent operations have not begun.

Canonical handoff: [contract guide](contracts/phase4/README.md) and
[typed OpenAPI snapshot](contracts/phase4/openapi.json), version 4B.1.

## Completed contracts

| Module              | Backend delivery                                                                                                                                                      | Operational boundary                                                                                                                                                                     |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Attendance          | Scoped/manual records, timezone/shift/status validation, unique work dates, optimistic corrections, immutable revisions, audited mutations, paginated history and CSV | No heartbeat inference, automatic attendance, self-clock-in, split-shift workflow or historical HR-membership reconstruction. Legacy records remain intact and require provenance review |
| Activity            | Strict persisted intervals, event-time assignment identity, scoped/global/day reads, filters/paging, idempotent atomic operator imports and CSV                       | No activity collector; boot/login fields remain unknown. Gaps are not turned into work, idle or break                                                                                    |
| Applications & URLs | Normalized application/domain observations, accurate paged compatibility/directory responses, union-based aggregates, validated-source dashboard counts and CSV       | No browser capture, unrestricted URL history, page content or window titles; legacy usage is not silently merged                                                                         |
| Productivity        | Non-mutating catalog/rule/resolution GETs, scoped read-only recorded-classification aggregates, overlap/coverage limitations                                          | No verified work denominator or employee scores; source is explicit operator input, not verified endpoint telemetry                                                                      |
| USB                 | Normalized attach/detach records, immutable event-time scope, root-only list/export, no raw serial persistence, bounded retention                                     | No device-side collector or blocking operation; ordinary role keys cannot grant root-only access                                                                                         |
| Screenshots         | Validated/minimized private image imports, encrypted PostgreSQL content, scoped metadata/content authorization, thumbnails, atomic deletion/tombstone, expiry/purge   | No screen capture or public media URL; tests use generated geometric raster fixtures only                                                                                                |
| Live View           | Root/fresh-MFA requests and operator approval, explicit withdrawal/stop, idempotency, hard expiry and session/assignment invalidation, audit                          | Operator approval cannot forge endpoint consent. Positive consent/start explicitly fail; no stream, signaling, remote control, recording or capture                                      |

Every sensitive data read requires an audited, session-bound authorization from
POST before a read-only GET. USB/media/exports require fresh MFA. Grants cannot
outlive the five-minute MFA freshness window. Headers carry the authorization ID;
it cannot substitute for authentication, permission or department checks. GETs do
not seed data, append audits, renew sessions or persist expiry transitions. This
logs the authorization window; it does not claim an audit event for each GET.

All employee monitoring uses explicit scope; unauthorized objects are hidden.
The deployment remains one organization per database. Client-selected tenant
context is rejected; this is not a multi-tenant product certification. No APIs
accept client-supplied employee/department attribution for device observations.
Assignment history, not current assignment, binds accepted event intervals.

Resource protections include bounded date/page/import/export queries, streaming
request-size budgets, bounded image decoding, metadata stripping, deferred image
body loading for lists/purge, no-store media/data responses and redacted validation
errors. Classified overlaps are counted once per employee; conflicting classes
become neutral. Recorded classification is not rewritten when rules change.

## Database and activation

Migration `4b7e91a0c2d3` adds six new tables to parent `9a4e2c7d1b60`. It does not
alter/backfill legacy tables, create users, change role grants or enable features.
Foreign keys protect history/identities. Downgrade is destructive to new foundation
records and was exercised only in disposable PostgreSQL.

The live Windows database stays on **9a4e2c7d1b60**. The backend startup gate was
updated to recognize this additive optional migration: existing features may
continue on the old schema only with monitoring disabled. Enabling monitoring on
the old schema is refused; unknown/divergent revisions remain refused. No automatic
migration is added to the launcher.

Before any live upgrade, review and test the backup/restore revision allowlist:
the existing backup tooling still targets the legacy revision. Startup compatibility
does not certify backup/restore compatibility with the new tables.

`LINGAASYS_MONITORING_FOUNDATION_ENABLED` and `LINGAASYS_MONITORING_IMPORT_ENABLED`
default false and remain false live. The absolute session cap stays disabled.
Activating either feature is a separately approved deployment/configuration step,
not part of this implementation. Existing server processes were not restarted to
load the new foundation against the old schema.

New imports receive stored expiry (observations 90 days, images seven by inactive
source defaults). Reads deny expired data. A bounded, explicit root/fresh-MFA purge
clears expired observations/media and finalizes expired control records. No scheduler
was installed. Attendance/correction/audit retention remains subject to an approved
business policy. Legacy data is not deleted by this worker.

## Test evidence

- **466 backend tests passed**, including 26 Phase 4B regressions. Existing
  authentication, MFA, session, authorization and UI-contract regressions remain
  passing. Output retains 14 existing FastAPI/Starlette deprecation warnings.
- **7 isolated PostgreSQL checks passed**: full migration chain to parent, new-head
  upgrade/downgrade/re-upgrade with retained legacy identity, real HTTP password/MFA
  and persistence, SQL constraints, concurrent correction conflict handling,
  encrypted media/control-plane behavior, GET audit integrity, rejection of live
  connection targets, and migration/model drift detection.
- **39 live PostgreSQL read-only checks passed**: dedicated local role/database,
  safe privileges, unchanged legacy revision and queryable legacy models. The
  updated read-only startup preflight accepts legacy mode and reports the pending
  optional monitoring migration.
- **23 startup/backup schema-gate tests passed**, including refusal to enable the
  foundation before migration and continued rejection of unknown schema heads.
- Ruff lint/format checks and Git whitespace checks passed. OpenAPI was exported
  with a global database-connection refusal guard; no dotenv, authentication or live
  requests are used by export. Frontend tests/build were not run for this backend
  slice, and no frontend changes are claimed.

The PostgreSQL runner creates a new cluster/database under ignored `dist/` on a
random loopback port, never 5432. Before writes it verifies role/database/port/data
directory and installs connection/checkout guards; inherited libpq redirection and
dotenv are disabled. Only synthetic fixtures exist there. The private cluster is
stopped in cleanup; existing PostgreSQL services/roles/databases are untouched.

Read-only comparison with the retained recovery baseline confirmed unchanged
account identities/password hashes, roles/grants, organization, departments,
employees, device identities/credentials/assignments and security settings.
Normal live authentication events advanced session/audit/MFA replay state since
that earlier baseline; those operational counters are not claimed unchanged.
No live authentication or account mutation was performed by this phase.
Initial Windows `pg_ctl` output-pipe inheritance caused a test-runner wait; it was
fixed by directing output to a private fixture log, and that fixture was stopped
before retry. This did not affect the live server.

Reproduce backend tests with:

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q --tb=line -p no:cacheprovider -o addopts=
.\.venv\Scripts\python.exe apps/api/verify_phase4b_postgres.py
.\.venv\Scripts\python.exe apps/api/export_phase4b_contract.py
```

The isolated PostgreSQL test module must be run through its guarded runner, not
directly against an external URL. Applying the new migration to the live database
is not authorized by these commands or by the Phase 4B scope.

## Files in this phase

New backend files:

- `apps/api/app/domains/monitoring/{models,foundation,foundation_schemas,foundation_router}.py`
- `apps/api/app/core/monitoring_limits.py`
- `apps/api/migrations/versions/4b7e91a0c2d3_monitoring_foundation.py`
- `apps/api/tests/test_phase4b_monitoring.py`
- `apps/api/tests_windows_postgres/test_phase4b_isolated.py`
- `apps/api/{verify_phase4b_postgres,export_phase4b_contract}.py`

Existing backend/tooling files extended:

- `apps/api/app/core/config.py`, `app/main.py`, `app/domains/monitoring/router.py`
- `apps/api/app/domains/productivity/router.py`, `migrations/env.py`
- `apps/api/tests/conftest.py` (explicit isolated category setup), `.env.example`, `pyproject.toml`
- `scripts/check_db_revision.py`, `scripts/tests/test_db_revision.py` (backend startup compatibility)

Documentation: canonical contracts/snapshot, this report, phase ownership handoff,
UI completion checklist and roadmap. Pre-existing uncommitted changes elsewhere
are preserved and are not attributed to this phase.

Stop after Phase 4B. New frontend implementation, live migration/activation,
retention policy rollout and any Windows Agent operation need separate approval.
