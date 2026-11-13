# Phase 4F — Genuine PDF reports: implementation and verification

Verification date: **October 19, 2026 (America/Los_Angeles)**.

Phase 4F implements server-generated PDFs for **device inventory, assignment
history and persisted alerts**, integrated into the existing Reports page.
The approved frontend design is preserved. This continuation verified the saved
implementation and completed documentation; it did not rewrite the renderer or
change application source files.

## Implementation

- `POST /api/v1/governance/reports/pdf` uses the same authorized query/projection
  as the existing list and CSV formats. No fabricated monitoring records.
- ReportLab **5.0.1** generates actual PDFs with the exact approved logo, report
  title, UTC generation time, search/date filters, scope/data-basis explanation,
  repeated table headings, page numbers and explicit empty-result text.
- The logo is bundled in the Python package. Pixel comparison against the original
  PNG passed; wheel inspection confirmed the renderer and exact packaged asset.
- JSON report responses advertise `export_formats: ["csv", "pdf"]`. The existing
  PDF control stays unavailable on older backends without that capability.
- The frontend downloads authenticated PDF bytes, shows a loading state, prevents
  duplicate export clicks, handles errors without requiring a reload and releases
  download object URLs. CSV remains supported with the same selected filters.
- Limits reject oversized reports rather than silently truncating them: 1,000 rows,
  2,000 characters per cell/metadata paragraph, 600,000 total input characters,
  100 pages and 10 MiB output. Two export slots per process; 15-second cooperative
  layout deadline. See the contract for precise limits and error handling.

Canonical contract: [Reports API](contracts/reports.md).
Source-derived schema: [Reports OpenAPI subset](contracts/reports.openapi.json).
The saved OpenAPI paths and referenced schemas were compared with the current
application schema and matched. No database connection is used by contract export.

## Executed verification

The backend/security/PostgreSQL rows below were rerun during this continuation.
Frontend and Chrome results are retained from the completed Phase 4F execution;
they were not rerun because this continuation made no frontend source changes.

| Check                                              | Confirmed result                                                             | Evidence                                                                                                           |
| -------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Complete backend regression suite                  | **484 passed**, zero failures/skips; 14 deprecation warnings; 190.83 seconds | `apps/web/dist/phase4f-verification/backend.xml`                                                                   |
| PDF, governance and browser-session security suite | **43 passed**: 18 PDF, 12 governance, 13 browser-session tests               | `apps/web/dist/phase4f-verification/pdf-security.xml`                                                              |
| Isolated PostgreSQL runner                         | **8 passed, 3 skipped**, 9.40 seconds; private cluster stopped               | `apps/web/dist/phase4f-verification/postgres-summary.json`; private cluster logs under ignored `dist/phase4b-pg-*` |
| Reports GET read-only probe                        | **9 successful GETs, zero mutating SQL statements, all 43 tables unchanged** | `apps/web/dist/phase4f-verification/read-only-and-package.json`                                                    |
| Frontend regression suite                          | **121 passed, zero failed/skipped**                                          | Completed Phase 4F Node test execution over `apps/web/tests/*.test.mjs`                                            |
| TypeScript / ESLint / Prettier                     | **Passed**                                                                   | Completed Phase 4F checks; final ESLint rerun passed after test-only Blob import correction                        |
| Production frontend build                          | **Passed**, 129 modules                                                      | `apps/web/dist/phase4f-build/`                                                                                     |
| Real Chrome PDF integration                        | **8 groups passed**, 30 API requests, zero browser runtime errors            | `apps/web/dist/phase4f-browser/results.json`                                                                       |
| Backend Ruff lint/format                           | **Passed**, seven Python files formatted                                     | Governance package, export script, PDF/UI-contract/PostgreSQL tests                                                |
| Package/logo/OpenAPI validation                    | **Passed**                                                                   | `apps/web/dist/phase4f-verification/read-only-and-package.json`; wheel under `dist/phase4f-package/`               |

The three PostgreSQL skips are the existing **Phase 4D-only** backup/restore,
monitoring Chrome integration and authorization/retention matrix. They are not
PDF failures and are not claimed as rerun. The eight executed checks include
isolated migration upgrade/downgrade, persisted foundation checks, target guards,
metadata compatibility and the new persisted PDF/audit check. No Phase 4F migration
is needed. The runner used a new private loopback cluster and explicitly refused
the live database/port 5432.

During the first full run, two stale Dashboard source assertions from before
Phase 4E failed. They were updated to the approved Dashboard's actual cards,
labels and unavailable-state copy; Dashboard code was not changed. The initial
PostgreSQL sandbox launch and frontend build encountered Windows sandbox access
restrictions; their authorized retries outside that sandbox passed. The package
build succeeded with normal isolated build dependencies after the no-build-isolation
attempt found Hatchling absent. These initial attempts are not counted as passes.

