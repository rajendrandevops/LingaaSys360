# Windows Devices refinement and session validation

Validated October 15, 2026, in Windows local development. Existing account,
device and employee records were not used for write demonstrations. No production,
Kali, PostgreSQL service, authentication policy or agent credential changes were
made. No migration is required and nothing was committed or pushed.

## Phase results

The local launcher was restarted after validation. Backend health, frontend and
frontend health proxy returned HTTP 200; the running API's OpenAPI includes the
new department query parameter. A final read-only check still found 0 departments,
0 employees and 1 device in the Windows database.

| Phase                  | Files changed                                                                                         | Result and evidence                                                                                                                                                                                                                         | Remaining limitations                                                                                                              |
| ---------------------- | ----------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| 1: Inspect             | None                                                                                                  | Read-only database identity checks passed: 0 departments, 0 employees, 0 linked employees, 1 device, 1 active Super Admin. Empty dropdown reflects missing data; old modal depended on a shared cache.                                      | No live employee can be assigned until authorized real departments/employees are created.                                          |
| 2: Dashboard/table     | `Devices.tsx`, `operations.css`, `device-dashboard.ts`, `operational.ts`, `device-dashboard.test.mjs` | Four cards/tabs, eight table columns, responsive widths, truncation/tooltips, retained detail fields. TypeScript, unit and Chrome layout checks passed.                                                                                     | Narrow mobile tables deliberately allow internal horizontal scrolling.                                                             |
| 3: Assignment          | `Devices.tsx`, `operations.css`, API `client.ts`, devices `router.py`                                 | Department-first lookup with explicit loading, empty, permission and error states; searchable employees; actual name/ID/department/status; confirmation; bounded modal scroll; duplicate-submit protection. Scope and browser tests passed. | Designation is absent from the existing employee schema, so it is not invented or displayed.                                       |
| 4: Persistence/details | `Devices.tsx`, `operational.ts`, `test_device_assignment_workflow.py`                                 | Fixture assignment/reassignment/unassignment preserved identity, credential and history. Chrome verified assignment counts and persistence after reload. Backend detail responses include actual department names.                          | Mutations were tested with isolated SQLite fixtures, not the user's PostgreSQL records.                                            |
| 5: Sessions            | No authentication implementation changes                                                              | Existing authentication, browser-session and self-service-profile regression suites passed; Chrome exercised real fixture backend login, MFA recovery verification, logout, restoration and expiry.                                         | No separately configured fixed maximum age from original login exists; activity renews the stored deadline. No policy change made. |
| 6: Verification        | `scripts/verify_devices_fixture_browser.py`, tests above                                              | 436 backend/agent tests and 39 read-only PostgreSQL checks passed; frontend tests, TypeScript, ESLint, Python lint, formatting and production build passed. Real Chrome fixture workflow passed.                                            | Linux disposable-PostgreSQL mutation/concurrency rehearsal was not run; its platform guards remain intact.                         |

Paths in the table are under `apps/web/src/components`, `apps/web/src/lib`,
`apps/web/src/data`, `apps/web/tests`, `apps/api/app/domains/devices` and
`apps/api/tests` as applicable. The full list is below.

## Data and API contracts

- `GET /departments` supplies the user's authorized department scope.
- `GET /employees?department_id=<uuid>` now filters that same authorized
  employee directory by department and rejects out-of-scope lookups. Existing
  unfiltered calls and response fields remain compatible.
- Employee records require a department. The model provides optional display
  name, employee code, category and employment status; it has no designation.
- `POST /devices/{id}/assignment`, `PUT .../assignment` and `DELETE
.../assignment` remain the assignment, reassignment and unassignment APIs.
  The server derives the department from the employee; a browser cannot choose
  an arbitrary department for an employee. Existing RBAC, active-employee and
  department rules, row locks, audit and active-assignment uniqueness remain.
- The modal fetches its own department-filtered directory, cancels stale state
  updates when selections change, and does not fabricate or create employees.
- Device selection for a modal is now independent of route selection. Saving
  from the inventory keeps the table visible; saving from Details updates Details.
  Chrome exposed and verified this workflow correction.
- Department and employee labels now explicitly reference their selects. Chrome
  found that enclosing the selects inside their labels included option text in
  label lookup; explicit associations keep accessible names concise and stable.

## Exact connectivity classification

The four cards summarize the current authorized API result, including active
search/department/employee filters. Counts are computed from real returned records.

