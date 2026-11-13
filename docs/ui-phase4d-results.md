# Phase 4D full-stack integration review

October 16, 2026. **Isolated verification complete; live activation is not approved.**
The seven monitoring interfaces were exercised against real FastAPI and a newly
created PostgreSQL 18 cluster, not mocked success responses. Frontend-owned source
and canonical API schemas remained unchanged. Outstanding frontend findings and
Windows recovery-tooling gates prevent an unconditional activation recommendation.

## Confirmed integrations

| Module              | Real full-stack evidence                                                                                                                                                      | Operational limit                                                                                              |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Attendance          | Normal cookie/MFA login; manual create, correction, PostgreSQL persistence, one initial correction PATCH, immutable history, concurrent stale-revision 409                    | Explicit manual provenance only. No heartbeat inference or automatic source.                                   |
| Activity            | Event-time fixture assignment, 25 real records, server pagination/filter totals, empty state, compatible Employee 360 day projection with read grant                          | Agent collection absent. Activity text-search control needs KiloCode follow-up.                                |
| Applications & URLs | Normalized app/domain records, employee-scoped union time of 600 seconds for overlapping 600/300-second observations, literal domain search/type filters, real authorized CSV | No browsing paths/content. No analytics device filter or server sorting; current-page sorting only.            |
| Productivity        | Real observation/classification aggregates, three meters, null coverage and employee score; GET catalog initialization remains absent                                         | Recorded usage context is not employee performance. No verified work denominator or collector.                 |
| USB Events          | Real normalized attach observation, root-only directory, response masking, ordinary-user denial, scoped export authorization contracts                                        | No raw serial storage, collector or blocking. Text-search UI follow-up.                                        |
| Screenshots         | Real encrypted private PNG fixture, object-bound grant, authenticated Blob view, corrupt-ciphertext 503, audited deletion/tombstone, expiry denial and bounded purge          | Only generated 8×8 geometric fixtures. No desktop capture/public storage/automatic purge scheduler.            |
| Live View           | Purpose/device-bound request, separate operator approval, withdrawal, hard expiry, termination and session revocation                                                         | Positive endpoint consent/start refused. No stream/control/capture. New-request idempotency UI defect remains. |

Every exercised browser API operation was matched against the real server OpenAPI:
endpoint, method, allowed query/body fields and required body fields. The published
27-path / 45-schema monitoring snapshot also matched the running fixture server.
Requests reused the existing CSRF/cookie client; normal fixture password and MFA
verification issued the browser session. Tokens and recovery values were not logged.

Actual browser responses included **401, 403, 404, 409, 422 and 503**, plus normal
200/201/204 responses. These came from real authorization/validation, revision
mismatch, stale correction, unknown session, corrupt media and revoked-session
conditions. No HTTP error response was fabricated to make these checks pass.

Feature-disabled state used only the private test-process setting. Migration-required
state used an explicitly simulated revision mismatch in the disposable fixture,
restored immediately afterward. Actual schema upgrade/downgrade/re-upgrade was tested
separately. No deployment flag or schema changed in the Windows development database.

## Security, provenance and retention

- North/South ordinary fixture readers see only their assigned department in
  attendance, activity, usage and productivity. Cross-department collection filters
  return empty authorized results; foreign attendance history returns 404.
- Cross-session grant reuse and client-selected tenant context are denied. This
  remains a single-organization-per-database architecture, not multi-tenant certification.
- Ordinary users cannot obtain root-only USB or Live View access. Existing MFA,
  CSRF, session policy and permission enforcement remain authoritative.
- A per-request context probe observed **zero GET INSERT/UPDATE/DELETE/DDL** across
  the real HTTP workflows. Existing grant auditing remains an explicit POST operation.
- Corrections preserve employee/date/timezone and use revision conflicts. Audit
  and attendance revision records remain present. No endpoint heartbeat was used
  to produce attendance or observed work.
- Expired observations/media disappear from reads before purge. A root/fresh-MFA
  manual purge removes expired observations, clears encrypted image content and
  preserves the required audit/deletion metadata. No background purge was installed.
- Invalid stored image encryption produces 503 without exposing cipher/key material.
  Session revocation produces 401 and the existing login flow. A real fresh-MFA
  failure produces 403 without pretending the ordinary session has expired.

## Migration and native backup/restore

Migration `4b7e91a0c2d3` was upgraded from `9a4e2c7d1b60`, downgraded and upgraded
again only in the guarded disposable PostgreSQL cluster, preserving a legacy
identity marker. Model/schema drift and SQL constraints were checked.

Native PostgreSQL 18 `pg_dump`/`pg_restore` round-trip into a second database in the
same private cluster passed. All public-table row fingerprints, columns, indexes,
constraint names/flags, ownership and relation ACLs matched. Source fixture data
was unchanged by the backup/restore. Encrypted media retained identical ciphertext
and decrypted to identical content with the same fixture encryption key.

The initial comparison exposed **five equivalent CHECK expressions** whose array
casts PostgreSQL 18 rewrites when reparsing a dump. Their names/flags were unchanged.
The verifier reparses both expressions on temporary clones using PostgreSQL itself;
it does not strip casts, drop checks or ignore semantic differences. Restored
constraints also rejected invalid monitoring data. This was a comparison false
positive, not lost data or weakened validation.

**Remaining activation gate:** `scripts/backup_local_database.py` is still a legacy
Linux-oriented operator tool. It assumes `/proc`, POSIX ownership/permissions, a
specific role/cluster identity and old revision allowlists. Its raw textual CHECK
comparison also needs the reviewed PostgreSQL 18 compatibility treatment. It was
not invoked against Windows live data, and its guards were not relaxed. The
successful native fixture round-trip does not certify a supported Windows operator
backup/key-recovery/restore workflow. That must be implemented/reviewed separately
before any live migration, with protected backup and encryption-key recovery.