## Security and correctness

- Both `reports:view` and `reports:export` are required. Missing authentication and
  missing export permission are rejected. Ordinary role permissions do not grant
  organization-wide access.
- Department-scoped exports for all three report kinds excluded other departments.
  Inventory uses current assignment; history/alerts preserve event-time scope.
- Existing fresh MFA is mandatory: five minutes from MFA-strength authentication.
  Expired freshness produces `403 fresh_mfa_required`; no bypass or new policy.
- Cookie exports reject missing CSRF headers and untrusted Origin. Existing cookie,
  idle-session, logout and revocation coverage passed in the targeted security suite.
- Successful export preparation commits `report.pdf_exported` with actor and minimal
  metadata. Search text, record contents and credentials are excluded from audit
  metadata. Failed generation is not recorded as successful export preparation.
- Verified PDF signature, parser-readable text, embedded logo, safe fixed filenames,
  `application/pdf`, `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- Verified inclusive UTC date filtering, literal search, empty results, multiline
  tables with repeated headings, a 150-record multipage export, rejection at 1,001
  records, character/page/time/byte bounds and busy-slot `503` with `Retry-After: 5`.
- Input text is escaped before paragraph layout. Literal markup remains text, not
  externally loaded images or active content. Unsupported glyphs have explicit
  Unicode-code-point notation rather than silent replacement.
- Existing CSV permissions, projections, formula escaping, headers and filters
  passed regression tests. A browser CSV download matched the selected PDF filters.
- A separate SQL probe ran JSON, CSV and CSV-data GETs for all three report kinds.
  It observed no INSERT/UPDATE/DELETE/DDL and verified unchanged table fingerprints,
  including sessions and audit records. Exports are audited by POST only.

All writes were confined to synthetic SQLite fixtures and a disposable PostgreSQL
cluster. No live account, credential, database record, MFA setting, RBAC definition,
monitoring flag, session-cap setting or Windows Agent was changed. No live API export
was attempted because successful exports intentionally append audit records.

## Chrome evidence retained

`apps/web/tests/verify_pdf_integration.py` serves the built React app locally and
relays intercepted API requests to actual FastAPI handlers with an isolated
in-memory database. It uses a fixture bearer session; cookie/CSRF behavior is
covered separately by backend tests. This is not a live-database or real-account
login test.

The eight groups cover:

1. Filtered inventory PDF download, loading guards and UTC date filters.
2. Matching filtered CSV download.
3. Assignment history and persisted alert PDFs.
4. Valid empty-result PDF.
5. Actual backend limit error followed by successful retry without reload.
6. Reports rendering at 1366, 1024 and 390 pixels; document overflow assertion.
7. Fresh-MFA expiration rejection and reauthentication guidance.
8. Exactly five successful export audit records; failed exports not marked successful.

The only error HTTP responses were intentionally induced **422** and **403**.
Preserved evidence paths, relative to the project:

- `apps/web/dist/phase4f-browser/results.json`
- `apps/web/dist/phase4f-browser/reports-1366.png`
- `apps/web/dist/phase4f-browser/reports-1024.png`
- `apps/web/dist/phase4f-browser/reports-390.png`
- `apps/web/dist/phase4f-browser/fresh-mfa-required.png`
- `apps/web/dist/phase4f-browser/lingaasys360-inventory.pdf` — 1,302,168 bytes, one page
- `apps/web/dist/phase4f-browser/lingaasys360-assignments.pdf` — 1,302,067 bytes, one page
- `apps/web/dist/phase4f-browser/lingaasys360-alerts.pdf` — 1,302,063 bytes, one page
- `apps/web/dist/phase4f-browser/inventory.csv`

Repeated downloads reuse filenames. The final alerts artifact contains the final
nonempty result; the empty-result download was parsed/asserted before that file
was overwritten. These artifacts contain synthetic fixtures only and remain ignored.

## Exact Phase 4F changed-file list

Compared with the saved **pre-Phase-4F content-hash baseline**, not with Git HEAD
(which includes substantial earlier uncommitted work):

| File                                                           | Phase 4F change                                                  |
| -------------------------------------------------------------- | ---------------------------------------------------------------- |
| `apps/api/app/domains/governance/assets/lingaasys360-logo.png` | Added original logo asset to backend package                     |
| `apps/api/app/domains/governance/pdf.py`                       | Added bounded PDF renderer                                       |
| `apps/api/app/domains/governance/router.py`                    | Shared report queries, audited PDF endpoint, capability metadata |
| `apps/api/export_reports_contract.py`                          | Added database-free contract exporter                            |
| `apps/api/pyproject.toml`                                      | ReportLab runtime and pypdf test dependencies                    |
| `apps/api/tests/test_frontend_ui_contracts.py`                 | Corrected two stale Dashboard assertions                         |
| `apps/api/tests/test_report_pdf.py`                            | Added 18 PDF regression/security cases                           |
| `apps/api/tests_windows_postgres/test_phase4b_isolated.py`     | Added persisted PostgreSQL PDF/audit check                       |
| `apps/web/src/components/GovernancePage.tsx`                   | Existing PDF control connected; loading/error/download handling  |
| `apps/web/src/components/operations.css`                       | Disabled PDF styling applies only while disabled                 |
| `apps/web/src/lib/api/client.ts`                               | Typed capability and authenticated PDF Blob request              |
| `apps/web/tests/authentication.test.mjs`                       | Three PDF transport/error regressions                            |
| `apps/web/tests/verify_pdf_integration.py`                     | Added isolated production-build Chrome integration               |
| `docs/contracts/phase4/README.md`                              | Link to separate Reports contract                                |
| `docs/contracts/reports.md`                                    | Canonical API/security/limits/deployment contract                |
| `docs/contracts/reports.openapi.json`                          | Source-derived two-path, three-schema contract                   |
| `docs/ui-phase4f-results.md`                                   | This completion report                                           |

Existing uncommitted work outside this list is preserved. Generated builds,
screenshots, PDF fixtures, test XML and private test-cluster files are ignored
verification artifacts, not additional application source changes.

## Remaining limitations and readiness

**Phase 4F is ready to close for the approved implementation and isolated verification scope.**
No blocking implementation defect remains for the three supported report kinds.
Live deployment and the follow-ups below remain separate. The 14 backend warnings
are existing Starlette/FastAPI HTTP 422 constant deprecations; no security test failed.

- **390px frontend follow-up:** the existing Reports table compresses long IDs and
  column labels into very narrow wrapped columns. The document-overflow assertion
  passes, but that does not establish good table readability. Desktop/tablet
  presentation is usable. This pre-existing mobile issue was documented without a
  redesign or shared-layout changes.
- The bundled font does not cover every writing system. Missing glyphs are displayed
  as `[U+XXXX]` with an explanation; CSV retains original Unicode text. Full multilingual
  shaping requires a separately approved font/rendering enhancement.
- Rendering limits are bounded local safeguards, not production concurrency/load
  certification. The time check is cooperative; query execution has no new hard
  timeout. Concurrency limits are per process. Very long cells may require CSV.
- Monitoring PDFs are intentionally unsupported. No attendance/activity/productivity
  scores, screenshots, USB observations or collected usage were fabricated.
- Live deployment was not performed. Dependencies are installed in the local venv;
  the running development backend must load the updated code through the established
  launcher/restart workflow when the operator is ready. No migration or feature
  activation is needed. No live credentials or records were used for verification.

## Operator browser verification after loading the updated backend

1. Open the existing local frontend and hard-refresh. Sign in normally with MFA.
2. Open **Governance → Reports**. Select **Device inventory**, **Assignment history**
   or **Alerts**. Set search and From/Through UTC dates as needed.
3. Within five minutes of verified sign-in, click **Export PDF**. Open the downloaded
   `lingaasys360-<kind>.pdf` and check the logo, filters, timestamp and records against
   the list. This authorized export adds an audit entry; it does not edit source data.
4. Click **Export filtered CSV** to compare the same filtered dataset.
5. If fresh MFA is required, sign out and sign in with MFA again. Do not change MFA
   policy. For size/layout limits, narrow filters or use CSV.
6. If PDF remains unavailable, confirm the current backend has been restarted with
   the updated dependencies and endpoint; the UI deliberately keeps older servers
   in the unavailable state.

Reproducible isolated commands:

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q -o addopts= --tb=short
.\.venv\Scripts\python.exe -m pytest apps/api/tests/test_report_pdf.py apps/api/tests/test_phase3_governance.py apps/api/tests/test_browser_sessions.py -q -o addopts= --tb=short
.\.venv\Scripts\python.exe apps/api/verify_phase4b_postgres.py
.\.venv\Scripts\python.exe apps/web/tests/verify_pdf_integration.py
```

The Chrome script requires the existing production build at
`apps/web/dist/phase4f-build`; it starts only an isolated static test server and
does not start a live backend or agent. Phase 4F stops here. No commit, push,
Agent deployment, monitoring activation or next-phase implementation was performed.
