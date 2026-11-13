# Stage Completion and End-to-End Workflow Consolidation

**Verification date:** 2026-10-24
**Scope:** Employee 360 enrollment and endpoint security, Agent Management consolidation, Dashboard Quick Access removal, and isolated verification. This report supplements the historical Stage 1, Stage 2, and Stage 2 follow-up reports; it does not replace or rewrite them.

## Outcome

The employee-bound enrollment workflow and the Agent CLI's online, endpoint-authenticated uninstall authorization path are implemented. Agent Management now focuses on release catalog and reported inventory/version visibility, and the Dashboard no longer has the duplicate Device Quick Access panel or its extra directory request. The end-to-end flow is **not fully tamper protected**: the standard MSI/Apps & Features uninstall path and other local administrator service-removal paths do not redeem the authorization. The code and UI explicitly disclose this limitation. Do not describe Agent uninstall as tamper protected or production-ready until every supported uninstall path enforces authorization.

## Existing architecture and contracts

- Device enrollment records are persisted in `agent_enrollments`; enrollment is consumed through the existing Agent protocol and device identity. Employee association and department scope are now persisted with per-token usage bounds.
- Employee 360 uses employee-scoped enrollment endpoints: `GET/POST /employees/id/{employee_id}/agent-enrollments` and `POST /employees/id/{employee_id}/agent-enrollments/{enrollment_id}/revoke`.
- Endpoint removal authorization is endpoint-scoped: `GET/POST /employees/id/{employee_id}/devices/{device_id}/agent-uninstall-authorizations` and `POST .../{authorization_id}/revoke`. The enrolled Agent consumes a code through `POST /agent/uninstall-authorizations/consume` using its device authentication.
- The release catalog and device directory remain the backing sources for Agent Management. Reported version and heartbeat are not treated as live service inspection or update compliance.
- The enrollment and uninstall persistence change is migration `e6b4a92f7c31`, descending from `c7f31a9b2e60`. This migration was exercised only in a disposable PostgreSQL cluster; it was not applied to the existing Windows development database.

## Implemented behavior

### Employee 360 enrollment

- Issuance is scoped to an active, authorized employee and department. The server caps the number of permitted uses to currently available device capacity (maximum five assigned devices), expires tokens after 20 minutes, and revokes the employee's prior active token when issuing a replacement.
- The raw enrollment secret is returned only at issuance and held in component memory for one-time display. The metadata list reports status, expiry, and used/remaining count without recovering a stored secret.
- Consumption checks employee/department binding and use limits, then assigns the newly enrolled device to the bound employee. The backend performs the checks; UI controls are not the enforcement boundary.
- The UI requires the existing agent configuration authorization, shows employee and department context, asks for confirmation, and provides copy/revoke/expiry and failure states. Metadata reads are permission-gated to avoid requesting an unauthorized Agent view.

### Endpoint removal authorization

- A recent-MFA Super Admin issues a five-minute code for one employee-owned endpoint. The database stores a hash, endpoint identity, a snapshot of its credential hash, expiry, and consumed/revoked state. Regeneration invalidates pending grants. The consume route requires the matching device credential, is rate limited, rejects invalid/expired/replayed/wrong-endpoint grants, and records issuance, rejection, consumption, and revocation audit events without logging the code.
- The visible Agent CLI asks for explicit `REMOVE <device-id>` confirmation and reads the authorization code through hidden input. It redeems the code online before removing the service or clearing local identity/credential state. Failed authorization or service removal leaves local enrollment state intact. The code is not accepted as a command-line argument.
- **Enforcement gap:** WiX's ordinary MSI/Apps & Features uninstall and local administrator OS-level service removal do not use this workflow. The MSI path is not authorization-enforced; therefore the feature is not tamper protection. A reviewed installer/bootstrapper enforcement design and Windows VM uninstall tests remain required. No Agent was installed, deployed, or destructively removed in this work.

### Agent Management and Dashboard