## Defects and ownership

No Phase 4B runtime endpoint/schema/security defect requiring application changes
was found in the exercised workflows. No new migration or API field was needed.

Codex-owned compatibility/test fixes:

1. Updated an obsolete backend source-contract regression which still expected
   the pre-Phase-4C generic placeholder and prohibited real monitoring controls.
   It now checks the documented capability gate, context propagation and guarded
   transport. Existing Devices checks are retained.
2. Added real PostgreSQL/Chrome/backup integration coverage and guarded opt-in
   execution. Corrected the test-only attendance revision reference to `entry_id`.
3. Replaced an overly strict raw CHECK-text comparison in the new isolated
   verifier with server-parser equivalence plus unchanged structural constraints.

Frontend changes were deliberately not made. See
[exact KiloCode handoff](phase4d-kilocode-handoff.md):

- **K4D-01:** Request session after termination with unchanged device/purpose
  replays the ended idempotent request. Reproduced against the real backend and
  recorded separately from successful lifecycle checks.
- **K4D-02:** Activity/USB expose identity search although their minimized event
  contracts require `identity=null`; any nonblank text search cannot match.
- **K4D-03:** Ordinary fresh-auth failure copy incorrectly implies MFA is always
  required. This is guidance only; actual backend policy was not changed.

## Regression evidence

- **466 backend tests passed**, including existing authentication, MFA, security,
  department-scoping and monitoring API contract tests. Existing deprecation warnings
  are retained; they are not suppressed or presented as new failures.
- **115 frontend tests passed**, read-only execution against unchanged frontend files.
- **10 isolated PostgreSQL tests passed**: the seven Phase 4B cases plus native
  backup/restore, real Chrome full stack, and additional RBAC/retention/audit matrix.
- The real browser test passed **12 workflow groups** with no runtime errors and
  observed the separate K4D-01 finding. Request schemas were checked against OpenAPI.
- **23 startup/backup revision-guard tests passed.** Unknown revisions and pending
  migration/activation continue to fail closed where required.
- TypeScript, ESLint, frontend Prettier checks, backend Ruff checks and production
  build passed. Build output was redirected to `dist/phase4d-build`; the frontend
  source and existing `apps/web/dist` were not used as output targets.

The PostgreSQL runner clears inherited libpq/application redirection, disables dotenv,
creates a new loopback cluster on a random port other than 5432/8000/5173 and verifies
database/role/port/data directory before writes. Global SQLAlchemy target and checkout
guards reject the live endpoint. A second restore connection has an explicit private
database allowlist and the same verified cluster identity. Each cluster was stopped
in cleanup; artifacts remain under ignored `dist/phase4d-pg-<run-id>/` only.

Evidence artifacts: `backup-results.json`, `check-reparse-results.json`,
`restore-comparison.json`, `browser/results.json`, `browser/request-contracts.json`
and `security-results.json` in the latest guarded run directory. They contain
statuses/schema names/counts, not credentials or employee observation payloads.

## Files changed

- `apps/api/verify_phase4b_postgres.py`: optional Phase 4D entry using the same guard.
- `apps/api/verify_phase4d_postgres.py`: dedicated approved-phase runner.
- `apps/api/tests_windows_postgres/test_phase4b_isolated.py`: read probe and three
  opt-in integration cases. They remain skipped outside the Phase 4D runner.
- `apps/api/tests_windows_postgres/phase4d_integration.py`: private database,
  backup/restore, scope, audit and retention verification.
- `apps/api/tests_windows_postgres/phase4d_browser.py`: real browser/API contracts.
- `apps/api/tests/test_frontend_ui_contracts.py`: obsolete-placeholder regression updated.
- This report, KiloCode handoff, completion checklist, roadmap and phase ownership/
  canonical handoff status notes. No frontend, agent, live env or application-security
  configuration files were edited.

## Exact verification procedure

From the workspace PowerShell, with the existing frontend on `http://127.0.0.1:5173`:

```powershell
.\.venv\Scripts\python.exe apps/api/verify_phase4d_postgres.py
```

This opens an isolated headless Chrome context, signs in only to its private fixture
backend, exercises all seven modules, validates actual responses and PostgreSQL
persistence, revokes only its fixture session and stops its private server/cluster.
It never forwards API requests to the live FastAPI service or reads recovery files.
Do not run the PostgreSQL test module directly against an arbitrary URL.

The complete regression commands are:

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q --tb=line -p no:cacheprovider -o addopts=
.\.venv\Scripts\python.exe -m pytest scripts/tests/test_db_revision.py scripts/tests/test_backup_revision_contract.py -q --tb=line -p no:cacheprovider -o addopts=
$env:Path = 'C:\Program Files\nodejs;' + $env:Path
node --test apps/web/tests/*.test.mjs
npm.cmd run typecheck --workspace @lingaasys360/web
npm.cmd run lint --workspace @lingaasys360/web
npm.cmd run build --workspace @lingaasys360/web -- --outDir C:\Users\Admin\Documents\LingaaSys360\dist\phase4d-build
```

For safe ordinary browser inspection now: hard-refresh the existing local frontend,
sign in normally and open each monitoring module. Expect disabled/unavailable
guidance in the inactive live environment; do not insert fixture records there.
Manual functional-write steps require the isolated harness, or a separately approved
activation after the blockers above are addressed. KiloCode's detailed reproduction
steps use only disposable fixtures.

Windows Agent collection, visible consent transport, capture/streaming, retention
scheduling and agent deployment/VM certification remain outside this phase. No live
migration, flag/session-cap activation, credentials/live-record changes, agent start,
commit or push occurred. Stop after Phase 4D; do not begin Phase 4E or Phase 5.
