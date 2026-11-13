# Windows-local verification and Windows Agent V1 production gaps

Assessment: October 15, 2026, America/Los_Angeles. This is validation and planning,
not approval to install, deploy, change session policy or create live test records.

## Current verification

The final post-restart repeat also returned HTTP 200 for backend health,
frontend and the frontend health proxy. Authenticode reported `NotSigned`
for the existing EXE.

| Check                    | Actual result                                                                                                                                                                                                                                             |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| PostgreSQL               | Service `postgresql-x64-18` running; PostgreSQL 18.6; `127.0.0.1:5432`, database `lingaasys360`, dedicated role/owner `lingaasys360_app` verified read-only                                                                                               |
| Schema                   | `9a4e2c7d1b60`; no migrations executed                                                                                                                                                                                                                    |
| Live inventory           | 0 departments, 0 employees, 0 active assignments, 1 registered device                                                                                                                                                                                     |
| HTTP                     | Backend health, frontend and frontend health proxy returned 200 before restart                                                                                                                                                                            |
| Creation through website | Real Chrome used Departments > Add Department and Employees > Add Employee against isolated FastAPI fixtures; new API records and department relationship survived reload                                                                                 |
| Assignment               | Chrome verified department/search/empty/error states, confirmation, four cards/eight columns, assignment/reassignment/unassignment, Assigned Devices count, table and Details                                                                             |
| Fixture backend restart  | Recreated FastAPI app/HTTP server while independent in-memory fixture DB remained alive; employee and assigned device survived frontend reload                                                                                                            |
| Real local app restart   | Stopped/restarted only the owned Windows development launcher; PostgreSQL and agent remained running. Read-only fingerprints matched for accounts/roles, device IDs/credential hashes and organizational/assignment records. Audit count did not decrease |
| Continuing agent         | A fresh server-received heartbeat was observed after restart and after a new observation barrier; no credential rotation, re-enrollment or agent restart was used                                                                                         |
| Authentication           | Chrome fixture password/MFA-factor login, invalid password/MFA rejection, cookie restoration, multiple tabs, logout/revocation, inactivity and stored-expiry redirects passed                                                                             |
| Focused regressions      | 154 backend/device/scope/session/profile/agent tests passed                                                                                                                                                                                               |
| Actual PostgreSQL checks | 39 server-enforced read-only integration tests passed                                                                                                                                                                                                     |

The live database currently has no Department -> Employee -> Assignment chain.
No such live chain was created, because that requires separate approval. The
complete write workflow was verified with fixtures. This is not a claim that
department/employee writes were rehearsed against Windows PostgreSQL.

The fixture backend restart keeps its database in the parent process; it proves
application recreation/relationship retention, not SQLite disk durability or a
PostgreSQL-server restart. The actual PostgreSQL service was not restarted.

Only validation scripts and this report were changed in this phase. Existing
UI, branding, Super Admin, real records, MFA and security settings were preserved.
Nothing was committed or pushed, and no service or installer was deployed.

## Exact manual browser verification

Read-only/session checks can be performed now:

1. Open <http://127.0.0.1:5173/#/login>, sign in with your current credentials
   and authenticator privately, then open **Departments**, **Employees** and
   **Devices**. Do not paste credentials or codes into chat.
2. Confirm the current empty department/employee states and four Devices cards.
   Click the device hostname to inspect stable ID, last heartbeat, health and
   existing assignment. Refresh to confirm restoration of your session.
3. Open a second application tab and refresh it. Use **sidebar account name >
   Sign Out** in the first tab; refresh the second tab and verify it requires
   login. Navigating to `#/devices` while logged out must not show protected data.
4. Sign in again. Leave all application tabs idle for the existing configured
   inactivity interval; do not click, type, change timeout settings or keep
   another application tab active. Verify redirection to login and required MFA
   on subsequent sign-in. Automated deadline tests used fixture sessions only.

After explicitly approving creation/use of real records, verify the write chain:

1. **Departments > Add Department**: enter an authorized real department name
   and optional code, leave the intended status, then **Add Department**. Refresh.
2. **Employees > Add Employee**: enter the intended Employee ID, optional display
   name, category and that department, then **Create Employee**. Refresh and verify
   the same employee/department association.
3. **Devices > Assign** (or **Manage**) on the intended device: choose
   **Department**, search by employee name/ID, choose **Employee**, review the
   device/employee/department summary, check confirmation and **Assign Device**
   (or **Update Assignment**).
4. Check Assigned Devices, table employee/department and hostname-linked Device
   Details. Refresh and confirm the stable device ID and advancing heartbeat.
   Use **Unassign** only when that real change is intended.

Do not change a real account password/username/MFA just to test revocation.
Those cases remain covered by isolated security regressions. A real write-chain
restart rehearsal remains pending approval; the existing live device/account
restart comparison has already passed.

## Absolute session lifetime proposal — not implemented

Current activity renews `expires_at`; it is not a non-renewable maximum age from
the original login. The server rejects idle, expired, revoked and invalidated
sessions, but a continuously active session has no separate absolute cap.

Recommend a configurable **8-hour absolute maximum** by default, with an optional
stricter **4-hour Super Admin** setting. Keep the existing idle timeout and
five-minute fresh-MFA requirement unchanged. This is a proposal, not a policy
change or a claim of standards certification.

