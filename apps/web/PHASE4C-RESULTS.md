# Phase 4C frontend monitoring foundation

October 16, 2026. Frontend integration implemented against the published Phase 4B.1
OpenAPI and handoff. This delivers monitoring UI, not operational agent collection.
All changes in this phase are inside `apps/web/**`. Canonical backend contracts,
backend code, migrations, shared/root configuration and Windows Agent code remain
untouched. Existing uncommitted work is preserved.

## Modules

| Module              | Implemented interface                                                                                                                                                                      | Remaining operational boundary                                                                                                                |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Attendance          | Scoped manual directory, inclusive work-date and department filters, employee-ID search, server pagination, confirmed manual entry, optimistic correction, immutable revision history, CSV | Manual only; no heartbeat inference or automatic attendance. Legacy provenance restrictions remain enforced by the API.                       |
| Activity            | Newest-first timeline, UTC date/state/identity filters, employee/device/department scope, server paging, event-time details, CSV                                                           | Only validated stored observations. No collector or fabricated timeline.                                                                      |
| Applications & URLs | Application/domain aggregate and observation views, search, supported date/scope/type/classification filters, paging, current-page aggregate sorting, CSV from observation view            | No full URLs, page content or browsing-history capture. Aggregate totals are not summed into work time.                                       |
| Productivity        | Read-only aggregate cards, recorded-classification meters, observation window and coverage limitations, paged identities                                                                   | Coverage and employee scores remain unavailable. Existing classification-rule editor remains available in a separate view.                    |
| USB Events          | Root-only normalized event directory, filters/paging, masked identifiers, details and confirmed authorized CSV                                                                             | Ordinary USB role keys cannot grant Super Admin access. No collection or blocking.                                                            |
| Screenshots         | Stored-metadata gallery, separately authorized image viewing, confirmed deletion, expiry and retention guidance                                                                            | No capture/upload control, public image URLs or simulated employee screenshots.                                                               |
| Live View           | Authorized device search/selection, confirmed purpose-bound requests, known-session lookup, approval, withdrawal, termination, expiry countdown/status                                     | No session-list endpoint, positive endpoint-consent transport, streaming, remote control or capture. Operator approval never implies consent. |

Disabled, unavailable, unauthorized, loading, empty, conflict and error states are
distinct. A missing endpoint or migration is not presented as a zero-row dataset.
Collection remains explicitly unavailable even when stored observations exist.

## Authentication and data handling

The existing cookie/CSRF/session API client is reused. No authentication, MFA,
password policy or session-policy behavior was changed. Monitoring grants are
created by audited POST and held only in memory, bound to the current client auth
generation. Data GETs use `X-Monitoring-Access`; grants never appear in URLs or
browser persistent storage. Concurrent reads share one pending grant. Expired or
server-rejected read grants can be reacquired after an explicit refresh, without
an automatic security retry. Fresh-MFA failures direct the user through the
existing sign-out/sign-in workflow.

Images are fetched as authenticated PNG Blobs, with an object-bound grant. Object
URLs are revoked on close, unmount, logout or the earlier of grant/content expiry.
Late data and binary responses from a previous authentication generation are
discarded. No employee data or tokens are printed to the console.

Manual attendance sends the existing employee identity, work date, IANA zone,
explicit offset-aware clock times, status and reason. Corrections echo the immutable
fields and expected revision; duplicate submissions are guarded. Backend authorization,
validation, audit logging, immutability and conflict handling remain authoritative.

## Validation evidence

- **115 frontend unit/component checks passed:** 99 existing and 16 new monitoring
  checks. New checks cover OpenAPI filter allowlists, exact write contracts,
  authorization caching/expiry/rejection, session isolation, binary downloads,
  date/time validation, errors, initial permissions and honest loading states.
- **15 isolated Chrome verification groups passed.** Every browser API call is
  fulfilled by a local mock; no call is forwarded to FastAPI or PostgreSQL. No real
  password, TOTP or recovery code is submitted. Fixtures exercise manual creation,
  correction with exactly one PATCH, history, filters/paging, usage export, aggregate
  rendering, preserved rules, USB masking, screenshot view/expiry/logout/close/delete,
  Live View approval/withdrawal/expiry/termination, permission boundaries and 401 handling.
