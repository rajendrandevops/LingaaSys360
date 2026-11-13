# Stage 1 — Enterprise architecture and workflows

Implemented and verified on 23 October 2026 (Asia/Calcutta), within existing
frontend/backend contracts. Core navigation and assignment workflows are ready for
user acceptance. Employee-wide history/audit remains partial, as detailed below.
Stage 2, Agent development and live monitoring have not started.

## Audit checklist before implementation

- Retain: all 20 routes, original branding, approved navy/orange design, supported
  organization CRUD, assignment confirmation/history, API scoping, MFA/session
  controls, real PDF/CSV exports and monitoring capability gates.
- Consolidate: Agent Management's per-device operations into contextual endpoint
  security; retain software releases, enrollment and an accurately bounded version
  summary. Do not remove security APIs or legacy deep links.
- Correct navigation: Live View belongs in Monitoring; department and employee
  breadcrumbs; assigned-device search opens Employee 360 with endpoint context;
  unassigned search opens Unassigned inventory. Keep ambiguous results selectable.
- Reuse: authorized directory APIs, EmployeeDetail, DeviceDetailsDrawer,
  DeviceCredentialActions, existing assignment dialog and monitoring workspaces.
- Fix: global search currently uses the older `/search` endpoint (no department,
  stable database device UUID or reported-local-IP matching); Employee 360 has
  passive device rows and placeholder monitoring tabs; Agent inventory duplicates
  device lifecycle operations. Keep existing Settings and Dashboard refinements.
- Backend dependencies: no employee-wide historical assignment/audit endpoint;
  do not present current-device history as all employee history. Version directory
  is paginated, so any version summary must identify its sample boundary.
- Agent dependencies: collection, streaming, update enforcement, maintenance
  authorization and tamper/uninstall protection remain unavailable. No deployment.

Both reference PNGs were visually inspected: their filenames are reversed relative
to their content. No decorative health/tamper claims from the reference will be
implemented as facts. Quick Connect/font-smoothing limitations remain unverified
on a physical display; Windows settings will not be changed.

## Delivered navigation and organization hierarchy

The existing 20 route IDs, permission checks and legacy deep links remain intact.
Only Live View's conceptual group moved:

| Group | Pages |
| --- | --- |
| Overview | Dashboard |
| Organization | Departments, Employees, Devices |
| Monitoring | Live View, Activity, Screenshots, Apps & URLs, USB Events, Attendance, Productivity |
| Governance | Alerts, Policies, Reports |
| Administration | Users, Roles & Permissions, Audit Log, Agent Management, Settings |

My Account remains available through the existing account navigation. No page was
deleted. Dashboard's existing genuine metrics and five-device preview remain.
Settings' existing MFA, Passkey rollout, retention and session controls are unchanged.

Department Workspace retains its manager/status, server counts, Employees and
Devices sections and permission-aware administration. Employee cards already
opened Employee 360; department device cards now open the assigned employee with
the exact endpoint selected, when employee-view permission exists. Device-only
viewers retain inventory access. The workspace does not embed global inventory.

Employee 360 retains its stable user-independent employee UUID and editing flow.
Its navigation is grouped into Overview, Monitoring, Security / Agent and History.
The existing `/agent` tab URL is retained; its label is Security / Agent.
Department breadcrumbs use the loaded employee's department. The existing back
link returns to department employees. Section changes preserve the selected device
and department query parameters; bookmarks and refresh retain that context.

Overview shows the actual assigned devices, operating system, connection and
reported version. Selecting an endpoint controls the connectivity summary. Device
buttons open the existing Device Details Drawer within Employee 360. Security and
History open the corresponding drawer tab. Opening the drawer performs authorized
reads only. The drawer rejects an endpoint that is no longer assigned to that
employee, including an assignment change between list and detail responses.
Unknown/mismatched bookmarked devices show an error rather than silently selecting
another endpoint for actions.

Existing revocation confirmation, fresh-MFA errors and replacement navigation are
reused. Assignment changes remain in the central Devices workflow, reached by a
clearly named **Manage assignment in Devices** link; a navigation link is not
presented as if it had already unassigned a device. Replacement enrollment still
uses the guarded device-specific Agent Management deep link. Its return link now
preserves an assigned employee/endpoint context for Super Admin.

## Assignment and inventory behavior

No backend assignment rule changed. Newly enrolled devices remain Unassigned
until an authorized administrator explicitly assigns an existing employee.

1. Select the device in inventory and open Assign.
2. Choose an active authorized department.
3. Search its authorized employee list by Employee ID, **EC number** or name.
   EC number was missing from the previous frontend matching fields; it is now
   included using the existing API property.
