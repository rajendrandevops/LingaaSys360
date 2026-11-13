# Endpoint Tamper Protection and Authorized Uninstallation — Readiness Report

**Date:** 2026-10-25
**Project:** `C:\Users\Admin\Documents\LingaaSys360`
**Disposition:** Existing endpoint-bound CLI authorization is present and its isolated regressions pass. End-to-end Windows uninstall enforcement is **not implemented or verified**. Do not claim tamper protection.

## Scope and current workspace

The working tree already contained extensive uncommitted work, including changes to the Agent service, credential handling, WiX package, tests, API, frontend, and documentation. Those edits were inspected and preserved. This task changed no application, API, installer, service, database, or frontend source. It adds only this new report. The report path was confirmed absent before creation; the external manifest records that no preexisting file needed a backup:

- Manifest: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-endpoint-tamper-audit-20261025-162003\manifest.json`

No migration or live data operation was performed. The previous verified local database revision is `e6b4a92f7c31`; it already contains the authorization table. No database work was needed for this source/package audit.

## Architecture and threat model

The product has three separate pieces today:

1. **Employee 360 → Security / Agent** reads endpoint-bound authorization metadata and lets a sufficiently privileged administrator issue or revoke a grant. Issuance and revocation require Super Admin plus recent MFA. The read requires `devices:view`; the server checks the active employee/device assignment and department scope. The code is shown once after creation and the UI explicitly warns that the standard MSI path does not redeem it.
2. **FastAPI authorization service** generates `secrets.token_urlsafe(32)` codes, stores a SHA-256 verifier, binds each grant to a device and snapshot of its Agent credential, sets a fixed five-minute expiry, revokes earlier pending grants for that endpoint, and consumes under a row lock. Expired, revoked, used, wrong-device, and stale-credential grants are rejected. The consume route rate-limits attempts in process memory (five attempts per 30-second window per authenticated device) and audits issued, revoked, rejected, and consumed events without putting the code in those audit payloads. The lifetime is currently a code constant, not an operator-configurable setting. No server event confirms local removal initiation, success, or failure after redemption.
3. **Visible elevated Agent CLI** asks the operator to type `REMOVE <device-id>`, reads the code with hidden input, and redeems online using the enrolled endpoint credential before calling service removal and clearing local enrollment state. The code is not an argument or URL. Direct `service remove` through the CLI is blocked. The authorized CLI flow is not a Windows uninstall UI or a privileged IPC broker; it is a manual console workflow.

The MSI installs per-machine under Program Files, installs the service as `NT AUTHORITY\LocalService`, and creates ProgramData state/log directories with an SDDL intended to grant full control to SYSTEM/Administrators and modify access to LocalService. Runtime code checks state/log directory ACLs and rejects unexpected ACEs and junction/symlink paths. These ACLs and the service-object DACL have not been verified on an installed Windows VM. The WiX source does not define a service security descriptor or a signed tamper-protection broker. A Windows administrator can use OS privileges to stop/delete the service, take ownership, alter files/registry state, or remove the MSI. Do not claim resistance to local administrators or SYSTEM.

Protection against an ordinary user is only **intended**, not established: Program Files and ProgramData defaults plus the authored state/log ACL are relevant, but no installed-package standard-user privilege test has run, and service-control permissions were not measured. No hidden persistence, anti-security-tool behavior, or evasion mechanism is present or proposed.

## Supported removal and maintenance paths

| Path | Current enforcement point | Evidence and disposition |
|---|---|---|
| Visible `LingaaSys360Agent.exe uninstall` | Requires elevation, endpoint-ID confirmation, hidden code prompt, online device-authenticated redemption; service and local state change only after success | Agent unit tests exercise ordering and rejected-grant behavior with a fake transport. Not exercised against an installed Windows service. This is the only application-level authorization path. |
| CLI `service remove` | `remove_service()` refuses unless called internally with `authorization_verified=True`; the public CLI calls it without that argument | Unit test verifies direct CLI function call is blocked. This does not constrain Windows Installer or SCM. |
| Windows Settings / Installed Apps / Control Panel | Standard MSI uninstall; WiX `ServiceControl` stops and removes the service | No authorization custom action or bundle is defined. Not tested on a VM; source shows this path does not redeem a grant. |
| `msiexec /x`, including silent uninstall | Same standard MSI uninstall sequence | No grant check or secure handoff in WiX. Not executed. |
| Major upgrade | WiX `MajorUpgrade` lets Windows Installer remove the prior product as part of upgrade | No authorization is required by the source. No MSI was built; upgrade/rollback were not run. |
| Repair/reinstall | Standard MSI repair/service control behavior | No authorization gate. No MSI repair was executed. No explicit minor-upgrade/patch workflow is defined. |
| `service stop`, Services console, `sc.exe`, SCM or direct file/registry operations | CLI stop/start commands and Windows SCM/administrator tools; no endpoint grant is integrated with SCM | Direct OS paths are outside the CLI check. Actual standard-user ACL behavior is unverified; a local administrator can use privileged OS controls. |
| Offline uninstall | No offline authorization mechanism | Fails closed at the CLI because the authorization must be redeemed online. No offline secret or bypass exists. |

The WiX file contains `MajorUpgrade`, `ServiceInstall`, and `ServiceControl` with `Stop="both"` and `Remove="uninstall"`. It contains no authorization `CustomAction`, no Burn `Bundle`, and no uninstall broker. A UI-only confirmation or caller-controlled MSI property would not secure direct/silent MSI calls and is not an acceptable fix.

## Authorization and recovery limits

The current server grant is endpoint-bound, high-entropy, single-use, revocable, short-lived, and credential-bound. The isolated API tests cover authorization prerequisites, endpoint mismatch, expiry/replay and audit redaction. PostgreSQL row locking and a unique pending-grant index support atomic redemption, but no concurrent PostgreSQL redemption test was run in this task; SQLite tests do not prove row-lock behavior.

A grant is marked consumed before the local service-removal call. If service removal then fails, local identity and credential remain available for recovery, but the consumed grant cannot be retried; an administrator must issue a fresh grant through the normal MFA-protected workflow. The existing tests verify local state preservation on that failure. Backend audit history records grant consumption, not a verified local uninstall result. The dashboard therefore cannot truthfully show removal completed based only on redemption.

## Toolchain and installer verification

Read-only tool discovery on this Windows host found:

- `msiexec.exe`: available.
- WiX `wix`/`wix.exe`: unavailable.
- `dotnet` and `msbuild`: unavailable.
- VM tooling (`vmconnect`, VirtualBox, `vmrun`, QEMU) and Hyper-V PowerShell cmdlets: unavailable/not discoverable.
- WiX XML parse: well-formed. This is not a WiX compile or MSI validation.

The WiX source uses `PermissionEx`; its WiX v4 extension/syntax resolution is also unverified because the compiler is unavailable. No MSI was built, signed, installed, repaired, upgraded, rolled back, or uninstalled. No Agent service was installed or removed. Thus none of the MSI paths in the matrix is VM-verified. The actual installer enforcement acceptance criterion is blocked by missing toolchain and disposable VM infrastructure.

## Tests executed in this task

- Agent suite: first run **95 passed, 1 failed** because the existing integration test requires `LINGAASYS_SECRET_ENCRYPTION_KEY`, which was absent from the shell. The suite was rerun with a randomly generated process-only test key that was neither persisted nor printed: **96 passed**.
- Focused API session/enrollment/endpoint authorization tests: **36 passed** using isolated fixtures.
- Frontend endpoint-security and API-error tests: **8 passed**. Existing UI test asserts the MSI enforcement limitation remains visible.
- WiX source XML well-formedness: passed; no MSI build was possible.
- `git diff --check`: passed with existing working-copy line-ending warnings.
- Ruff check was attempted on relevant pre-existing Agent/API files and reported two import-order findings in `apps/agent/tests/test_authorized_uninstall.py` and `apps/api/app/domains/devices/router.py`. Those files were not changed by this task; no unrelated reformat was made.
- TypeScript, ESLint, Prettier, and production build were not rerun because no frontend source changed.

These unit/API/UI tests are not Windows installer enforcement evidence. No live employee, device, authorization, credential, or production record was modified. No commit, push, or deployment occurred.

## Required implementation and validation prerequisites

Before a future enforcement implementation:

1. Provide a supported WiX v4 build host with the required extensions and a reviewed, signed installer/bootstrapper design. The design must make direct interactive and silent MSI removal fail closed as well as the visible bootstrapper path; it must not rely on public MSI properties or a UI-only prompt. Define how upgrade, repair, rollback, offline behavior, consumed grants, and local recovery work without leaking authorization material into command lines or MSI logs.
2. Provide a disposable Windows 11 VM with snapshots, separate standard-user and local-administrator accounts, and a test-only API/database plus disposable enrolled endpoint. Do not use a real employee PC or production endpoint.
3. Verify signed artifact identity and installer logs with secrets redacted. Exercise: ordinary install; standard-user and administrator behavior; direct Apps & Features and `msiexec /x` interactive/silent attempts; invalid/expired/revoked/replayed/wrong-endpoint grants; one authorized removal; repair; major upgrade/downgrade rejection; rollback; network loss; service-removal failure; ACL and service DACL; stable identity/state behavior; and code absence from process command lines/logs.
4. Add a disposable PostgreSQL concurrent-redemption integration test to prove at most one successful redemption, and define completion reporting so grant redemption is distinct from uninstall initiation and confirmed outcome.
5. State the threat boundary honestly: even a correctly gated installer cannot prevent a sufficiently privileged local administrator from forcibly altering the machine without separately managed operating-system controls.

## Conclusion

The endpoint-bound CLI authorization workflow is present and its current isolated tests pass. Supported MSI/Windows removal paths remain unenforced, service/ACL behavior is not VM-verified, and the installer could not be built in this environment. **LingaaSys360 cannot truthfully claim endpoint tamper protection or authorized enforcement across Windows uninstall paths.** No source-level installer fix was attempted because WiX and a disposable Windows VM are unavailable; adding an unbuilt, untested MSI gate would give false assurance. Stop here pending those prerequisites.

## Authorized-uninstall gap closure follow-up (2026-10-25)

### Current result

The requested cross-path authorization gap remains **OPEN**. No Agent, API, frontend, WiX, service, or database source was changed in this follow-up. The only project file changed is this readiness report. The reason is concrete: this host has no WiX compiler, .NET SDK, MSBuild, or discoverable disposable Windows VM tooling, so an MSI authorization hook cannot be compiled or tested here. Adding an unbuilt custom action would risk breaking normal repair, upgrade, rollback, or uninstall and would create unverified security claims.

The root cause remains that endpoint-bound authorization is integrated into the visible Agent CLI flow only. The MSI `ServiceControl` element stops/removes the service during normal product removal, and `MajorUpgrade` allows Windows Installer to remove an older product without invoking the Agent CLI. Therefore Windows Settings/Apps, direct interactive or silent `msiexec /x`, and major upgrade do not enforce the authorization grant. Repair is currently a normal MSI maintenance path and is not routed through that grant. The CLI does not mediate SCM tools or privileged file/registry operations. A local administrator can still force removal; no software-only claim against an administrator or SYSTEM is made.

### Path disposition

| Path | Current finding | This follow-up verification |
| --- | --- | --- |
| Visible elevated `LingaaSys360Agent.exe uninstall` | Requires endpoint confirmation and hidden entry of a short-lived, device-bound, single-use server grant before service/state cleanup. | Agent unit suite passed with isolated/fake transport; no installed service or live test endpoint was used. |
| Missing, invalid, expired, revoked, replayed, or other-endpoint grant | API/Agent checks reject these conditions; rejection is audited without the authorization code. | Isolated Agent/API regression suites passed; no MSI/UI invocation test was possible. |
| Windows Settings / Apps & Features | Standard MSI uninstall; no grant check in WiX. | Not verified on a VM. |
| Interactive `msiexec /x` | Standard MSI uninstall; no grant check in WiX. | Not verified on a VM. |
| Silent `msiexec /x /quiet` | Standard MSI uninstall; no grant check in WiX. | Not verified on a VM. |
| Major upgrade/version replacement | `MajorUpgrade` can remove the prior MSI product without the Agent CLI authorization. | Not verified; MSI not built. |
| Repair/reinstall | Standard MSI maintenance behavior; no endpoint-removal authorization is invoked. | Not verified; MSI not built. |
| CLI service removal / SCM / administrator OS controls | The CLI subcommand refuses direct removal without its internal authorization flag, but this does not govern Windows SCM or a sufficiently privileged administrator. | Unit coverage ran; installed service DACL and standard-user/admin behavior were not verified. |
| MSI install, rollback, and recovery after a failed removal | No signed MSI was available to exercise. | Not verified. |

### Checks executed for this follow-up

- Full Agent regression: **96 passed**. The test process received a newly generated, process-only encryption key; the value was not printed or persisted.
- API employee-agent security, Agent protocol, and browser-session regression: **36 passed** using isolated fixtures.
- Frontend endpoint-security and API-error contract tests: **8 passed**. They continue to assert that the MSI limitation is disclosed.
- WiX source XML parsing: **passed** for well-formed XML only; this is not a WiX compile or MSI validation.
- Tool discovery: `msiexec.exe` is present. `wix`, `wix.exe`, `dotnet`, `msbuild`, `vmconnect`, VirtualBox, `vmrun`, QEMU, and Hyper-V VM cmdlets are unavailable/not discoverable. A disposable Windows VM and snapshot could not be confirmed.
- Agent Python test/build environment: project .venv has Python 3.12.10 and PyInstaller 6.22.3. Packaging remains blocked by missing WiX/.NET tooling and an unconfirmed disposable VM.
- Ruff on the relevant Agent/API files: **failed with two import-order findings** in the pre-existing working-tree files `apps/agent/tests/test_authorized_uninstall.py` and `apps/api/app/domains/devices/router.py`. No unrelated import-only edits were made.
- TypeScript, ESLint, Prettier, and production build were not rerun because this follow-up did not modify frontend source. PostgreSQL concurrency tests and Windows MSI lifecycle tests were not run; there was no configured disposable PostgreSQL endpoint/Windows VM used in this follow-up.
- No authorization grant was issued, no real endpoint was contacted, no MSI was built or installed, and no live database or account was changed.

### Files and backup

Project file changed in this follow-up:

- `docs/endpoint-tamper-protection-and-uninstall-results.md` — this current-state and verification addendum only.

Before editing, the prior report was copied outside the project and SHA-256 verified:

- Backup: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-authorized-uninstall-gap-20261025-163913\endpoint-tamper-protection-and-uninstall-results.md`
- Manifest: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-authorized-uninstall-gap-20261025-163913\manifest.json`
- Pre-edit SHA-256: `AEBBD371E3FAC440A89C505CDEEC79C69903847D4D33E3C7B8E38156A484C06E` (backup hash matched the source hash).

### Prerequisites and disposition

To implement and substantiate cross-path enforcement, provide a supported WiX v4 build environment with the required extensions and .NET/Windows build tools, plus a disposable Windows 11 VM with a recoverable snapshot. Also provide a test-only API/database, authorized test account, enrolled disposable endpoint, and test signing materials. The installer design then needs review for direct interactive/silent MSI removal, Settings, repair, upgrade, downgrade, rollback, network loss, secret-free logs, and recovery after a redeemed grant but failed service removal. Test each destructive case only after restoring the VM snapshot. Keep local-administrator/SYSTEM removal outside the claimed protection boundary.

**Conclusion:** safe source/API/CLI checks pass except the recorded Ruff import-order findings. The MSI authorization feature is **not implemented and not verified**. Do not deploy this installer or describe the Agent as protected against unauthorized MSI removal. This gap cannot be closed responsibly in the current environment; stop pending the listed build and VM prerequisites.