- Agent Management no longer issues generic employee enrollment tokens or duplicates endpoint credential/replacement actions. It presents the release catalog, reported version/heartbeat inventory, and release-history/capability limitations. It links assigned devices to Employee 360 and unassigned devices to Devices.
- The release history and signing/update status are labeled unavailable where the backend has no event or verification source. No releases, deployment success, service status, or monitoring outcomes are fabricated.
- Dashboard Device Quick Access and its redundant device-directory fetch are absent. The Devices inventory and its management workflows remain available.

### Navigation, authorization, and compatibility

- Existing deep links and department/employee/device route handling remain in place. The browser fixture verifies Employee 360 endpoint context and the Agent Management/Device routing links. Dashboard and device assignment implementations were not replaced.
- A migration-head guard defect was found: monitoring and WebAuthn code recognized older revisions but rejected the new descendant head, making otherwise migrated endpoints return migration-required errors. The compatible revision allowlist now includes the new head; targeted monitoring and WebAuthn tests and the isolated migration suite cover it.
- Authentication, MFA policy, passkey rollout gates, monitoring feature flags, and live user/device records were not changed.

## Changed files for this consolidation

This list describes task-specific files edited during the consolidation. The workspace already contained many unrelated uncommitted changes from prior approved stages; those are visible in `git status --short` and were preserved.

**Backend and migration**

- `apps/api/app/models/entities.py`
- `apps/api/app/domains/devices/router.py`
- `apps/api/app/domains/devices/schemas.py`
- `apps/api/app/domains/devices/service.py`
- `apps/api/app/domains/monitoring/foundation.py`
- `apps/api/app/domains/auth/webauthn_router.py`
- `apps/api/migrations/versions/e6b4a92f7c31_employee_agent_authorization.py`

**Agent and packaging documentation**

- `apps/agent/src/lingaasys_agent/__main__.py`
- `apps/agent/src/lingaasys_agent/credentials.py`
- `apps/agent/src/lingaasys_agent/state.py`
- `apps/agent/src/lingaasys_agent/uninstall.py`
- `apps/agent/src/lingaasys_agent/windows/service.py`
- `apps/agent/packaging/windows/README.md`

**Frontend**

- `apps/web/src/components/AdministrationPage.tsx`
- `apps/web/src/components/AgentInventory.tsx`
- `apps/web/src/components/EmployeeDetail.tsx`
- `apps/web/src/components/EmployeeEndpointSecurity.tsx`
- `apps/web/src/lib/api/client.ts`

**Tests and browser evidence harness**

- `apps/api/tests/test_employee_agent_security.py` (new)
- `apps/api/tests_windows_postgres/test_phase4b_isolated.py`
- `apps/agent/tests/test_authorized_uninstall.py` (new)
- `apps/agent/tests/test_service_v1.py`
- `apps/web/tests/settings.test.mjs`
- `apps/web/tests/endpoint-security.test.mjs`
- `apps/web/tests/account-ux.test.mjs`
- `apps/web/tests/verify_stage_completion.py` (new)

**Report**

- `docs/stage-completion-and-e2e-workflow-results.md` (new)

## Validation evidence

All write-path tests use synthetic fixtures. The PostgreSQL runner creates a private disposable loopback cluster on a random port, checks the server/database/user identity, removes inherited database environment variables, and stops the cluster. It explicitly avoids the existing local database on port 5432.

| Check                                                                                                                            |                                                                                                                     Result |
| -------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------: |
| `npm test` frontend regression suite                                                                                             |                                                                                                       104 passed, 0 failed |
| `node apps/web/tests/endpoint-security.test.mjs`                                                                                 |                                                                                                         4 passed, 0 failed |
| Frontend TypeScript (`npm run typecheck`)                                                                                        |                                                                                                                     Passed |
| Frontend ESLint (`npm run lint`)                                                                                                 |                                                                                                                     Passed |
| Prettier checks on selected task-edited frontend TS/JS files                                                                     | Passed; `EmployeeDetail.tsx` retained its pre-existing formatting to avoid whole-file churn for the permission-prop change |
| Production Vite build (`vite build --configLoader runner`)                                                                       |                                                                                            Passed; 135 modules transformed |
| Focused API regression set: employee-agent security, Agent protocol, department scope, assignment workflow, WebAuthn, monitoring |                                                                                                        83 passed, 0 failed |
| Full Agent suite (`pytest apps/agent/tests -q`)                                                                                  |                                                                                                        96 passed, 0 failed |
| Guarded isolated PostgreSQL migration/API suite                                                                                  |                                                                                              10 passed, 3 skipped in 9.30s |
| Browser workflow fixture                                                                                                         |               Passed; 34 fixture API calls, no browser errors, 1 synthetic employee-token issue, 1 synthetic removal grant |
| `git diff --check`                                                                                                               |                                                           Passed; Git emitted only existing LF/CRLF normalization warnings |

