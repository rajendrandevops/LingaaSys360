# Stage 2 - Employee 360, device security and agent management

Verification date: 24 October 2026 (Asia/Calcutta). Frontend-only continuation of
Stage 1. No live database, account, credential, MFA policy, monitoring gate, backend,
Windows setting or Agent installation changed. No commit, push, reset, restore or
clean. Existing uncommitted work is preserved.

## Initial findings and architecture reused

Stage 1 already supplied department-first assignment, employee/EC lookup, scoped
global directory search, assigned/unassigned deep links, multi-device selection,
Employee 360 navigation, DeviceDetailsDrawer and DeviceCredentialActions. These
were retained. The Security / Agent tab still repeated an eight-column device
inventory rather than presenting a selected endpoint. Agent Management still
presented the generic enrollment panel at equal prominence with releases.

Read-only contract inspection covered device/employee detail, enrollment,
revocation, the published-artifact catalog and existing security design reports.
No new API route or backend contract was invented.

| Capability / existing contract                                                 | Supported behavior and limits                                                                                        | Stage 2 classification                                           |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| `GET /employees/id/{id}` and `/employees/id/{id}/devices`                      | Employee and currently assigned endpoints; existing permission/department scope                                      | Reused                                                           |
| `GET /devices/{id}`                                                            | Stable device UUID, agent-reported device UID, assignment, enrollment, heartbeat, diagnostics and assignment history | Contextual UI implemented                                        |
| `POST /devices/{id}/agent-credential/revoke`                                   | Super Admin, existing recent-MFA guard, audited credential invalidation; no uninstall                                | Existing confirmed workflow reused                               |
| `POST /agent-enrollments` without replacement ID                               | Generic one-time short-lived token; no employee/pending-device binding; separate assignment                          | Supported administrative workflow retained                       |
| `POST /agent-enrollments` with `replacement_device_id`                         | Super Admin and recent MFA; bound replacement for existing device; rotates on authorized consumption                 | Existing targeted recovery workflow retained                     |
| Separate credential-validity/revocation timestamp API                          | Not exposed; enrollment status is not definitive credential validity                                                 | UI discloses limitation                                          |
| Employee-bound enrollment                                                      | No server binding contract                                                                                           | Disabled contextual action; backend-dependent                    |
| Uninstall authorization/tamper enforcement                                     | No issuance/redemption API or verified endpoint enforcement                                                          | Unavailable; not implemented                                     |
| `GET /devices/directory`                                                       | Paginated reported-version sample, not a complete fleet aggregate                                                    | Existing bounded summary retained                                |
| `GET /agent-artifacts`, `GET /agent-artifacts/{id}/download`                   | Genuine current published catalog, file hash and download; no signing attestation or release audit history           | Current catalog reused and all supported architectures displayed |
| Release history, verified Windows compatibility, remote service/update control | Not provided by current contracts                                                                                    | Explicit unavailable states                                      |
| Employee-wide former-device/audit history                                      | No employee-wide history endpoint                                                                                    | Stage 1 limitation retained                                      |

Paths above are relative to `/api/v1`. Existing authentication, CSRF, server RBAC,
department scope, five-minute recent-MFA requirement and audit writes are unchanged.
Read actions do not generate credentials or activate monitoring.

## Employee 360 changes

Security / Agent now presents one endpoint at a time with a named selected-endpoint
summary, security actions, contextual enrollment guidance and a separate Tamper
Protection / Uninstall Authorization section. UUID, device UID, employee code,
department, OS/version, enrollment, last heartbeat, connection and reported service
come from authorized API responses; missing observations remain unknown/unreported.
The agent identity label explicitly identifies the device UID, not a secret or a
newly invented installation identity.

Before exposing credential actions, the component checks that returned device UUID
and assigned employee UUID match the requested context. Stale responses are ignored.
Changing endpoints remounts the component, clearing prior state. Existing drawer
membership verification performs another check. Loading, read failure/retry, no
endpoint and permission-denied states are distinct.