If approved, store an immutable login/absolute deadline, enforce the earliest
of idle/absolute/revocation on every authenticated request, and never extend the
absolute deadline through gestures, polling, reload, multi-tab activity or a
preserved-session MFA replacement. Full password-plus-MFA sign-in may issue a
new session. Audit configuration changes, require fresh MFA, validate reasonable
bounds (for example 1–24 hours), and migrate existing sessions conservatively
without extending their currently effective expiry. Reducing a limit should
take effect immediately and must not resurrect expired sessions when increased.
Add migration, boundary, restart and cross-tab regression coverage before rollout.

OWASP describes a typical office-session absolute timeout range of 4–8 hours:
[Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
NIST specifies an overall reauthentication deadline and recommends no more than
24 hours overall and 1 hour inactivity at AAL2; these are guidance ceilings, not
a reason to lengthen the application's existing idle policy:
[SP 800-63B-4 authentication assurance levels](https://pages.nist.gov/800-63-4/sp800-63b/aal/).

## Windows Agent V1 readiness gaps

Current disposition: **lab candidate; not production-ready**. Read-only SCM
inspection found no `LingaaSys360Agent` service installed. The existing 0.1.0
x64 EXE is unsigned; no MSI artifact is present. WiX, dotnet and the queried
Hyper-V/VirtualBox/VMware tools were unavailable on PATH. Do not infer there is
no external VM available; none was accessible through those local tools.

| Area                 | Existing evidence/foundation                                                                                                                                                          | Release gate / remaining work                                                                                                                                                                                                                                                                                         |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Service installation | Packaged-EXE/Program Files guard; LocalService account; WiX ServiceInstall/Control source; SCM operations covered by mocks                                                            | Compile MSI and exercise authorized visible install/start/stop/restart/remove in a clean Windows 11 VM, including actual LocalService privileges and ACLs. Do not install on this workstation during validation                                                                                                       |
| Startup/restart      | Automatic start configured; stop-event interrupts retry wait; ordered SCM transition waits; service shutdown hook                                                                     | Actual reboot/start-before-network tests; configure and verify SCM failure actions. `ServiceRecoveryPolicy` is descriptive data, not applied SCM recovery configuration. Measure pending-state reporting, crash loops, hung inventory and in-flight I/O cancellation                                                  |
| Credentials          | Windows machine-scope DPAPI, UI forbidden; bounded blob reads; restricted service state/log ACL checks; fail-closed missing/corrupt credentials                                       | Verify administrator-enrollment -> LocalService decryption in an actual installed service. Machine DPAPI requires strong ACLs; current shared LocalService principal is not per-service isolation. Evaluate service SID ACLs, replacement enrollment, revocation, recovery and machine-replacement procedures         |
| Heartbeat/identity   | Live authenticated heartbeat and unchanged identity/credential across backend/frontend restart; fixture assignment does not alter agent credential; stable backend receipt timestamps | Long-duration installed-service soak, concurrent backend failures, sleep/resume, reboot, inventory limits, and authenticated HTTPS deployment acceptance                                                                                                                                                              |
| Offline recovery     | Foreground/service runtime backoff with jitter and cap; bounded timeout; retryable network/429/5xx; rejected credentials wait for administrator action                                | Physical network disconnect, DNS/proxy changes, TLS failures, server recovery, rate-limit behavior and credential replacement under real service identity. Do not treat the local app restart as a physical outage/VM test                                                                                            |
| Logging/resources    | Structured UTC JSON and redaction; 1 MiB logs with five backups; capped HTTP JSON response; fixed transport diagnostics                                                               | Installed-service log ACL/rotation/disk-full tests; stable diagnostic event codes, approved support export, crash redaction review, CPU/memory/network soak budgets and hung collector tests                                                                                                                          |
| Installer/upgrade    | PyInstaller EXE and WiX source; draft artifact manifest; retained identity/state on ordinary uninstall is documented                                                                  | Signed EXE/MSI and timestamping; approved publisher; visible consent UI; finalize release UpgradeCode (source currently placeholder-like); MSI validation, repair, rollback, upgrade/downgrade rejection and uninstall/state retention in VM. Confirm frozen SCM dispatch and pywin32 dependencies under LocalService |
| Release pipeline     | Existing build/test gate and secret exclusions                                                                                                                                        | Reproducible reviewed dependencies, dependency/security review, release manifest/hash/signature verification, artifact approval and rollback runbook. Do not publish draft/unsigned artifacts                                                                                                                         |

The current service can wait safely for enrollment rather than collecting a
token interactively. Enrollment must remain an explicit administrator-authorized
action using the existing one-time backend authorization. Production endpoints
must use verified HTTPS; the existing explicit loopback-only development setting
does not demonstrate production TLS readiness.

Recommended next milestone, requiring separate installation approval: prepare a
clean Windows 11 VM snapshot, obtain/build the signed package, validate visible
install and least-privilege ACL/DPAPI sharing, then test reboot, crash recovery,
network outages, identity retention, upgrade/rollback and transparent uninstall.
No agent installation/deployment was performed during this phase.

## Files changed

- `scripts/verify_devices_fixture_browser.py`: website creation and fixture-backend
  recreation checks; wait for hydration before fixture expiry manipulation.
- `scripts/verify_local_restart_readonly.py`: read-only live restart identity
  comparison with a post-restart heartbeat observation barrier; no persisted
  credential snapshots or secret output.
- This report. Application/authentication/agent implementation was not changed.