The three PostgreSQL skips are Phase 4D-only test cases guarded by `PHASE4D_RUN`; this run intentionally exercised the Phase 4B guarded suite. The migration test upgraded through `e6b4a92f7c31`, checked preservation of a synthetic legacy department row and new schema, downgraded, and re-upgraded. No live database migration was run.

## Browser screenshots

Captured by real headless Chrome with isolated API fixtures, not real employee/device data. All nine files exist and have non-zero sizes. The browser check asserted no document-level horizontal overflow at each captured viewport.

- Employee 360 enrollment: [1366px](../apps/web/dist/stage-completion-evidence/employee-agent-enrollment-1366.png), [1024px](../apps/web/dist/stage-completion-evidence/employee-agent-enrollment-1024.png), [390px](../apps/web/dist/stage-completion-evidence/employee-agent-enrollment-390.png)
- Agent Management: [1366px](../apps/web/dist/stage-completion-evidence/agent-management-1366.png), [1024px](../apps/web/dist/stage-completion-evidence/agent-management-1024.png), [390px](../apps/web/dist/stage-completion-evidence/agent-management-390.png)
- Dashboard: [1366px](../apps/web/dist/stage-completion-evidence/dashboard-1366.png), [1024px](../apps/web/dist/stage-completion-evidence/dashboard-1024.png), [390px](../apps/web/dist/stage-completion-evidence/dashboard-390.png)
- Fixture results manifest: `apps/web/dist/stage-completion-evidence/results.json`

The browser suite verified the selected employee/device context, employee token metadata and one-time reveal, endpoint removal grant disclosure and MSI limitation, no generic enrollment action in Agent Management, links to the proper workspace, no Dashboard Device Quick Access, and no extra Dashboard directory fetch. These screenshots do not demonstrate a live API session or a deployed Agent.

## Backup and preserved changes

Before task edits, snapshots were saved outside the repository at:

`C:\Users\Admin\AppData\Local\Temp\LingaaSys360-stage-consolidation-20261024-183845`

The snapshot manifest is `manifest.json` and contains 21 file entries. On final inspection, 20 recorded SHA-256 values match the saved files. The reconstructed `EmployeeDetail.tsx` entry does not match its recorded hash (`de21d76f…` recorded; current snapshot bytes hash to `464aec16…`). The file was reconstructed during the interrupted session from the saved pre-task content and the single intended permission-prop line was re-applied. This hash discrepancy is disclosed rather than represented as verified. No Git cleanup, reset, restore, commit, or push was performed.

## Remaining limitations and dependencies

1. **MSI uninstall authorization:** all-path enforcement is missing. A reviewed WiX/bootstrapper design and non-production Windows VM install/upgrade/uninstall verification are required before calling tamper protection complete.
2. **Windows VM coverage:** this work used Agent unit tests and mocked browser workflows; it did not install or remove a service/MSI on a VM or device.
3. **Live deployment/migration:** migration `e6b4a92f7c31` has not been applied to the existing Windows development database. The migration must be separately approved and backed up before use there.
4. **Release history and signing assurance:** current backend contracts do not provide a full release lifecycle audit trail or attest signing/installation certification. Agent Management says so instead of inferring these results.
5. **Agent health:** service status and health are only displayed when reported; the UI does not query the Windows Service Control Manager remotely.
6. **Stage-wide routes:** the browser screenshots in this report cover the three task-critical surfaces at the requested sizes. Historical Stage 1 route-verification evidence remains in its report; this run did not recapture all 20 routes.