View Agent Details and View Enrollment Status open the existing drawer. Manage
Agent Credential uses its confirmation, busy/error handling, server authorization
and auditing. Revocation refreshes Employee 360 and announces success. Only Super
Admin sees credential mutation controls, including in the shared drawer; ordinary
roles with `devices:edit` can no longer see a control the server would reject.
Authorize Replacement retains the supported device-specific administrative deep
link rather than adding another raw-token implementation inside the employee page.

View Credential Revocation Status explains the API limitation: `needs_attention`
is not evidence of a dedicated revocation timestamp or credential-validity result.
Revocation is explicitly separate from uninstall authorization. No uninstall code
is generated, stored or displayed.

## Enrollment and Agent Management

The employee-bound Generate Enrollment Token action stays disabled with its exact
reason. Authorized users can open generic enrollment administration, clearly
identified as unbound to employee/department/pending endpoint. Newly enrolled devices
remain Unassigned; Department -> employee/EC search -> confirmation remains the only
supported assignment workflow. No employee is created by assignment.

Agent Management emphasizes releases, reported versions and deployment readiness.
Generic enrollment and operational recovery are in an initially collapsed,
clearly labeled administrative disclosure. `?workflow=enrollment` opens it from
Employee 360; legacy `?device=<UUID>` retains targeted recovery. The default page
has no per-device revocation/replacement table. Targeted lookup now requires an
exact returned UUID, never a fuzzy directory match.

Published Windows artifacts of both supported architectures are shown, with real
publication time, SHA-256 and existing download. Release loading/read errors are
distinguished from an empty catalog. Empty data says Windows Agent Build Not
Published. Publication/hash does not certify signing, installation tests or supported
Windows versions. Release History explicitly says its API is unavailable.

Token values remain transient React state; never browser storage. Context changes
clear displayed tokens, and responses arriving after navigation do not populate a
different context. Existing expiry and dismiss behavior remains. No screenshot or
report intentionally contains a token value. No installer was downloaded or run.

## Navigation, UI and accessibility

Stage 1 search destinations, ambiguous-IP selectable results, department breadcrumbs,
all 20 route IDs and legacy links remain. Employee sections preserve device query
parameters. Devices still handles inventory, assignment, reassignment and unassignment;
monitoring navigation keeps existing permissions, feature gates and consent.

The new workspace reuses premium navy/orange cards, definition lists and buttons;
only small layout/wrapping rules were added. Native buttons, selects, details and
existing modal focus/Escape handling are retained. Disabled unsupported actions
reference their explanations with `aria-describedby`. No Login/MFA, sidebar,
Dashboard or brand redesign.

Quick Connect text sharpness remains awaiting user acceptance. Previously recorded
remote-session font smoothing was disabled; this stage neither changed Windows
settings nor verified a physical display. Browser captures cannot establish remote
transport rendering quality.

## Backend and Windows Agent dependencies (not started)

- Employee/pending-device enrollment binding needs a server contract, authorization,
  scope enforcement, replay/expiry rules and tests before the UI may claim binding.
- Uninstall grants need cryptographically random high-entropy endpoint/installation-
  bound codes, server-side protected verification, short expiry, single use, atomic
  redemption and regeneration invalidation, rate limits and audited issuance,
  regeneration, expiry and redemption. Require Super Admin/recent MFA and never
  include raw codes in audit logs. No universal reusable code or local fake token.
- Windows uninstall enforcement needs a separately approved, visible installer and
  protected service design, secure local storage, reliable online/offline policy,
  recovery safeguards and adversarial/VM testing. Credential revocation is not a
  substitute. No endpoint uninstall console or bypass was built.
- Release publication/signature validation, release audit history, fleet aggregates,
  remote updating/service control and employee-wide historical audit need separate
  work. Monitoring collection/streaming and tamper protection are not operational.

## Final verification and evidence

**Implemented and verified:** selected-endpoint workspace, guarded drawer actions,
permission-aware controls, existing replacement recovery, generic enrollment
navigation, release/error/empty states, bounded version summary, existing search,
assignment and deep links. **UI prepared but backend-dependent:** employee-bound
enrollment and the uninstall-authorization capability section. **Unsupported /
blocked:** actual tamper protection, protected removal, dedicated revocation history,
release audit/signing verification and complete employee history. **Not started:**
backend/Agent implementation, deployment, monitoring activation and Stage 3.