- All seven modules checked at **1366, 1024 and 390px**, device scale factor 1 and
  normal viewport scale, with document overflow assertions. Dark-theme and fixture
  screenshots are included. Dialog keyboard focus, Escape dismissal, disabled
  confirmation controls and explicit labels are checked. This is targeted keyboard
  coverage, not a full screen-reader or WCAG certification.
- TypeScript, ESLint, scoped Prettier checks and production build passed.
- No backend/PostgreSQL tests are claimed as a new Phase 4C run. Backend evidence
  remains the separately recorded Phase 4B results.

Reproduce from the workspace root (Windows PowerShell):

```powershell
$env:Path = 'C:\Program Files\nodejs;' + $env:Path
npm.cmd run test:ui
npm.cmd run test:monitoring --workspace @lingaasys360/web
npm.cmd run typecheck --workspace @lingaasys360/web
npm.cmd run lint --workspace @lingaasys360/web
npm.cmd run build --workspace @lingaasys360/web
npm.cmd run test:monitoring:browser --workspace @lingaasys360/web
```

The browser command needs the existing Vite server on `http://127.0.0.1:5173` and
local Chrome/Playwright. It does not start a backend, agent or database. API mocks
fail closed for unknown routes. Generated fixture screenshots and the browser
summary are under ignored `apps/web/dist/phase4c-fixtures/`. A normal production
build clears `dist`, so run browser verification after the build to retain them.
The browser fixtures are not bundled in the website or available as a production
sample-data toggle.

## Changed files

Existing files extended:

- `src/App.tsx`: authenticated user passed to monitoring views.
- `src/components/MonitoringPage.tsx`: capability-aware monitoring entry point.
- `src/components/Productivity.tsx`: analytics/rules view selection; existing rule editor retained.
- `src/components/EmployeeActivityTimeline.tsx`: compatible Employee 360 day reads now acquire the required activity grant and respect disabled monitoring.
- `src/lib/api/client.ts`: same authenticated transport supports binary responses and auth-generation checks.
- `package.json`: dedicated monitoring test commands; no dependency changes.

New files:

- `src/lib/api/monitoring.ts`: typed contracts, endpoint/filter allowlists and memory-only grants.
- `src/lib/monitoring.ts`: dates, validation, display formatting and safe error guidance.
- `src/components/monitoring/MonitoringDirectory.tsx`
- `src/components/monitoring/AttendanceEditor.tsx`
- `src/components/monitoring/AttendanceHistory.tsx`
- `src/components/monitoring/MediaViewer.tsx`
- `src/components/monitoring/LiveView.tsx`
- `src/components/monitoring/shared.tsx`
- `src/components/monitoring/monitoring.css`
- `tests/monitoring.test.mjs`
- `tests/verify_phase4c_browser.py`
- This frontend-owned report.

## Contract limits and handoff

No backend contract changes are required. Integration review identified and fixed
one existing-client gap: Employee 360 activity reads omitted the authorization
header required by the enabled Phase 4B API. The existing interval DTO is retained.
The current contract does not expose
aggregate server sorting, a Live View session list or streaming; the UI does not
invent those operations. Aggregate sorting is labeled **current page**. The
analytics endpoint has no device filter, so only its documented employee/department
scope is shown. Ordinary record directories can filter by device.

Employee/device filters use explicit UUIDs; department choices use authorized
records. Attendance entry and Live View offer searchable, paged employee/device
selection. Display names are not invented for event-time observations, whose DTOs
carry immutable IDs. Friendlier historical identity labels require a separately
agreed backend contract.

The six-table migration `4b7e91a0c2d3`, compatible backend runtime and feature flags
are prerequisites for live use. No migration, feature activation, credential or
live-record mutation was performed here. The existing backend backup/restore
compatibility gate still requires review before live migration. Endpoint collection,
real consent transport and streaming remain Windows Agent dependent and unimplemented.
The absolute session cap remains untouched.

To inspect safely in Chrome, hard-refresh `http://127.0.0.1:5173`, sign in normally,
then open the existing seven navigation entries. With the current inactive backend,
expect disabled/unavailable guidance and no enabled data mutation workflow. Do not
enable flags or enter live fixture records to demonstrate the UI. Use the isolated
browser command for functional write verification until a separate deployment is
approved.

Phase 4C stops after frontend validation. No Phase 4D, Windows Agent operation,
commit or push is included. Canonical roadmap/checklist updates are left to their
assigned documentation owner; this report records the frontend handoff only.
