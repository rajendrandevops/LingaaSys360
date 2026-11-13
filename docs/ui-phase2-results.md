# Phase 2: Dashboard, Devices, Users and Agent Management UI

Verified October 15-16, 2026 in Windows local development. The approved Phase 2
administration/UI scope is complete. Phase 0/1 behavior is retained. Monitoring
collectors, agent binaries, Windows Service installation and deployment remain
outside this phase. No subsequent module implementation has begun.

## Delivered behavior

### Dashboard and consistent counts

- Dashboard and paged Devices use shared server-side inventory predicates.
  **Offline means every device that is not currently online**, including stale
  and never-connected devices. Stale/never-connected diagnostics overlap Offline;
  the UI states this explicitly. Future-dated and missing heartbeats are handled
  consistently with the existing heartbeat classifier; reads do not rewrite status.
- Unassigned, employee and department totals now come from scoped PostgreSQL
  queries instead of the initial browser snapshot. Department responses include
  authoritative active assignment counts, used in the directory and detail cards.
- Dashboard dates filter stored alert event timestamps and usage start timestamps
  by inclusive UTC calendar days. Inventory/organization counts remain current
  state, never fabricated historical counts. Invalid/reversed ranges are rejected;
  an explicitly bounded range may span at most 366 days.
- Manual refresh and visible-page 30-second refresh update Dashboard/Devices.
  These GET requests do not renew inactivity deadlines or MFA freshness.
  Loading/errors remain explicit; unsupported activity/feed/service metrics remain
  unavailable rather than invented zero-valued success.

### Devices

- Added scoped server search, category/department/employee filters, deterministic
  paging and filtered totals. The four summary cards remain exactly **All Devices,
  Assigned Devices, Online, Offline**. Counts follow search/department/employee
  filters and precede category selection; clearing filters matches Dashboard totals.
- Deep-linked device details fetch the authorized record independently of its
  directory page. Details continue to include stable identity, reported diagnostics,
  version and last heartbeat. The table also shows the reported version.
- Assignment/reassignment/unassignment revalidate page totals and preserve cached
  devices from other pages. Selectors refresh department/employee records from
  their existing APIs. No ordinary assignment rotates agent credentials or moves
  historical records to another department.

### Users

- Added server search, status/role filters, stable paging and total counts for
  ordinary managed accounts. Protected Super Admin accounts stay outside this CRUD.
- Existing create/edit/enable/disable operations now refresh the directory and
  role metadata, guard repeated save/status submissions, and retain current roles
  when the operator does not explicitly change the role selection. A profile edit
  no longer silently drops additional roles from a multi-role account.
- Existing delete, password-reset and factor-management success paths refresh the
  paged directory instead of replacing it with an unbounded full-list response.
  Fixture deletion verifies that filtered totals and empty states update correctly.
- Role-specific password metadata is authoritative; creation fails closed if it is
  unavailable. Password policy itself is unchanged. Required initial password
  change, MFA controls, authorization, audit and security/session invalidation remain.
- Trimmed required fields, null security values and empty role updates have clear
  validation. Authorization remains ahead of role-change validation in the handler.
- Role/permission catalog GET requests no longer initialize or rewrite grants.
  Explicit default-role initialization occurs only in disposable test setup in this
  phase. The existing Windows database was verified read-only to contain five
  non-root role choices; no live role initialization or grant change was needed.

### Agent Management UI

- Added scoped paged enrolled-agent inventory with version, enrollment/connectivity,
  heartbeat timestamp and reported health/service/inventory values. Unknown values
  remain unknown. Reports are identified as heartbeat snapshots, not live SCM queries.
- Exposed existing Super Admin credential revocation and replacement-enrollment
  APIs with explicit consequence confirmations, pending-state protection and the
  existing five-minute fresh-MFA gate. Failures instruct normal reauthentication.
  Replacement tokens remain one-time, identity-bound and private to browser memory;
  they are dismissed on expiry, page exit or operator dismissal.
- Published artifacts show their actual filename. Publication is explicitly not
  certification of signing or Windows Service installation tests.