| Executed check                                                     | Final confirmed result                                                                        | Saved evidence under `apps/web/dist/stage2/`    |
| ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| Full frontend regression (`node --test apps/web/tests/*.test.mjs`) | 137 passed, 0 failed, 0 skipped/cancelled/todo                                                | `frontend.txt`                                  |
| TypeScript                                                         | Passed, included in final production build                                                    | `build.txt`                                     |
| ESLint                                                             | Passed                                                                                        | `lint.txt`                                      |
| Prettier, source/tests/package and this report                     | Passed                                                                                        | `prettier-code.txt`                             |
| Production build                                                   | Passed; output `apps/web/dist/stage2-build/`                                                  | `build.txt`                                     |
| Real FastAPI/in-memory database Chrome integration                 | 24 groups passed; all 20 registry routes at 1366/1024/390; no runtime errors or page overflow | `routes/results.json`, `routes-run.txt`         |
| Focused final release/error integration                            | 4 checks passed; final catalog/error handling and layout at all three widths                  | `releases/results.json`, `releases-run.txt`     |
| Security/MFA UI fixtures                                           | 11 checks, 0 errors                                                                           | `security/results.json`, `security-run.txt`     |
| Login/MFA Dashboard routing                                        | 8 groups, 0 errors                                                                            | `routing/results.json`, `routing-run.txt`       |
| Existing genuine PDF/CSV flow                                      | 8 groups, 0 errors                                                                            | `pdf/results.json`, `pdf-run.txt`               |
| Monitoring feature/consent fixtures                                | 15 groups; 0 runtime errors, 0 unmocked API requests                                          | `monitoring/results.json`, `monitoring-run.txt` |
| Rendering/keyboard/reduced motion                                  | 6 checks; 100% zoom, DPR 1 and 1.25                                                           | `quality/results.json`, `quality-run.txt`       |

The route suite uses the existing normal bootstrap/password/MFA backend fixture and
actual API responses, with an engine guard rejecting every connection except SQLite
`:memory:`. Selected failure/permission cases use explicit synthetic responses. The
monitoring suite simulates capability states only in isolated fixtures; live feature
flags remain unchanged. Unit tests include three new fail-closed initial-render and
unsupported-enrollment checks. Backend files were inspected only; no live PostgreSQL
or separate full backend suite was run in this frontend-only stage.

Browser checks include multi-endpoint selection/reload, second-endpoint-only
revocation, old-credential rejection, recent-MFA error presentation, normal replacement
issuance/dismissal without storage or raw-value capture, read-only roles, mismatch
handling, assignment/reassignment/unassignment history, EC search, ambiguous IP,
legacy deep links, and closed disclosure/default-view behavior. Final release checks
cover empty catalog, 503 versus empty, x64/arm64 catalog and enrollment 403 preserving
a valid catalog. The final catalog-error isolation change was verified by these four
focused checks after the 24-group route sweep; unaffected flows were not rerun again.

Intermediate issues were resolved and checks rerun: a test expected the drawer to
remain after Employee 360's refresh (now asserts the refreshed panel and success
notification); new test's missing Node URL import; positional My Account test mocks
needed the new loading-state index after adding independent artifact error state.
No application account/security behavior changed. Windows PowerShell blocks `npm.ps1`,
so commands used `npm.cmd`; esbuild needed approved execution outside the sandbox to
resolve Vite configuration. No execution policy was changed.

**Remaining formatting caveat:** the broader `prettier --check apps/web` reports
pre-existing formatting differences in `BATCH_1_ENTERPRISE_UI_UX_RESULTS.md` and
`STAGE_1_ENTERPRISE_ARCHITECTURE_RESULTS.md`. Both historical reports were preserved;
all current source/tests and the Stage 2 report pass. There are no remaining failing
application tests. Some local static-server logs contain Windows connection-aborted
messages during browser navigation; final suite exit codes and results are passing.