## User acceptance checklist

- In Employee 360 → Security / Agent, confirm the employee and department context is correct before issuing enrollment.
- Confirm the enrollment credential is one-time visible, expires in 20 minutes, shows use counts, and a replacement revokes the previous active credential.
- Confirm the selected endpoint is correct before requesting removal authorization; note the five-minute expiry and explicit MSI/local-administrator enforcement limitation.
- Confirm Agent Management has no generic employee enrollment or duplicate endpoint security actions and reports unavailable lifecycle information truthfully.
- Confirm Dashboard has no Device Quick Access while Devices remains available for inventory and assignment.
- Do not treat the removal authorization as tamper protection or approve broad deployment until MSI/Apps & Features and local-administrator paths are addressed and Windows VM tests pass.

**Disposition:** Backend/API, CLI, UI and isolated-test portions are complete. Overall Stage acceptance remains **conditional** on the explicitly documented MSI authorization gap and Windows VM installer verification. No next stage was started.

---

## Final hardening follow-up — 2026-10-25

This addendum records the requested threat-model, packaging, backup-integrity, and regression review. No MSI/Agent enforcement code was changed in this follow-up: the available environment has no WiX compiler, MSBuild, VirtualBox, VMware runner, QEMU, or identified disposable Windows VM. `msiexec.exe` is present on the development host but was not run. The WMI hypervisor inventory query was denied by the restricted environment, so host virtualization status could not be confirmed. Installing or destructively testing the MSI on this development host would violate the isolated-VM requirement.

### Windows removal threat model

| Scenario                                                  | Current behavior and evidence                                                                                                                                                                                                                                                                                                                                                                                                                                                    | Assurance                                                                                                                                                                                   |
| --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Standard user without administrator privileges            | The package is per-machine under Program Files. Standard Windows elevation and default ACL behavior should prevent an ordinary user from invoking an elevated per-machine uninstall or deleting the service/program files. WiX does not declare a custom service DACL, and this was not tested on a VM.                                                                                                                                                                          | Expected from Windows defaults; not empirically verified here.                                                                                                                              |
| Authorized administrator using the Agent workflow         | The visible `uninstall` command requires elevation, exact `REMOVE <device-id>` confirmation, and a hidden code prompt. The Agent submits the short-lived code over its device-authenticated API connection before stopping/removing the service and clearing local enrollment. Mocked unit tests verify order and fail-closed local-state preservation; API tests verify grant binding/expiry/replay behavior.                                                                   | Unit/API verified; not exercised against a Windows Service or MSI.                                                                                                                          |
| Local administrator using a direct uninstall/removal path | The MSI is a normal per-machine package, registered through the ordinary Windows Installer product entry. `ServiceControl` stops and removes the service during MSI uninstall; `MajorUpgrade` also uses Windows Installer removal. There is no WiX `CustomAction`, Burn `Bundle`, uninstall authorization UI, or `ARPSYSTEMCOMPONENT` hiding the MSI product. A local administrator can also directly control SCM and Program Files. These paths do not redeem the server grant. | Bypass confirmed from package source and documented installer behavior; not executed on the host or a VM. A user-mode Agent cannot resist a fully privileged local administrator by itself. |
| Endpoint offline or authorization server unavailable      | The supported Agent CLI path cannot redeem authorization and fails before service/state/credential removal. Its isolated unit test verifies rejection preserves local state. Because the standard MSI path has no authorization check, offline MSI uninstall remains possible to an administrator.                                                                                                                                                                               | CLI fail-closed behavior unit tested; Windows/offline service behavior not VM tested.                                                                                                       |

The WiX source `apps/agent/packaging/windows/LingaaSys360Agent.wxs` defines a standard per-machine MSI with `ServiceInstall`, `ServiceControl` (`Stop="both"`, `Remove="uninstall"`), and `MajorUpgrade`. No alternate uninstall script or installer helper was found in the Windows packaging directory. The installed Agent CLI is a separate supported service-removal entry point; direct `service remove` is blocked in the CLI, but that check does not constrain SCM or Windows Installer when invoked by an administrator.