- All Devices: every returned record.
- Assigned Devices: a current employee assignment exists.
- Online: the backend reports `online`.
- Offline: every record without a current `online` status, including `stale`,
  `never_connected` and defensive `unknown` mappings.

Therefore Online + Offline equals All Devices. Detailed server states remain
available in Agent Status and Device Details; Offline does not assert that a
never-connected device previously sent a heartbeat. The card explains its grouping.

Backend heartbeat thresholds are unchanged: no receipt means never connected;
age up to the configured threshold is online, up to twice that threshold is
stale, and greater age is offline. Excessively future timestamps are stale.
Boundary tests cover these rules. Connectivity refreshes when inventory is fetched;
this change does not introduce a new heartbeat polling interval.

## Authentication/session coverage

| Behavior                                           | Evidence                                                                                                                                                         |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Valid password, mandatory MFA and session creation | Backend MFA tests; Chrome password + recovery-factor login against fixture FastAPI                                                                               |
| Invalid password and invalid MFA                   | Backend tests and Chrome fixture rejection checks                                                                                                                |
| Inactivity deadline and stored expiry              | Backend clock/deadline tests; Chrome expired only fixture session timestamps and verified login redirects                                                        |
| Fixed maximum age from original login              | Not separately implemented/configured; requires an approved policy change if desired                                                                             |
| Revoked/expired API access                         | Backend session tests; browser restoration after expiry rejected                                                                                                 |
| Automatic login redirect                           | Frontend session tests and Chrome expiry/reload checks                                                                                                           |
| Logout and server-side revocation                  | Backend and Chrome fixture logout checks                                                                                                                         |
| Refresh and multiple tabs                          | Frontend tests; Chrome restored a shared session in a second tab and rejected restoration after logout                                                           |
| Password and username changes revoke sessions      | Backend password/profile tests; frontend profile/re-authentication tests                                                                                         |
| MFA replacement invalidates old evidence           | Existing enrollment/replacement/recovery regressions, including retained authorized current-session behavior                                                     |
| Assignment authorization and department scope      | Existing and new backend scope tests; Chrome anonymous assignment rejected                                                                                       |
| CSRF                                               | Existing cookie mutation and profile tests; unchanged shared authentication dependency                                                                           |
| Credential storage                                 | Pending tokens remain in memory; normal browser requests use HttpOnly session cookies, not persisted bearer tokens. Existing logout/cache protections unchanged. |
| Protected routes after logout                      | Frontend routing tests and Chrome second-tab reload rejection                                                                                                    |

The browser runner imports the existing isolated fixture harness, which disables
dotenv and refuses Engine connections to anything except in-memory SQLite.
Every browser API request is redirected to its private loopback fixture server.
It does not read the protected recovery file or use real administrator credentials.
No screenshots, traces, passwords, MFA codes or tokens are logged. Expected
401/400 fixture rejection status lines are not test failures.

Initial test failures were corrected: fixture department codes collided, the
modal's select labels included option text, table assignment changed the visible
route context, and a Details test needed to distinguish the h1 from the h2.
The final executed checks passed. The backend suite reported seven existing
deprecation warnings; no executed pytest tests were skipped.

## Browser steps with real data

1. Refresh <http://127.0.0.1:5173/#/devices> after signing in normally.
2. Check All Devices, Assigned Devices, Online and Offline, then search/filter.
3. If there are no real departments/employees, use the existing Departments and
   Employees modules to create only authorized real records. None were seeded.
4. Click **Assign** on a device, select **Department**, search by employee name
   or ID, choose **Employee**, review the summary and check confirmation.
5. Click **Assign Device**. Verify the employee, department and Assigned Devices
   count, then open the hostname link to review the stable identity and details.
6. Use **Manage** for reassignment or **Unassign** for the existing confirmation
   workflow. These are real writes; perform them only for intended assignments.

## Changed files for this task

- `apps/web/src/components/Devices.tsx`
- `apps/web/src/components/operations.css`
- `apps/web/src/data/operational.ts`
- `apps/web/src/lib/device-dashboard.ts`
- `apps/web/src/lib/api/client.ts`
- `apps/web/tests/device-dashboard.test.mjs`
- `apps/api/app/domains/devices/router.py`
- `apps/api/tests/test_device_assignment_workflow.py`
- `scripts/verify_devices_fixture_browser.py`
- `docs/windows-devices-refinement-results.md`

Other existing uncommitted work in this checkout was preserved.
