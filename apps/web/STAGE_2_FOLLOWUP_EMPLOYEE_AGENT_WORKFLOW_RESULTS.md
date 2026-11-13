# Stage 2 Follow-up - Employee-centric agent workflow

Verified 24 October 2026 (Asia/Calcutta). This follow-up continues Stages 1 and 2;
changes are limited to `apps/web/**`. No live records, credentials, MFA policy,
monitoring gate, backend, Windows settings or Agent installation changed.

## What changed

Dashboard no longer mounts the compact Devices component. Removed its five-device
preview, Assign/Manage/Unassign controls, device refresh control, directory summary,
and View all devices navigation. This also removes the second device-directory
request that duplicated inventory data on the Dashboard. The existing real API
summary still supplies Dashboard KPIs and connectivity; date filters, live summary
refresh, truthful activity-unavailable state and authorized navigation remain.
Devices stays in the sidebar as the complete inventory, assignment, reassignment and
unassignment workspace.

Employee 360 - Security / Agent remains the endpoint context. Its employee-bound
Generate Enrollment Token button is disabled with a reason, and the generic-token
redirect from Employee 360 has been removed. The screen retains the selected device,
real endpoint/employee details, API-backed credential controls, endpoint-specific
replacement link, MFA/error handling and the unavailable uninstall state. Multiple
endpoints remain selectable individually. Agent Management retains its generic
enrollment workflow in the labeled administrative section so the existing capability
is not lost; replacement remains device-scoped.

## Contract findings and backend requirements

Inspected existing contracts and implementation read-only:

| Operation                 | Existing contract / enforcement                                                                                                          | Result                                                                         |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| Employee profile          | `GET /api/v1/employees/id/{employee_id}`; requires `employees:view` and department scope                                                 | Employee 360 context                                                           |
| Employee devices          | `GET /api/v1/employees/id/{employee_id}/devices`; requires `employees:view` and department scope                                         | Lists all current devices for the employee                                     |
| Endpoint details          | `GET /api/v1/devices/{device_id}`; requires `devices:view`; department scoping, with separate root check for unassigned endpoints        | Verify UUID and employee association before showing context actions            |
| Generic enrollment        | `POST /api/v1/agent-enrollments`, `agents:configure` and recent MFA; 20-minute one-time token, no employee or department association     | Retained only in Agent Management                                              |
| Replacement enrollment    | Same POST with `replacement_device_id`; additionally Super Admin; consumed only by that existing endpoint and rotates its credential     | Existing contextual recovery deep link retained                                |
| Consume enrollment        | `POST /api/v1/agent-enrollments/consume`; generic token creates an Unassigned endpoint; replacement token must match the existing device | No automatic assignment from generic enrollment                                |
| Credential revocation     | `POST /api/v1/devices/{device_id}/agent-credential/revoke`; Super Admin, recent MFA and audit event                                      | Existing confirmation workflow retained; revocation is not uninstall           |
| Artifact catalog/download | `GET /api/v1/agent-artifacts` and `GET /api/v1/agent-artifacts/{id}/download`                                                            | Current published artifacts only; no rollout history or verified signing state |

The `AgentEnrollment` model currently associates a token with its creator, optional
replacement device, expiry and consumed/revoked state. It has no employee- or
department-binding fields. Therefore the complete employee-context issuance flow is
not supported; labeling generic issuance as employee-bound would be inaccurate.

To support it later, the backend needs a separately authorized issuance request with
an employee UUID and validated department scope; an enrollment record tied to that
employee, department, creator, expiry and one-time state; atomic consumption that
creates the endpoint and assignment together only if the employee remains active and
in the authorized department; replay/expiry/revocation protection; audited issuance
and consumption; and tests for cross-department denial, reassignment races, duplicate
device identity, multiple devices per employee, one-time consumption and failure
rollback. The existing generic route must retain its unassigned behavior. This follow-
up adds no schema or migrations.

No uninstall issuance/redemption endpoint, authorization model or Windows Agent
enforcement exists. Future support needs a device-bound one-time authorization record
with hashed secret, short expiry, active-grant uniqueness/rotation, atomic redemption,
revocation/expiry tracking, Super Admin plus fresh MFA issuance, endpoint-authenticated
redemption and audit events that never contain raw codes. The Windows Agent must
independently enforce removal authorization and define safe offline/recovery behavior.
Credential revocation cannot stand in for that control. No `Generate Uninstall Code`
operation has been enabled.

## Agent Management and data boundaries

Agent Management continues to show the current artifact catalog, reported version
sample and deployment limitations. Generic enrollment remains available in its
collapsed, clearly labeled administrative workflow. It is not presented as bound to
an employee. Release history, installer signing verification, fleet-wide compliance,
remote installation/update/service control and uninstall enforcement remain
unavailable. No fake release, token, health status or monitoring data was added.