**Decision:** A safe end-to-end MSI authorization gate is not implementable and verifiable in this environment. A property-only MSI condition, script custom action, or UI-only prompt would be bypassable or could make silent upgrades/repair fail unpredictably. The next implementation needs a reviewed signed installer/bootstrapper design with a defined online authorization handoff, child-MSI direct-uninstall behavior, transactional failure handling, and repair/upgrade/recovery paths; then it must be built and exercised in a disposable Windows VM. Even then, a local administrator can modify or remove local software unless separate OS/organizational controls enforce the restriction. The product must not promise protection from that administrator.

### `EmployeeDetail.tsx` backup hash investigation

The source was left unchanged during this follow-up. The manifest and byte hashes are:

- Current source `apps/web/src/components/EmployeeDetail.tsx`: `F2462101A7993FB6A75B621829A72D94F306211E9F9B73E0FA762B0859A49E45`
- Snapshot bytes at `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-stage-consolidation-20261024-183845\apps\web\src\components\EmployeeDetail.tsx`: `464AEC162A83DAE176C64B4EF0D5CFC8E97FA0526B1D5D8FF3756C09C0CC6867`
- SHA-256 recorded in `manifest.json` for that snapshot: `de21d76fc94d052f7b45788c3c3d081d68bd26354e87ead113cece35fd580552`

The snapshot file does not match its manifest digest. A content comparison shows the current source has the additional intended `canViewAgentManagement={can('agents:view')}` prop; the saved snapshot lacks that line. The prior session recorded that this snapshot was reconstructed from the current file after removing the inserted prop. Therefore it is a reconstructed pre-prop baseline, not a cryptographically verified original snapshot. The mismatch is genuine and unresolved; neither the snapshot nor source was rewritten to force a match. Recovery options are to keep the current source as authoritative (recommended), or compare it against an independently available IDE Local History/known-good archive before any replacement. Do not restore from Git, because that would discard pre-existing uncommitted Stage work.

The other 20 manifest entries matched their saved file hashes in the prior final inspection. The manifest and snapshot were left untouched.

### Final hardening regression results

Executed on 2026-10-25:

| Check                                                                                                                                |                                                                                                            Result |
| ------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------: |
| All frontend unit suites: `node --test apps/web/tests/*.test.mjs`                                                                    |                                                                                              138 passed, 0 failed |
| Agent suite: `pytest apps/agent/tests -q`                                                                                            |                                                                                               96 passed, 0 failed |
| Focused API security/integration selection (employee enrollment, Agent protocol, department scope, assignment, WebAuthn, monitoring) |                                                                                               83 passed, 0 failed |
| Targeted packaging/removal/service tests: `test_distribution_packaging.py`, `test_authorized_uninstall.py`, `test_service_v1.py`     |                                                                                               29 passed, 0 failed |
| Isolated PostgreSQL migration/API runner                                                                                             |                   10 passed, 3 skipped in 9.76s; random-port disposable database stopped; live port 5432 not used |
| Frontend TypeScript, ESLint, selected Prettier checks                                                                                |                                                                                                            Passed |
| Browser harness formatting (`ruff format --check apps/web/tests/verify_stage_completion.py`)                                         |                                                                                                            Passed |
| Vite production build                                                                                                                |                                                                                   Passed; 135 modules transformed |
| WiX source XML well-formedness and package element inspection                                                                        | Passed; confirms `MajorUpgrade`/service removal and absence of `CustomAction`, `Bundle`, and `ARPSYSTEMCOMPONENT` |
| `git diff --check`                                                                                                                   |                                                                        Passed; only existing line-ending warnings |
| Actual MSI install/uninstall, service ACL privilege matrix, upgrade, repair, offline Windows behavior                                |                                                  Not run; no isolated Windows VM or WiX build toolchain available |