- Pending enrollment list/revoke APIs, remote SCM controls, updates, uninstall
  authorization, policy delivery and monitoring collectors are explicitly unsupported.
  No new endpoint for these capabilities, installation or agent-binary work was added.

### Visual consistency

Existing branding, navigation, fonts, color tokens and form/dialog patterns remain.
Users and Agent Management tables wrap cells/actions at laptop widths instead of
forcing nowrap rows. Narrow mobile tables retain deliberate local scrolling.
Devices retains its existing eight columns and four-card layout. Login/MFA design
and password-policy behavior were not changed.

## Verification evidence

| Check                   | Result                                                                                                                                                                                                                             |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Full backend suite      | **428 passed**, 14 existing FastAPI/Starlette 422 deprecation warnings                                                                                                                                                             |
| Frontend suite          | **96 passed**, including directory query/mutation contracts and honest agent loading/permission states                                                                                                                             |
| PostgreSQL              | **40 passed**: 39 read-only runtime checks plus extended connection-private TEMP-table integration                                                                                                                                 |
| Chrome isolated E2E     | Passed organization regressions, summary/card count matching, date controls, pagers, off-page details/reload, online-to-offline transition, user create/edit/disable/enable/delete with refreshed totals and scoped manager denial |
| Chrome agent management | Passed reported health/status, credential revoke, rejection of old credential, identity-preserving replacement enrollment and subsequent heartbeat; synthetic device only                                                          |
| Session/security        | Passed MFA fixture login/invalid code, cross-tab restoration/logout, idle/expiry redirects, CSRF/authorization/fresh-MFA regressions; new directory/summary GET polling does not extend idle deadlines                             |
| Responsive              | Chrome checked organization/Users at 1366/1024 px and Devices at 1280/1024/390 px for document overflow; new tables use wrapping laptop layouts                                                                                    |
| Static/build checks     | TypeScript, ESLint, touched-file Prettier, Ruff check/format, production Vite build and git diff whitespace checks passed                                                                                                          |
| Live runtime            | Frontend and health HTTP 200; running OpenAPI includes new directory/date contracts; schema revision remains `9a4e2c7d1b60`                                                                                                        |
| Live restart integrity  | Private read-only fingerprints match for accounts, role membership/grants, departments, employees, assignments and device identities/credential hashes; audit retained; newer authenticated heartbeat received                     |

New backend cases cover heartbeat boundaries/future timestamps/missing data,
cross-module assignment counts, paging/search/limits, latest reported health,
scope/permission denial, UTC date boundaries, unchanged role grants on GET and
invalid user updates. Existing security tests remain in the full run.

All PostgreSQL writes used verified connection-private temporary tables with
`search_path=pg_temp`; every ORM table was checked against `pg_my_temp_schema()`
before calling routes. Separate ORM sessions reloaded committed organization,
assignment and user changes and verified session revocation. The synthetic user
completed the supported required-password-change route before session creation.
No application table was written by the write fixtures. Chrome intercepted every
API request to its private in-memory server and used synthetic credentials/MFA only.
No passwords, codes, tokens, response bodies or browser traces were recorded.

## Files touched in Phase 2

These identify this phase's edits; many already contained earlier uncommitted work.

- Backend: `apps/api/app/domains/devices/directory.py` (new),
  `apps/api/app/domains/devices/router.py`,
  `apps/api/app/domains/monitoring/router.py`,
  `apps/api/app/domains/admin/{router,schemas}.py`,
  `apps/api/app/domains/departments/router.py` (assignment counts only).
- Frontend: `apps/web/src/components/{Dashboard,Devices,AdministrationPage}.tsx`,
  `apps/web/src/components/AgentInventory.tsx` (new),
  `apps/web/src/components/Departments.tsx` (fresh count rendering),
  `apps/web/src/components/operations.css`, `apps/web/src/data/operational.ts`,
  `apps/web/src/lib/api/client.ts`.