4. Select the verified employee and review their details/department.
5. Confirm, then submit through the existing POST/PUT assignment contract.
6. Inventory refreshes; a successful save offers **Open assigned Employee 360**
   carrying stable employee, department and device identities.

Existing membership/status checks, in-flight submission lock, reassignment,
unassignment and historical assignment preservation remain. A missing employee
can be created separately through Employees when authorized; searching never
creates an employee. No automatic IP/hostname/Windows-user assignment was added.
Server-observed IP and agent-reported local addresses remain distinct in device
details. The inventory continues to show stable identity, OS, heartbeat and status.

## Global search contract and routing

The old `/search` request did not provide the required department, stable database
device UUID and reported-local-IP coverage. The frontend now composes existing
authorized **GET** directory requests, only for permissions the user holds:

| Existing API | Results used | Destination |
| --- | --- | --- |
| `/employees/directory?q=…&status=all&page=1&page_size=20` | Employee ID/EC/name and department | Employee 360 |
| `/devices/directory?q=…&view=All+Devices&page=1&page_size=20` | Hostname, agent identity, stable UUID, observed/reported IP and assignment | Assigned: Employee 360 with `device=`; unassigned: Devices with `status=unassigned&device=` |
| `/departments/directory?q=…&status=all&page=1&page_size=20` | Authorized department match | Department Workspace → Employees |

The API's returned `employee_id`/`department_id`, never an IP guess, determines
ownership. A device-only viewer keeps the authorized Devices destination. All
matches remain selectable; neither a single result nor an IP automatically triggers
a redirect. Loopback queries explicitly warn that the address is not a reliable
endpoint identity. Results include record kind and identity to distinguish similar
names. Search is debounced, bounded to 120 characters, and ignores stale responses.

Each source returns at most its first 20 matches. Truncation is disclosed and users
can refine the query or use the full directory. Failed sources show a safe error;
they do not produce fake records or silently claim a complete search. A succeeding
query clears the error. Empty results disclose no unauthorized identities.

Screenshot review found that the inherited popup could remain open after route
navigation and shrink with the mobile search control. It now closes on hash
navigation or when focus leaves the search group, while keyboard focus can still
move into result links. A scroll limit keeps long result lists usable.

## Agent Management and supported security

The default page now prioritizes Windows Agent Releases and Enrollment & Credentials,
followed by a concise reported-version sample and one deployment-limitations
disclosure. It no longer displays the duplicate per-device management table or
replacement buttons in its primary view. The refresh button uses shared styling.

Version counts explicitly state **sample N of total**, using the existing paginated
directory. They are not represented as fleet-wide update compliance, live service
health or proof of a successful deployment. An unpublished installer stays disabled.

The existing `#/agent-management?device=<UUID>` path retains the selected-device
replacement workflow, normal backend authorization, confirmation and one-time
token handling. No credential semantics changed:

- Revoke Token revokes the active agent credential; it is not uninstall.
- Authorize replacement creates replacement enrollment for that endpoint; it does
  not install software or start the endpoint service.
- Pending enrollment listing/revocation, maintenance authorization, protected
  uninstall and tamper enforcement remain unavailable.

No common master code, fake uninstall token, health score or protection status was
introduced. Future maintenance grants still require device binding, short expiry,
single use/rotation, permission and fresh-MFA authorization, audit and verified
endpoint consumption. Backend design and endpoint enforcement need separate work.

## Monitoring and historical-data boundaries

Employee Activity continues to use its existing scoped timeline. Other supported
monitoring sections link to their existing workspaces with employee/device filters,
preserving feature gates and consent. A visit does not activate collection. The
overview no longer claims there is no data merely because it has not queried a
monitoring API. Availability is checked in the relevant module.

History shows the authorized assignment history of currently assigned endpoints.
**Employee-wide former-device history and relevant employee audit-event lookup are
not implemented:** no corresponding supported employee-scoped API is available.
The UI says so rather than querying a broad audit feed. Employee-filtered alerts
are likewise unavailable in Employee 360; the existing global Alerts page remains.

Real stored-data, manual-attendance, private screenshot and consent-session
foundations remain distinct from endpoint collection. Agent streaming, screenshot
capture, employee activity collection, update rollout and tamper/uninstall
protection are not delivered by this stage.

## Exact changed files

Compared with the recorded Stage 1 baseline, these 18 files changed:

1. `apps/web/src/App.tsx` — permission-aware global search.
2. `apps/web/src/navigation.ts` — Monitoring group and Agent description.
3. `apps/web/src/lib/routes.ts` — selected endpoint preserved in employee URLs;
   permissions for new History/Productivity sections.
4. `apps/web/src/lib/workspace-navigation.ts` — pure assignment-based destinations
   and loopback query classification.
5. `apps/web/src/components/GlobalSearch.tsx` — directory-backed result selection,
   partial errors, bounded results, dismissal and context routing.
6. `apps/web/src/components/EmployeeDetail.tsx` — grouped workspace, selection,
   breadcrumbs, drawer/security/history integration and honest monitoring links.
7. `apps/web/src/components/DeviceDetailsDrawer.tsx` — initial section,
   employee-membership guard and contextual assignment/employee links.
8. `apps/web/src/components/Devices.tsx` — EC matching and post-save Employee 360 link.
9. `apps/web/src/components/Departments.tsx` — assigned-device employee navigation.
10. `apps/web/src/components/AgentInventory.tsx` — bounded version summary by default;
    targeted legacy replacement retained.
11. `apps/web/src/components/AdministrationPage.tsx` — software-first composition.
12. `apps/web/src/enterprise.css` — breadcrumbs, section groups, endpoint selection
    and search result scrolling using existing tokens.
13. `apps/web/tests/workspace-navigation.test.mjs` — six routing/permission regressions.
14. `apps/web/tests/employee-profile.test.mjs` — existing component-test dependency
    boundary updated for the reused drawer; browser tests exercise the real drawer.
15. `apps/web/tests/settings.test.mjs` — version-summary and retained limitation checks.
16. `apps/web/tests/verify_premium_integration.py` — updated assignment label and
    default Agent presentation assertions; existing isolation guard retained.
17. `apps/web/tests/verify_stage1.py` — actual API workflow, context, search and visual
    checks, plus existing-suite orchestration.
18. `apps/web/STAGE_1_ENTERPRISE_ARCHITECTURE_RESULTS.md` — this report.

Baseline and final manifest: `apps/web/dist/stage1/baseline.json` and
`apps/web/dist/stage1/changed-files.json`. Hash comparison found **no changes outside
apps/web and no removed baseline files**. Pre-existing Git changes remain intact.
Builds/logs/screenshots are local ignored artifacts, not extra source changes.

## Verification and evidence

All evidence below is under `apps/web/dist/stage1/`. The tested production build is
`apps/web/dist/stage1-build/`. Actual-API tests use the inherited engine guard that
rejects all connections except disposable SQLite `:memory:`. Synthetic suites
intercept API traffic rather than forwarding it. No live credentials or live
PostgreSQL writes were used; no PostgreSQL migrations were run.

| Check | Result | Evidence |
| --- | --- | --- |
| Full frontend regression | 134 passed; 0 failed/skipped | `frontend.txt` |
| TypeScript | Passed; also executed by final build | `build.txt` |
| ESLint | Passed | `lint.txt` |
| Prettier frontend source/tests | Passed | `prettier.txt` |
| Production build | Passed | `build.txt` |
| Verifier Ruff lint/format | Passed | Command output; two verifier files |
| Actual-API Chrome workflows | **21 groups passed; all 20 routes at 1366/1024/390px; no document overflow or runtime errors** | `routes/results.json`, `routes.txt` |
| Monitoring states and permissions | 15 groups passed; no unmocked API requests | `monitoring/results.json` |
| Security presentation/workflows | 11 checks passed, 4 captures | `security/results.json` |
| Login/MFA routing | 8 groups passed | `routing/results.json` |
| Genuine PDF/CSV | 8 groups passed | `pdf/results.json` |
| Rendering/keyboard/reduced motion | 6 checks passed at DPR 1 and 1.25, 100% zoom | `quality/results.json` |

The actual API suite covers create/edit Department and Employee (one employee
PATCH), explicit assignment, persistence after reload, unchanged credential
heartbeat acceptance, reassignment/unassignment/history, contextual revocation and
fresh-MFA error behavior. Stage 1 adds employee/department/assigned/unassigned
search, stable UUID/local IP, ambiguous and loopback matches, EC assignment,
membership-race rejection, denied search sources, History and Security drawer
entry, contextual return links and default Agent simplification. Those writes and
agent-protocol messages exist only inside disposable fixtures, never a running
Windows Agent or live database.

