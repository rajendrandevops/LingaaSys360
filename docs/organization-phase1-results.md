# Phase 1: Departments, Employees and Devices integration

Verified October 15, 2026 on Windows local development. Phase 1 is complete for
organization administration and device assignment. Employee monitoring remains
dependent on future agent capabilities. Phase 2 and agent deployment have not begun.

## Implemented

- Departments: existing audited CRUD and activation workflows retained; trimmed
  required fields, case-insensitive duplicate-name checks, normalized optional
  codes, server search/status filtering, stable 20-row paging and scoped totals.
  Dependency preflight lists all modeled department references. Referenced
  departments cannot be deleted; historical records are preserved. Foreign-key
  races return a safe conflict with rollback. The dialog offers deactivation as
  the alternative. Mutation guards prevent repeated submissions.
- Employees: removed the duplicate legacy PATCH; edits use one successful API
  response to refresh shared identity and assignment labels. Employee 360 edits
  also refresh that cache. Added server search, department/status/category filters,
  stable paging, employment status, scoped counts, loading/retry and no-match states.
  Optional name and EC fields distinguish omission from explicit clearing. Unknown
  categories, unsupported statuses and null required updates are rejected. Concurrent
  unique-key conflicts roll back without a partial edit.
- Lifecycle: Employee 360 already supports active/inactive status. Deactivation
  and department transfer require active device assignments to be removed first.
  Historical assignment records remain in their original department. No employee
  hard-delete endpoint was added; this preserves employee/device/audit history.
- Integration: departments and department employee details revalidate on entry;
  employee forms refresh department choices. Existing Device Assignment already
  reloads authorized departments and department employees, searches them, previews
  details, disables inactive employees and confirms writes. Newly created records
  now participate in the verified cross-module workflow. Counts, tables and Device
  Details refresh after assignment; device identity and agent credentials are retained.
- Premium shell, typography tokens, sidebar, navigation, login/MFA and password
  policy were preserved. Added only wrapping pagination controls and directory filters.

New read APIs (relative to `/api/v1`):

- `GET /departments/directory?q=&status=all&page=1&page_size=20`
- `GET /departments/{id}/dependencies`
- `GET /employees/directory?q=&department_id=...&status=all&category=Employee&page=1&page_size=20`

Directory responses contain `items`, filtered `total`, page metadata and scoped
summary `counts`. Employee summary counts respect the department selector but
precede text/status/category filtering; department summary counts precede directory
filters. Search treats SQL wildcard characters literally. Page sizes are bounded
at 100. Existing array APIs remain compatible for selectors and department-local
employee/device views; those compatibility reads are not claimed to be bounded.

## Verification

| Check                                                                               | Result                                                                                                                                                                                                                        |
| ----------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Full backend suite, isolated SQLite fixtures                                        | 416 passed; 14 existing FastAPI/Starlette 422 deprecation warnings                                                                                                                                                            |
| New Phase 1 cases included above                                                    | 13 passed: paging, search, scope, permissions, dependency guards, audit, optional clearing, invalid updates, transfer/deactivation                                                                                            |
| Frontend suite                                                                      | 92 passed, including one-update and cache propagation regressions                                                                                                                                                             |
| Windows PostgreSQL                                                                  | 40 passed: 39 read-only runtime checks and one TEMP-table organization integration test                                                                                                                                       |
| Chrome, actual React/FastAPI with isolated fixture API                              | Passed creation, invalid employee ID, single-PATCH edit, search/status/pagination, department update, protected/empty deletion, assignment/reassignment/unassignment, four cards/details, refresh and fixture backend restart |
| Chrome authorization/session regressions                                            | Passed scoped-manager list filtering and denied cross-department detail, anonymous denial, password/MFA fixture login, invalid MFA, logout, inactivity/expiry and cross-tab restoration                                       |
| Responsive browser checks                                                           | Departments/Employees at 1366 and 1024 px; Devices at 1280, 1024 and 390 px; no document overflow                                                                                                                             |
| TypeScript, ESLint, touched-file Prettier, Ruff check/format, Vite production build | Passed                                                                                                                                                                                                                        |
| Live application restart, read-only integrity comparison                            | Account/role, organization, assignment and device fingerprints unchanged; credentials unchanged; audit history retained; newer authenticated heartbeat received                                                               |
| Live HTTP / schema                                                                  | Frontend and backend health HTTP 200; revision `9a4e2c7d1b60`, no migration                                                                                                                                                   |