- Backend tests: `apps/api/tests/test_phase2_directories.py` (new),
  `conftest.py`, `test_agent_protocol.py`, `test_frontend_ui_contracts.py`,
  `test_browser_sessions.py`,
  `apps/api/tests_windows_postgres/test_organization_persistence.py`.
- Frontend tests: `apps/web/tests/{authentication,settings,account-ux}.test.mjs`.
- Verification scripts: `scripts/verify_devices_fixture_browser.py`,
  `scripts/verify_local_restart_readonly.py` (role-grant fingerprint).
- Documentation: this report, `docs/ui-completion-checklist.md`,
  `docs/ui-implementation-roadmap.md`.

## Browser verification

Website: <http://127.0.0.1:5173/>. Backend health:
<http://127.0.0.1:8000/api/v1/health>. API docs: <http://127.0.0.1:8000/docs>.

1. In Chrome at 100% zoom, press **Ctrl+Shift+R**. Sign in with the existing
   account and complete MFA normally. No credentials need to be sent to chat.
2. Open **Dashboard**, click **Refresh dashboard**, and compare Managed/Online/
   Offline/Unassigned to **Devices** with all search/department/employee filters
   cleared. Offline includes Stale and Never Connected. Employee/Department totals
   should match their unfiltered authorized directories.
3. Set **Records from (UTC)** and **Records through (UTC)** on Dashboard. Only
   stored alert/usage counts change; current inventory counts do not become
   historical estimates. Invalid date order gives an error. Clear both dates.
4. Open **Devices**. Search, choose department/employee and category, and use
   **Next/Previous** when more than 20 results exist. Open a device on a later page
   and refresh; details should still load. Use **Refresh devices** to recheck heartbeat.
5. For an intended real assignment, select **Assign/Manage**, review the employee
   and department, confirm and save. Compare cards/table/details and refresh.
   Automated write acceptance already used private fixtures; no fictional live
   records need to be created to repeat it.
6. Open **Users**. Search and change **Status/Role** filters, use the pager and
   **Refresh users**. For an intended real user only, choose **Create User**, enter
   private initial credentials, select an existing non-root role, review its password
   requirements and MFA requirement, then **Save User**. First sign-in retains the
   required password-change flow. Use **View / Edit**, **Disable/Enable** only when
   you intend to change that account; security changes revoke affected sessions.
7. Open **Agent Management**, search/paginate enrolled agents and click **Refresh
   agents**. Compare version/heartbeat with Device Details. Unknown is valid when
   no field was reported. Credential actions are for intended maintenance, require
   fresh MFA and explain the impact before confirmation; do not revoke a working
   device merely to repeat the already-passed fixture test.
8. Check desktop/laptop widths and keyboard access. Open a second tab, sign out
   through the sidebar account menu, then refresh the second tab to verify login
   is required. Existing idle-timeout behavior can be checked without changing policy.

## Limits and next approval boundary

- No Phase 2 blocker remains for the tested supported workflows. Monitoring feeds,
  collectors, service control, signing/release/VM installation and agent deployment
  are not certified by this UI milestone. Reported health is not a live service probe.
- There is still **no independent absolute session lifetime**: active sessions can
  renew the sliding expiry. Retain the existing recommendation of a configurable
  eight-hour default absolute cap, optionally four hours for privileged roles,
  enforced alongside idle/revocation deadlines. This remains unimplemented and
  requires separate policy approval.
- Legacy array APIs remain for selectors, compatibility hydration and department
  local views; primary Device/User directories are bounded. Full multi-user
  contention/soak, human screen-reader testing and a complete dark-mode/200%-zoom
  audit are not certified here. Lock/unlock UI and role editing remain separate work.
- Other GET initialization issues in Settings/Productivity remain outside this
  approved slice; only role/permission catalog reads were corrected here.
- No live users, passwords, MFA enrollment/recovery codes, roles, organization
  records or device credentials were modified by tests. The existing agent's normal
  heartbeats continued. No reset/seed/migration, Windows service change, deployment,
  production/Kali access, commit or push occurred.

Stop after Phase 2. Subsequent UI modules, role editing and Windows Agent development
require a new approved scope.