The three PostgreSQL skips remain the Phase 4D-only tests guarded by `PHASE4D_RUN`. No real account, device, employee, or database was modified. The nine browser screenshots were recaptured after the production build cleared `dist`; the synthetic enrollment and uninstall fixture timestamps are now calculated from current UTC so evidence does not become stale after the calendar date changes. These remain UI fixture evidence only; no MSI or Windows privilege test screenshots/logs exist for this follow-up.

### Files changed in this follow-up

- `docs/stage-completion-and-e2e-workflow-results.md` — added this threat-model and validation addendum.
- `apps/web/tests/verify_stage_completion.py` — replaced fixed past-dated synthetic token expirations with current-UTC-relative fixture timestamps after the previous screenshot run became stale on 2026-10-25.

No MSI packaging, Agent, application frontend, backend, database, or credential file was changed in this follow-up. No deployment, commit, or push occurred.

**Updated disposition:** Employee-bound enrollment and the Agent CLI authorization workflow remain verified within unit/API limits. The MSI authorization gap is still open, the Windows privilege matrix remains unverified, and the snapshot hash discrepancy is unresolved. Do not accept or advertise complete uninstall tamper protection. Wait for user acceptance before further work.

---

## Final hardening completion follow-up — 2026-10-25

This follow-up completed the requested final evidence and recovery checks without changing application or installer source. The existing package was inspected again and left unchanged because the environment still lacks WiX and a disposable Windows VM; a safe MSI authorization gate cannot be implemented and validated here by adding an untested WiX condition or custom action.

### Uninstall authorization conclusion

The MSI is per-machine and installs a service, and its existing `MajorUpgrade` and `ServiceControl` declarations permit Windows Installer to stop/remove the service as part of ordinary uninstall or upgrade. The package has no authorization custom action or bootstrapper that redeems the endpoint-bound, short-lived uninstall grant. The application-level Agent CLI flow does require the authorized grant and fails closed in its isolated tests, but it does not mediate direct Windows Installer, Services/SCM, or administrator file operations. A local administrator can remove or alter local software using operating-system privileges; the product must not claim resistance to that administrator without separately managed OS controls.

No MSI was installed or removed on the development host. The inspected host has `msiexec.exe` but no discoverable `wix`, MSBuild, VirtualBox, VMware, or QEMU executable. Hypervisor inventory was denied by environment permissions, and no disposable VM was confirmed. Thus standard-user elevation behavior, service ACLs, direct MSI uninstall, upgrade, repair, rollback, and offline MSI behavior are **not VM verified**. Do not deploy this MSI as uninstall-authorization-enforced. The future implementation needs a reviewed signed installer/bootstrapper design that protects every supported removal/upgrade entry point, followed by a disposable-VM privilege and failure matrix. A property-only MSI condition is not adequate security because callers can set public MSI properties.

### `EmployeeDetail.tsx` backup evidence

A new timestamped backup was created before any report edits, outside the repository:

- Directory: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-final-hardening-20261025-101430`
- Source: `apps/web/src/components/EmployeeDetail.tsx`
- Source SHA-256: `f2462101a7993fb6a75b621829a72d94f306211e9f9b73e0fa762b0859a49e45`
- Backup: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-final-hardening-20261025-101430\EmployeeDetail.tsx`
- Backup SHA-256: `f2462101a7993fb6a75b621829a72d94f306211e9f9b73e0fa762b0859a49e45` (matches source at copy time)
- Supplementary manifest: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-final-hardening-20261025-101430\manifest-supplement.json`

The earlier snapshot and manifest were not modified. The earlier snapshot’s actual digest is `464aec162a83dae176c64b4ef0d5cfc8e97fa0526b1d5d8ff3756c09c0cc6867`, while its original manifest records `de21d76fc94d052f7b45788c3c3d081d68bd26354e87ead113cece35fd580552`. As noted above, that snapshot was described as reconstructed after removing a line and cannot be represented as a verified original. The new backup protects the current source; it does not repair or certify the historical copy.

### Validation disposition and changed files

No source or tests were changed in this final follow-up. The earlier final-hardening regression run recorded in this report remains the current execution evidence: 138 frontend tests, 96 Agent tests, 83 focused API security/integration tests, 29 packaging/uninstall/service tests, and isolated PostgreSQL checks with 10 passed and 3 skipped. The prior run also recorded successful TypeScript, ESLint, selected Prettier, Ruff format, Vite build, WiX XML inspection, and `git diff --check`. These checks were not rerun for this documentation-and-backup-only follow-up. MSI installation, Windows service privilege matrix, and VM upgrade/removal checks remain not run.

Files changed by this follow-up:

- `docs/stage-completion-and-e2e-workflow-results.md` — appended this completion and evidence addendum.
- Outside the repository, the new `EmployeeDetail.tsx` backup and `manifest-supplement.json` listed above.

The prior follow-up changes to `apps/web/tests/verify_stage_completion.py` remain as previously reported. No Agent/MSI source, backend, database, user, credential, or live resource was changed. No deployment, commit, or push occurred.

**Final disposition:** Agent CLI uninstall authorization is covered by unit/API evidence, but MSI uninstall/upgrade authorization is an open security gap and VM installation readiness is unproven. The historical backup mismatch remains unresolved; the current source now has a separate hash-verified backup. Final hardening is **not ready to close for Windows installer deployment** until an installer design closes or explicitly scopes the MSI bypass and the supported install, upgrade, repair, uninstall, offline, and privilege paths pass in an isolated Windows VM.

---

## MSI uninstall authorization verification follow-up — 2026-10-25

### State recovery and backup

The pre-existing worktree contains many unrelated modified and untracked files. Relevant Agent MSI, Agent CLI, Agent tests, and report changes were inspected in place and preserved. Before editing this report, a timestamped backup was created outside the repository:

- Backup directory: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-msi-auth-followup-20261025-101826`
- Report backup: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-msi-auth-followup-20261025-101826\stage-completion-and-e2e-workflow-results.md`
- SHA-256 for source and backup: `7b64edff05034dd300a5e386458d774798b524600ee176c97b61bc5ff9569804` (verified equal before this edit)
- Hash record: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-msi-auth-followup-20261025-101826\manifest.json`

The older mismatched `EmployeeDetail.tsx` snapshot and its original manifest were not touched. Their mismatch and the separate verified-current-source backup remain documented above.

### Authorization contract and supported paths

The supported Agent CLI removal flow requires elevation, a visible exact-device confirmation, and a hidden endpoint authorization code. The API issues a random 32-byte URL-safe secret, stores only its hash, binds the grant to the device and current Agent credential hash, expires it after the configured short lifetime, replaces/revokes earlier pending grants, and audits issuance, rejection, consumption, and revocation. The consuming request authenticates with the endpoint credential. The server rejects unknown, expired, revoked, used, wrong-device, and stale-credential grants. Tests also check that the code is omitted from audit metadata and normal device/API reads. The CLI contacts the server before service removal and preserves local enrollment and credentials if authorization or service removal fails; if service removal fails after redemption, the grant has been consumed, so an authorized administrator must issue a fresh grant and retry.

The authorization covers only the supported Agent CLI endpoint-removal operation. It is not a general Windows software-removal lock:

| Path                                              | Source-level finding                                                                                                                                                                        | Verification in this environment                                                               |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| Apps & Features / direct `msiexec /x`             | Standard WiX MSI uninstall invokes `ServiceControl Remove="uninstall"`; it does not invoke the Agent CLI or consume a grant.                                                                | Not executed; no disposable VM and not safe on the development host.                           |
| Major upgrade                                     | `MajorUpgrade` is configured, so Windows Installer may remove the old product/service during upgrade without the endpoint grant.                                                            | Source inspected only; MSI not built and upgrade not run.                                      |
| Downgrade                                         | `DowngradeErrorMessage` is declared.                                                                                                                                                        | Source inspected only; rejection not tested in a built MSI.                                    |
| Repair/reinstall                                  | The MSI declares ordinary component/service install behavior and no authorization custom action. Repair is not routed through the CLI.                                                      | Source inspected only; repair/reinstall not run.                                               |
| Agent CLI uninstall                               | One-time device- and credential-bound API grant is required before SCM removal and local credential/state clearing.                                                                         | Isolated Agent/API tests passed; not exercised against a Windows Service.                      |
| `service stop` and OS service controls            | Service stop is a separate administrative lifecycle action and does not consume an uninstall grant. A local administrator can use SCM/Windows administration to stop or remove the service. | CLI guard/unit behavior tested where applicable; OS/SCM privilege behavior not tested in a VM. |
| Direct deletion of installed files or ProgramData | Local administrator rights can alter/remove local files; the Agent cannot enforce a boundary against a fully privileged local administrator.                                                | Not attempted.                                                                                 |