Login, TOTP, passkey rollout, MFA, RBAC, department scope, CSRF, audits, PDF/CSV and
monitoring consent/feature gates were not changed. No live API/database writes were
used. The Chrome integration harness forwards to the existing isolated FastAPI
fixture, guarded to SQLite `:memory:` only; test writes are isolated fixtures.

## Verification

Final test and screenshot evidence is stored under `apps/web/dist/followup/`.

| Check                                                                        | Result                                                                                                                                      |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| Full frontend regression                                                     | 137 passed, 0 failed/skipped                                                                                                                |
| TypeScript, ESLint, Prettier (current source/tests/report), production build | Passed                                                                                                                                      |
| Isolated Chrome integration                                                  | 26 groups passed, covering all 20 routes at 1366px, 1024px and 390px                                                                        |
| Dashboard                                                                    | Real summary and connectivity present; no quick-access table, device action, device refresh, or `/devices/directory` request from Dashboard |
| Devices and assignments                                                      | Inventory remains reachable; assignment, reassignment and unassignment fixture workflows passed                                             |
| Employee navigation and endpoint context                                     | Department -> Employee -> Employee 360; endpoint selector, mismatch denial and replacement context passed                                   |
| Enrollment                                                                   | Employee-bound button remains disabled; generic redirect absent; generic enrollment remains available in Agent Management                   |
| Credential security                                                          | Existing recent-MFA denial and confirmed revocation flow passed; no uninstall code can be issued                                            |
| Login/MFA and exports                                                        | Existing 8 routing and 8 PDF/CSV browser checks passed                                                                                      |
| Monitoring                                                                   | Existing 15 isolated monitoring checks passed with gates disabled                                                                           |
| Responsive overflow and screenshots                                          | Three widths passed; screenshot PNG signatures and saved paths verified                                                                     |

Screenshots (all paths are present and the PNG signatures were verified):

- `apps/web/dist/followup/routes/followup-dashboard-1366.png`
- `apps/web/dist/followup/routes/followup-dashboard-1024.png`
- `apps/web/dist/followup/routes/followup-dashboard-390.png`
- `apps/web/dist/followup/routes/followup-employee-agent-1366.png`
- `apps/web/dist/followup/routes/followup-employee-agent-1024.png`
- `apps/web/dist/followup/routes/followup-employee-agent-390.png`
- `apps/web/dist/followup/routes/agent-lifecycle-1366.png`
- `apps/web/dist/followup/routes/agent-lifecycle-1024.png`
- `apps/web/dist/followup/routes/agent-lifecycle-390.png`
- The full **122-image** list is in `apps/web/dist/followup/screenshot-manifest.json`.

## Exact files changed

Files changed across the Stage 2 follow-up (including edits inherited from the
interrupted work):

- `apps/web/src/App.tsx`
- `apps/web/src/components/Dashboard.tsx`
- `apps/web/src/components/EmployeeEndpointSecurity.tsx`
- `apps/web/src/enterprise.css`
- `apps/web/tests/verify_batch1.py`
- `apps/web/tests/verify_stage2.py`
- `apps/web/tests/verify_enterprise_reference.py` (updated the inherited device
  drawer test to start from Devices, since the Dashboard inventory was intentionally
  removed)
- `apps/web/STAGE_2_FOLLOWUP_EMPLOYEE_AGENT_WORKFLOW_RESULTS.md`

The dashboard/enrollment changes, shared styling and earlier verifier updates were
already present in the interrupted work and remain intact. During this continuation,
the dedicated inventory-based drawer verifier was aligned with the new Dashboard
behavior, the report was corrected to list real artifact paths, and the remaining
isolated browser checks were rerun. No files outside `apps/web/**` were modified for
this follow-up.

No existing file was removed. Earlier uncommitted project work remains preserved.
No commit or push was made.

## Acceptance checklist

1. Open Dashboard and confirm KPIs, device connectivity and activity-unavailable
   state remain, with no device table, device buttons or device refresh action.
2. Open Devices and confirm inventory search and authorized assignment still work.
3. Navigate Department -> Employee -> Employee 360 -> Security / Agent and switch
   between endpoints; verify each endpoint's identity and actions follow selection.
4. Confirm the employee-bound token action explains why it is unavailable and has
   no generic enrollment redirect.
5. Open Agent Management and confirm the generic enrollment workflow remains clearly
   generic and separate from endpoint replacement.
6. Inspect credential revocation confirmation without submitting a live operation.
   Confirm uninstall authorization remains unavailable.
7. Review Dashboard, Employee 360 and Agent Management at desktop, tablet and mobile
   sizes in the local browser. Quick Connect text sharpness remains unaccepted.

The employee-bound enrollment and tamper/uninstall features require separate backend
and Windows Agent work. This follow-up is complete and stops for visual acceptance;
no further stage has started.