PostgreSQL writes used a single connection with `search_path=pg_temp`; every ORM
table was verified in `pg_my_temp_schema()` before route operations. Tests committed
and reloaded department/employee edits and assignments through separate ORM units,
then exercised directory search/count SQL against those private tables. Closing
the connection removes them. No application table was written by these fixtures.
Chrome intercepted all `/api/v1` traffic to a private in-memory backend. It used
only synthetic passwords/MFA codes, without recording inputs, screenshots or tokens.

Local URLs:

- Website: <http://127.0.0.1:5173/>
- Backend health: <http://127.0.0.1:8000/api/v1/health>
- API documentation: <http://127.0.0.1:8000/docs>

## Changed files in this phase

Some files already had uncommitted changes; the list below identifies Phase 1
touches, not ownership of their entire working-tree diff.

- Backend: `apps/api/app/domains/departments/{router,schemas}.py`;
  `apps/api/app/domains/devices/{router,repository,schemas}.py`.
- Frontend: `apps/web/src/components/{Departments,Employees,EmployeeDetail}.tsx`,
  `apps/web/src/components/operations.css`, `apps/web/src/data/operational.ts`,
  `apps/web/src/lib/api/client.ts`.
- Tests: `apps/api/tests/test_phase1_organization.py`,
  `apps/api/tests_windows_postgres/test_organization_persistence.py`,
  `apps/web/tests/{employee-profile,employee-identification}.test.mjs`,
  `scripts/verify_devices_fixture_browser.py`.
- Documentation: this report, `docs/ui-completion-checklist.md`,
  `docs/ui-implementation-roadmap.md`.

## Browser verification

No action below requires creating fictional live records. Use only records you
intend to manage; creation/edit/assignment/delete are deliberate user writes.
Automated write acceptance has already used isolated fixtures.

1. Open the website in Chrome at 100% zoom and hard-refresh with **Ctrl+Shift+R**.
   Sign in with your existing account and complete MFA normally.
2. Open **Departments**. Search by name/code/manager, change **Status**, and use
   **Next/Previous** when there are more than 20 results. Clear filters afterward.
3. When you intend to create a real department, choose **Add Department**, enter
   its name and optional fields, then save. Open **Edit**, save a correction, and
   confirm the list reflects it. A duplicate name is rejected.
4. Open **Employees → Add Employee**. Enter a unique Employee ID, optional name,
   configured category and the department, then **Create Employee**. In Employee
   Details choose **Edit Employee**, change the intended field and **Update Employee**.
   Chrome DevTools → Network, filtered to `employees/id/`, should show one PATCH.
5. Return to **Employees**. Search for the ID/name, choose its department, category
   and employment status, and exercise paging if available. Open **View Details**.
6. Open **Devices → Assign** (or **Manage**) on a device you intend to assign.
   Select the department, search/select the employee, review the displayed details,
   check confirmation and save. Verify the four cards, table and Device Details.
7. Refresh the browser and confirm the same relationship remains. An assigned
   employee cannot change departments or become inactive until devices are unassigned.
8. For a department with employees/history, **Delete** opens dependency information
   and leaves confirmation disabled. Do not remove real records merely to test this.
   Only genuinely empty departments can be deleted after explicit confirmation.
9. If you already have a department-scoped account, sign in separately and confirm
   that only its permitted departments/employees/devices are visible. Do not alter
   roles or create an account for this check; isolated authorization tests cover it.

## Remaining boundaries

There is no Phase 1 functional blocker in the tested administration workflows.
Employee telemetry tabs, observation streams and other monitoring modules remain
unavailable until their approved backend/agent capabilities exist. Legacy selector
array reads and department-local client paging remain a scaling follow-up; this
phase adds bounded main directories without breaking existing consumers. Device
global paging, dashboard offline vocabulary and global cache invalidation remain
separate roadmap work. Human screen-reader testing, real multi-user contention
soak and a full responsive/dark-mode/200%-zoom audit are not certified here.

No credentials, MFA, session policy, administrator records or production settings
were changed. No accounts or organization records were created in live tables by
tests. No database reset/seed/migration, agent installation, commit or push occurred.