## Screenshot evidence

129 real Chrome PNG captures were saved and their PNG signatures checked. All paths
below are project-relative; exact individual paths are listed in
`apps/web/dist/stage2/screenshot-manifest.json`.

- `apps/web/dist/stage2/routes/security-workspace-1366.png`
- `apps/web/dist/stage2/routes/security-workspace-1024.png`
- `apps/web/dist/stage2/routes/security-workspace-390.png`
- `apps/web/dist/stage2/routes/employee-security-{1366,1024,390}.png` (confirmation)
- `apps/web/dist/stage2/routes/employee-overview-{1366,1024,390}.png`
- `apps/web/dist/stage2/routes/{route}-{1366,1024,390}.png` (all 20 route IDs)
- `apps/web/dist/stage2/routes/ambiguous-192.0.2.87.png`
- `apps/web/dist/stage2/routes/ambiguous-127.0.0.1.png`
- `apps/web/dist/stage2/releases/agent-management-1366.png`
- `apps/web/dist/stage2/releases/agent-management-1024.png`
- `apps/web/dist/stage2/releases/agent-management-390.png`
- `apps/web/dist/stage2/security/`, `routing/`, `monitoring/`, `pdf/`, `quality/`
  beneath the same evidence root contain the supporting workflow captures.

Employee Security and Agent Management desktop/mobile captures were opened and
visually inspected. The prior two-column catalog/collapsed-recovery layout left an
unused half-column; a single-column layout removes that gap. UUIDs, buttons and
cards wrap without page overflow. Keyboard focus indicators are retained. The
fixture database returns some timezone-naive heartbeat values; the shared formatter
correctly refuses to invent an IST instant and the new panel says Timestamp
unavailable. A timezone-qualified server timestamp is required to display its time.
This stage did not query the live heartbeat or change timestamp/security contracts.

## Exact Stage 2 modified files

Compared with the saved pre-edit SHA-256 baseline (not the repository's older HEAD):

- `apps/web/STAGE_2_EMPLOYEE_DEVICE_SECURITY_RESULTS.md`
- `apps/web/src/components/AdministrationPage.tsx`
- `apps/web/src/components/AgentInventory.tsx`
- `apps/web/src/components/DeviceDetailsDrawer.tsx`
- `apps/web/src/components/EmployeeDetail.tsx`
- `apps/web/src/components/EmployeeEndpointSecurity.tsx`
- `apps/web/src/enterprise.css`
- `apps/web/tests/account-ux.test.mjs`
- `apps/web/tests/employee-profile.test.mjs`
- `apps/web/tests/endpoint-security.test.mjs`
- `apps/web/tests/verify_stage2.py`

No files outside `apps/web/**` changed during Stage 2 and no baseline files were
removed. Earlier backend/Agent/document changes in Git status predate this task and
were preserved. `apps/web/dist/stage2/baseline.json` and `changed-files.json` retain
the scope evidence; generated test/build artifacts remain under `apps/web/dist/`.

## User acceptance checklist

1. At 100% Chrome zoom, hard-refresh and open Departments -> department -> employee
   -> Security / Agent. Confirm employee identity, department and selected endpoint.
2. If the employee has multiple endpoints, switch the selector and refresh. Check
   that endpoint UUID, hostname and contextual action destinations match each time.
3. Open View Agent Details / View Enrollment Status, inspect and close with Escape.
   Inspect credential confirmation only if authorized; cancel without revoking any
   live credential during visual acceptance.
4. Inspect the revocation-status explanation and disabled uninstall/enrollment
   actions. Generic enrollment must state that assignment happens separately.
5. Open Agent Management. Check current release/empty state, bounded version sample,
   collapsed administrative enrollment/recovery and unavailable release history.
   Do not issue tokens, install software or change live assignments for acceptance.
6. Check assigned/unassigned global search and department return navigation.
7. Review desktop, laptop and mobile readability through the actual Quick Connect
   session. Physical-display text comparison remains pending.

Stop after Stage 2 for visual approval. Stage 3 is not started.
