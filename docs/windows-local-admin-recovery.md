# Windows-local administrator rename and recovery

For normal signed-in profile editing, prefer
[self-service My Account editing](self-service-account-profile.md). The guarded
CLI below remains an operator fallback; it is no longer needed for routine
username, display-name or password changes. My Account now supports audited
self-service profile updates with current password and recent MFA for username
changes. Earlier read-only-profile notes below describe the prior milestone.

This procedure targets only the approved Windows development PostgreSQL database
`lingaasys360` at `127.0.0.1:5432`, owned and accessed by `lingaasys360_app`.
It updates `local-recovery-5e74f3e5f640` to username `admin` and display name
`Super Admin` in one audited transaction. It never creates an
administrator or changes a password, TOTP secret, recovery code set or database schema.
Do not use this command against another environment.

## Current checkpoint

The read-only operator preflight passed: the expected active Super Admin exists,
`admin` is unoccupied, and the actual server/database/role/owner match the local
configuration. **The live username and display name have not been updated.**
Private password and MFA confirmation is the remaining checkpoint for the
identity update. Operator-assisted MFA recovery was subsequently approved and
performed; the user has since enrolled MFA and accessed the dashboard.

## Private operator procedure

Run from the repository root in your own PowerShell terminal. The backend must
be running through the existing Windows development launcher. Restart an older
launcher instance with Ctrl+C in its terminal, then run `npm.cmd run dev:windows`
to load the authentication changes. Do not start a second launcher on occupied ports.

Read-only preflight (no login or mutation):

```powershell
.\.venv\Scripts\python.exe -m app.cli.rename_local_super_admin
```

When ready for the already approved operation, run:

```powershell
.\.venv\Scripts\python.exe -m app.cli.rename_local_super_admin --apply
```

The command first repeats the read-only checks. Type `RENAME admin` at its
confirmation prompt, then privately enter the current password and a code from
your newly enrolled authenticator (or one current, unused MFA recovery code). Both secret prompts
are hidden. Redirected/noninteractive input is refused. Never pass credentials
as command arguments, environment variables, chat messages or log output.

Authentication uses the normal loopback `/auth/login` and `/auth/challenge/verify`
endpoints with redirects and environment proxies disabled. The issued session
must match the original user ID in this exact database, have MFA strength, and
be no more than five minutes old. Password-only, stale, locked, revoked,
expired and invalidated sessions are refused.

On success, log in at <http://127.0.0.1:5173/#/login> as `admin` using your
existing password and MFA. The sidebar will show `Super Admin` as both display
name and role using its existing layout. Password changes are separate and
optional for this identity update. To change a password, within five minutes of
an MFA login, open
**My Account > Change Password** and privately choose your new password.
The normal application workflow writes its Argon2id hash to PostgreSQL and
revokes existing sessions immediately. Sign in again with the new password and
MFA; no source edit or restart is needed for password changes.

The old `.local-recovery/admin.json` is an historical credential snapshot, not
the account source of truth. It is deliberately not rewritten by this command.
If needed, open it privately on this machine with a local editor; never print
its contents in a Codex terminal or paste them into chat. After rotation, save
new credentials and recovery codes in your private password manager or approved
restricted, Git-ignored local storage. Do not copy them into tracked files.

## MFA problems and recovery

If the authenticator code is rejected, wait for a fresh code, check that Windows
and the authenticator device have automatic time enabled, or choose the normal
**Use a recovery code** sign-in option. Each recovery code is single-use. The
rename command accepts that same recovery factor; it does not read or consume
codes from the local snapshot automatically.

If both the authenticator and all recovery codes are unavailable, stop. Report
only the non-secret error. Do not retry repeatedly, disable MFA, change hashes
or run an operator reset automatically. The repository contains a separately
audited operator MFA reset workflow, but it requires separate operator approval
and identity review in this situation. It preserves mandatory Super Admin MFA:
login must complete authenticator enrollment before an application session is
issued. An explicitly approved operator reset was performed during local
recovery; do not repeat it to update account identity.