There is no universal uninstall code. A local administrator can still remove or alter the product through privileged Windows mechanisms. Do not describe the feature as tamper protection or claim MSI enforcement.

### Tooling and verification results

The current environment exposes `msiexec.exe` but no `wix`, `light`, `candle`, MSBuild, VirtualBox, VMware runner, or QEMU executable. Hypervisor inventory was not available under the environment permissions; no disposable Windows VM was confirmed. The MSI was not compiled, signed, installed, repaired, upgraded, or uninstalled. It was not run on the development host.

Newly executed regression checks for this follow-up:

| Check                                                                                                                                         |    Result |
| --------------------------------------------------------------------------------------------------------------------------------------------- | --------: |
| `pytest apps/agent/tests/test_authorized_uninstall.py apps/agent/tests/test_distribution_packaging.py apps/agent/tests/test_service_v1.py -q` | 29 passed |
| Full Agent suite with a temporary, generated test-only `LINGAASYS_SECRET_ENCRYPTION_KEY`                                                      | 96 passed |
| `pytest apps/api/tests/test_employee_agent_security.py apps/api/tests/test_agent_protocol.py -q -o addopts=''`                                | 22 passed |

The first full-Agent-suite attempt without the required test encryption-key environment variable failed one unrelated integration test during TOTP test setup; no source changes followed. Rerunning with a newly generated ephemeral test-only key passed all 96 tests. The key was held only in the test process environment and removed afterward; it was not printed or persisted.

Previously recorded results remain historical evidence rather than reruns for this follow-up: frontend 138 passed, focused API 83 passed, isolated PostgreSQL 10 passed/3 skipped, plus the prior frontend static/build checks. No frontend or backend source changed here, so those suites were not rerun. Markdown Prettier passed. `git diff --check` passed for tracked changes (with existing line-ending warnings), and an explicit scan of this report found no trailing whitespace.

### Required next validation and disposition

Before claiming MSI authorization or installer readiness, provide a disposable Windows VM snapshot and a Windows build host with the supported WiX v4 toolchain, PyInstaller/build dependencies, and test signing certificate. Build the MSI only from a reviewed source revision, then test fresh install, service identity and ACLs, normal repair/reinstall, authorized CLI removal, missing/invalid/expired/replayed/wrong-endpoint codes, network/API failure, service-stop failure and reauthorization recovery, major upgrade, downgrade rejection, Apps & Features/direct `msiexec /x`, standard-user elevation, administrator SCM/file paths, rollback, and secret-free logs. Revert the VM snapshot between destructive cases. Record MSI/EXE hashes and redacted installer/service logs. A separately reviewed installer/bootstrapper design must mediate the MSI upgrade/uninstall paths if those paths are intended to require endpoint authorization; a public MSI property or UI confirmation alone is not enforcement.

Files changed by this follow-up:

- `docs/stage-completion-and-e2e-workflow-results.md` — added this current-state, test, threat-model, and VM-prerequisite record.
- Outside the repository, the report backup and manifest listed above.

The existing WiX source, packaging README, Agent implementation, API, database, and all live resources were not changed. No MSI installation/deployment, commit, push, branch change, reset, restore, clean, or stash occurred.

**Disposition:** endpoint-specific authorization is verified at the isolated API/CLI layer, including endpoint binding, expiry, replay rejection, redacted audit data, and fail-closed local-state behavior. MSI uninstall/upgrade authorization and Windows lifecycle behavior remain **blocked and unverified** pending WiX and isolated-VM infrastructure. Final hardening is not complete for installer deployment.