Intermediate failures were retained and investigated: component tests needed the
new drawer dependency boundary; old Agent assertions described the removed default
table; browser assertions needed the control's actual accessible name and disabled
monitoring heading. A notification-dismissal selector was corrected after its
target list changed during clicking. Screenshot-driven search dismissal and native
refresh-button styling were application fixes. The sandbox initially prevented
esbuild from resolving Vite configuration; the authorized local build subsequently
passed. Windows static-server connection-aborted messages during navigation did
not fail the successful Security/routing/quality suites; their result files record
the assertions separately.

Final route verification was rerun after the last application change. The test
waits for modal closure before entering a subsequent search, and all 21 groups
passed on that final build. No test was removed to hide an application failure.
Existing Security, routing, PDF/CSV and monitoring suites passed in this stage;
they were not needlessly repeated for the final scoped search/summary styling fix.

### Genuine screenshots

Paths relative to `apps/web/dist/stage1/`:

- `routes/employee-overview-1366.png`, `routes/employee-overview-1024.png`,
  `routes/employee-overview-390.png`
- `routes/employee-security-1366.png`, `routes/employee-security-1024.png`,
  `routes/employee-security-390.png`
- `routes/agent-lifecycle-1366.png`, `routes/agent-lifecycle-1024.png`,
  `routes/agent-lifecycle-390.png`
- `routes/ambiguous-192.0.2.87.png`, `routes/ambiguous-127.0.0.1.png`
- `routes/context-security-{1366,1024,390}.png`
- `routes/{route}-{1366,1024,390}.png` for all 20 registry routes
- `security/security-{1366,1024,390}.png`
- `quality/login-{1366,1024,390}-dpr-{1,1.25}.png`
- Monitoring fixture captures in `monitoring/`; exact assertions in its results file.

Employee/Agent desktop and mobile screenshots were opened and visually inspected.
They display isolated fixture records, not real employees. Full-page capture of a
fixed Sidebar shows it at viewport height. Missing timezone-qualified fixture
timestamps remain `—`/unavailable; the formatter does not invent a timezone for
SQLite's naive values.

## Remaining issues and acceptance

- **Backend-dependent / partial:** employee-wide historic assignment/audit lookup,
  employee-filtered Alerts and full fleet version aggregate/update compliance.
  Current-device history and a disclosed version sample are available. These
  broader capabilities are not claimed complete.
- **Agent-dependent:** live collection/streaming, remote service management,
  signed release readiness, automatic update rollout, maintenance and tamper/
  uninstall enforcement. No Agent was installed, started or changed.
- **Visual acceptance:** user review of hierarchy, density and contextual actions
  remains required; Stage 2 is not authorized by this report.
- **Remote rendering:** the current read-only Windows API query reports remote
  session true, font smoothing false and system DPI 96. Chrome metrics show loaded
  system fonts, zoom 1, no heading transform/filter and no page overflow. Raw PNG
  glyph edges remain rough. Quick Connect compression/scaling and physical-display
  differences require a same-size local-display comparison. No Windows, Chrome or
  Quick Connect settings were changed and clarity is not declared fully fixed.

The core supported workflow can be reviewed now. Full historical employee analytics
and endpoint security remain partial/foundation-only; passing UI tests is not proof
of live monitoring or Agent production readiness.

### Browser acceptance steps (no test writes required)

1. In the existing signed-in frontend, use Ctrl+0 and Ctrl+Shift+R. Confirm Live View
   is under Monitoring and all previous pages remain accessible.
2. Open Departments → a department → Employees → an employee. Check breadcrumb
   return, identity, status and assigned endpoint. Department Devices should open
   the same employee with that endpoint selected.
3. Search an assigned hostname/ID or known IP: explicitly select its Device result;
   Employee 360 should open. Search an unassigned endpoint: Devices → Unassigned
   should open its drawer. Shared-IP searches must offer choices.
4. In Employee 360, inspect Overview, Security / Agent and History. Open endpoint
   security and cancel any revocation confirmation. Do not generate credentials or
   modify assignments merely for visual acceptance.
5. Inspect Agent Management: software releases/enrollment and version sample should
   replace the default per-device action table. An unpublished installer remains
   unavailable. Legacy targeted replacement remains authorized and contextual.
6. Open employee monitoring links: employee/device context must be preserved and
   disabled capabilities must remain disabled. No monitoring starts on navigation.
7. Review 1366, 1024 and 390px layouts, keyboard focus and result selection. Tables
   may scroll internally; the document should not. Compare PNGs at native size to
   the Quick Connect display without changing Windows settings automatically.

No backend, account, credentials, MFA policy, deployment configuration, monitoring
gate or Windows configuration was changed. No commit/push/reset/restore/clean was
performed. Stop after this stage and await user acceptance.