The application now requires MFA independently of the stored Super Admin flag.
Ordinary accounts retain their configurable MFA policy. Super Admin forced or
expired-password recovery verifies MFA first; a generation-bound, single-use
password continuation expires after five minutes. Recovery-code display uses
the existing screen before the existing password form. No login markup,
styles, branding, layout or navigation routes were changed.

Fresh MFA means a new MFA-authenticated login within five minutes. Security
writes to account administration, roles/permissions, settings, policies and
agent enrollment/credential revocation require it. Existing RBAC, account
status, session lifetime, CSRF checks, rate limits and audit logging still apply.
An ordinary account with optional, unenrolled MFA can sign in and change its
own password after recent password authentication; it must enroll MFA to
perform administrative security writes. No trusted-browser credentials are issued.

## Transactions, audit and failure behavior

The operator command repeats identity and account checks immediately before the
write. A short PostgreSQL users-table lock serializes identifier changes with
concurrent account creation, and row locks protect the account and proof session.
Case-insensitive username/email collisions, including deleted records, are
rejected. Lock and statement timeouts bound waits.

The username, display name and effective mandatory MFA flag are changed on the existing row.
The UUID, password hash, roles, permissions, TOTP enrollment, devices and all
foreign-key relationships are preserved. Security generation advances and all
existing sessions and pending challenges for that user are revoked. The
`operator.local_super_admin_renamed` audit event records the original user ID,
old/new usernames, old/new display names and fixed operation reason, without secrets.

Rename, revocation and audit commit together. A transaction failure rolls all
three back; the temporary operator session is logged out where reachable.
Normal login audit entries and a legitimately consumed recovery code are
separate authentication effects and are not rolled back with a failed rename.
After a connection failure during commit, inspect the account state before
retrying: commit outcome can be uncertain. A completed rename is not silently
reversed or applied twice. Any reversal requires a separately approved, audited
procedure; never restore a database snapshot or delete/recreate the account.

## Verification scope

The two-field identity extension passed 99 backend authentication/operator/
session/password regressions and 39 server-enforced read-only PostgreSQL tests.
Python lint passed. The extended preflight also passed against the actual local
database without login or mutation. Live account changes remain paused for the
user's private password/MFA confirmation in their own terminal.

Validation on October 14, 2026 (Windows local):

| Check                                                           | Result                                                            |
| --------------------------------------------------------------- | ----------------------------------------------------------------- |
| Combined backend and Windows Agent suite                        | 397 passed; 7 existing deprecation warnings                       |
| Final focused operator/authentication suite                     | 47 passed, including two additional private-prompt/platform tests |
| Existing PostgreSQL schema/read-only integration                | 39 passed; pytest cache ACL warning                               |
| Frontend UI suite, including authentication continuation        | Passed across all 12 files                                        |
| Final account UX tests, including recovery-code acknowledgement | 5 passed                                                          |
| TypeScript, ESLint and Python lint                              | Passed                                                            |
| Restart through Windows launcher and read-only migration gate   | Passed; revision `9a4e2c7d1b60`                                   |
| Backend health, frontend and frontend health proxy              | HTTP 200                                                          |

The two additional operator tests were run in the focused suite after the
combined run; the counts overlap. No executed tests were skipped. No migration
or live account mutation was needed. The local launcher was restarted to load
the tested authentication code; the running agent resumed successful heartbeat.

Automated coverage includes guarded targets, private MFA login, account/session
rejection paths, atomic rollback, UUID/relationship preservation, persisted
rename, audit, session invalidation, mandatory Super Admin MFA, short-lived
password recovery and fresh-MFA write gates. PostgreSQL validation against the
existing Windows database uses server-enforced read-only transactions only.
SQLite fixtures cover mutations without changing existing users or devices.
The Linux private-cluster PostgreSQL mutation/concurrency suite is not executed
against the Windows development database.

The identity-update extension also verifies that TOTP enrollment, recovery
codes and password hashes are unchanged, and that audit failure rolls back both
names and session revocation. My Account/Profile is read-only; no existing
authenticated profile-update API supports the root account. The supported
guarded CLI is therefore used without adding an API or changing any UI.

The live identity update and post-update Dashboard login remain user-interactive
validation steps. No password change or additional MFA rotation is part of the
identity update. Do not claim live changes complete from unit tests or health requests.
