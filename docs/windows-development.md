# Windows 11 development recovery

Run commands from the repository root in PowerShell. Keep Codex and KiloCode
from editing the same files concurrently. Never reuse a Linux virtual environment.

## Compatibility audit

The initial checkout was clean on `main`, commit `2e63a3b`.
React 19 / TypeScript 5.8 / Vite 6 use npm workspaces and the root
`package-lock.json`. Use `npm ci`; preserve the lockfile.
FastAPI / SQLAlchemy / Alembic and the agent use their respective
`pyproject.toml` files, Hatchling, and Python >=3.12. Python dependencies have
version ranges but no committed lockfile. The README specifies Python 3.12.
PostgreSQL >=15 is documented. The legacy isolated integration/backup tools
require PostgreSQL 18 on Linux; a separate synthetic Windows PostgreSQL 18
fixture verifier exists but does not qualify recovery of the development database.

The Bash full-stack launcher requires `ss`, Bash, Unix signals and
`.venv/bin`. Database setup requires sudo and OpenSSL. Backup and PostgreSQL
integration runners require Linux process ownership, permissions, paths and
Unix sockets. Do not bypass their guards to run them on Windows.
The environment example and Linux setup script use `lingaasys360_dev`, while
the read-only startup gate requires database `lingaasys360`, loopback port 5432,
and the current repository head `e6b4a92f7c31`. Revision `9a4e2c7d1b60` is an
ancestor only; the current employee-agent APIs require the latest schema. The
intermediate migrations add monitoring and WebAuthn foundation tables but do not
enable either feature gate. Do not weaken the gate or run the old setup script
against an existing database.

Authentication implements Argon2id, enforced MFA, expiring sessions, encrypted
TOTP/SMTP secrets, permissions and department scoping. These remain enabled.
Administration, employees, departments, device inventory/enrollment, policies,
settings and session management have API implementations. Endpoint activity,
screenshots, Live View, apps/URL collection, USB collection, attendance sources,
monitoring alerts and monitoring reports remain unavailable. Empty monitoring
screens are not evidence that data collection works.

## Prerequisites

Install only after approving system changes:

```powershell
winget install --id Python.Python.3.12 --exact --source winget
winget install --id OpenJS.NodeJS.LTS --exact --source winget
winget install --id PostgreSQL.PostgreSQL.18 --exact --source winget --interactive
```

Use a private local PostgreSQL administrator password, retain port 5432, and
omit optional Stack Builder packages. Git and VS Code were already installed.
PowerShell 5.1 is sufficient; Docker and PowerShell 7 are not prerequisites.
Open a new terminal after installation so PATH updates take effect.

```powershell
git --version
py -3.12 --version
node --version
npm.cmd --version
& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' --version
Get-Service -Name '*postgres*'
```

Starting a stopped PostgreSQL service requires an elevated terminal and
approval; use its actual name from `Get-Service`, not a guessed service name.

## Restore dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e 'apps/api[dev]' -e 'apps/agent[windows,dev]'
npm.cmd ci
```

Activation is optional. Explicit executable paths avoid execution-policy and
PATH issues. If `py` is not on PATH, use the inspected Python installation path.

## Local database and configuration

Database creation, credential generation and migration need separate approval.
For an approved fresh database, run the interactive helper in your own terminal:

```powershell
.\.venv\Scripts\python.exe scripts/setup-windows-database.py --approve-new-local-database
```

It prompts privately for the local `postgres` administrator password, verifies
loopback server identity, refuses an existing database/role/environment file,
generates development credentials, restricts the environment ACL, and creates
the fresh role/database. It does not run migrations. If it fails midway, retain
the environment file and inspect partial resources before retrying; no automatic
drop or password reset is performed. Do not send the administrator password in chat.

If setup fails, first run this read-only diagnosis with a hidden password prompt:

```powershell
.\.venv\Scripts\python.exe scripts/setup-windows-database.py --diagnose
```

It identifies authentication/identity/resource-inspection stages, reports whether
the development role/database/environment exist, and never changes them. Share
only its fixed diagnostic messages. Connection exception text is suppressed.

The identity query uses `host(inet_server_addr())` and still requires exactly
`127.0.0.1`, port 5432, database/role `postgres`, and PostgreSQL >=15.
The original `inet_server_addr()::text` comparison incorrectly rejected
`127.0.0.1/32` because PostgreSQL's explicit text cast retains the netmask.
Diagnostics print each condition plus allowlisted server version, encoding and
transaction settings; passwords and full connection strings are never printed.
The approved setup command runs the same diagnostics before its fresh-resource
preflight. Existing roles/databases/environment files still refuse setup.

For manual inspection/setup instead:
First use an interactive local `psql` administrator connection to verify that
database `lingaasys360` and role `lingaasys360_app` do not already exist. If either
exists, stop and inspect ownership, contents and backup requirements. Never
change an existing role password or overwrite an existing database automatically.

After approval, create a fresh isolated development role without superuser,
createdb, createrole or replication privileges and a fresh database owned by it.
Set its password using the hidden `\password` prompt. Copy the inspected API
environment example only if `apps/api/.env` does not exist. Set the URL to
`postgresql+psycopg://lingaasys360_app:<URL-encoded-password>@127.0.0.1:5432/lingaasys360`.
Generate a development Fernet key without printing it, and write it directly
to the ignored environment file. Restrict that file's Windows ACL to its owner,
SYSTEM and Administrators. Never paste passwords, keys or tokens into reports.

For a confirmed fresh disposable database only, after explicit migration approval:

```powershell
Push-Location apps/api
& ..\..\.venv\Scripts\python.exe -m alembic heads
& ..\..\.venv\Scripts\python.exe -m alembic upgrade head
& ..\..\.venv\Scripts\python.exe -m alembic current
Pop-Location
npm.cmd run db:check:windows
```

The current revision should report `e6b4a92f7c31 (head)`. On an existing local
database, first verify its loopback host, database name, and dedicated role, then
take a protected backup and review the migration chain. The read-only startup
gate refuses an older revision; it never migrates automatically.

Existing Kali data requires a protected custom-format dump, compatible PostgreSQL
restore tools, role/ownership/grant information and the matching backend
encryption key. Git contains neither the database nor its secrets. See
`local-database-recovery.md`; restoring into an existing database needs approval.

## Start and verify

For the approved existing Super Admin rename and private MFA/password procedure,
see [Windows-local administrator recovery](windows-local-admin-recovery.md).
The operator command defaults to a read-only preflight; it does not create users.

```powershell
npm.cmd run dev:windows
```

The npm command uses the Python entry point `scripts/dev_windows.py` so Windows
PowerShell execution policy does not need to change. The earlier PowerShell
script is retained for inspection; no execution-policy override is required.
The launcher checks free ports, required files, the read-only schema gate and
API health before starting Vite. It never installs, creates a database or
migrates. Ctrl+C stops the servers it owns. PostgreSQL remains running.
This launcher does not enable API automatic reload; restart after backend edits.

Manual backend startup after a successful revision check:

```powershell
Push-Location apps/api
& ..\..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

In another terminal,
`npm.cmd run dev --workspace @lingaasys360/web -- --port 5173 --strictPort`.
Expected web URL: `http://127.0.0.1:5173/#/login`.
Expected health URL: `http://127.0.0.1:8000/api/v1/health`.
OpenAPI: `http://127.0.0.1:8000/docs`.
These are expected URLs until live checks succeed.

Bootstrap a disposable administrator through the initial login form; no default
account exists. Complete the required password/MFA flow. Verify fresh login,
logout, session revocation, employee/department CRUD with synthetic records,
policies and device assignment. Check a department-limited user's access stays
within its permitted departments. Verify empty monitoring screens state the
absence of collection. SMTP/email MFA requires a real authorized development
mail configuration; do not disable MFA to bypass it.

The web default API URL is `http://127.0.0.1:8000/api/v1`.
Use `apps/web/.env.local` with `VITE_API_BASE_URL` only when overriding it;
restart Vite after environment changes. Allowed origins must match the web URL.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m ruff check apps/api
.\.venv\Scripts\python.exe -m pytest apps/api/tests
.\.venv\Scripts\python.exe -m pytest apps/agent/tests
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider apps/api/tests_windows_postgres
.\.venv\Scripts\python.exe -m pytest scripts/tests
npm.cmd run check
```

Run suites separately; their fixtures differ. Offline backup revision contracts
run on Windows. The legacy guarded PostgreSQL suite and protected backup/restore
tools require the original Linux harness. Do not bypass their guards or point
synthetic fixture tools at the development database.
The Windows PostgreSQL suite above instead uses server-enforced read-only
connections to verify dedicated-role identity/privileges, migration revision,
all ORM table columns and model queries. It does not replace the Linux migration
rehearsal or concurrent MFA tests. Disabling pytest's cache provider avoids a
cache ACL warning without changing any database/security behavior.
Report unexecuted suites separately from tests that pytest actually skips.

### Phase 2A: offline Windows recovery revision contract

Run only this focused offline suite to verify the revision contract without
database connections, application configuration loading or PostgreSQL commands:

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider scripts/tests/test_recovery_revision_contract.py
```

`scripts/recovery_revision_contract.py` accepts supplied evidence and parses
migration source metadata without importing or executing migrations. Its reviewed
linear graph currently ends at `e6b4a92f7c31`. A changed graph requires review;
the policy pin is never used as evidence of a database's observed revision.
Missing, multiple, unsupported or mismatched revisions fail closed.

The separate `verify_backup_restore` function in
`apps/api/tests_windows_postgres/phase4d_integration.py` reads every Alembic version
row from the private source, restored fixture and source after verification.
It reports those observations only after checking fixture identity, native tool
exit codes, archive size/hash, full row/schema fingerprints, encrypted/decrypted
media, restored CHECK enforcement and preservation of the source. Matching
revision metadata alone cannot produce success. A verified private run starts
with an `incomplete` report so a failed rerun cannot retain a stale success.

Reports explicitly carry `verification_scope: synthetic_windows_fixture` and
`production_recovery_qualified: false`. Offline tests inject simulated native
results into the verifier function; their success does not establish that
`pg_dump` or `pg_restore` ran. Native Windows qualification requires a separately
approved disposable-cluster rehearsal. Phase 2A performs no database, migration,
service or native recovery operation and does not authorize that rehearsal.
See [local recovery limitations](local-database-recovery.md#windows-synthetic-revision-contract).

## Foreground Windows agent

Existing code already implements device identity, one-time enrollment, basic
inventory, authenticated heartbeats, bounded backoff, diagnostic logs and DPAPI.
Validate it before adding another implementation. Use a dedicated lab VM for
services/installers; service ACLs and machine-scope DPAPI remain unvalidated.

After an authorized administrator creates a short-lived enrollment authorization:

```powershell
.\.venv\Scripts\python.exe -m lingaasys_agent --server-url http://127.0.0.1:8000/api/v1 --development-loopback-http --state-dir "$env:LOCALAPPDATA\LingaaSys360\AgentLab" enroll
.\.venv\Scripts\python.exe -m lingaasys_agent --server-url http://127.0.0.1:8000/api/v1 --development-loopback-http --state-dir "$env:LOCALAPPDATA\LingaaSys360\AgentLab" run --once
.\.venv\Scripts\python.exe -m lingaasys_agent --server-url http://127.0.0.1:8000/api/v1 --development-loopback-http --state-dir "$env:LOCALAPPDATA\LingaaSys360\AgentLab" run
```

Enter enrollment tokens in the hidden prompt. Verify one stable device appears
in Devices/Unassigned; check hostname, OS, addresses and last contact. Stop the
API, observe bounded retries, restart it and verify reconnection without a
duplicate device. Ctrl+C stops foreground mode. Credential rejection should
stop retries until authorized credential replacement. Do not delete local state
or revoke the device without approval. No service or installer is needed for
this milestone. Later VM validation covers LocalService, ACLs, DPAPI sharing,
service stop/reboot, MSI uninstall and signing; see the Windows agent checklist.

## Environment reference and troubleshooting

### Approved local test-password override

The current Windows-local environment explicitly enables
`LINGAASYS_WINDOWS_LOCAL_TEST_PASSWORD_POLICY=true` in the existing restricted,
ignored backend environment file. It permits 6 to 128 Unicode code points and
optional character categories for all local roles, including Super Admin. It does
not change existing hashes or MFA. The validator additionally requires Windows,
development mode, database `lingaasys360` at `127.0.0.1:5432` with dedicated role
`lingaasys360_app`, the psycopg driver without URL query overrides, and only the
approved local frontend origins. Other targets cannot activate this override;
production and privileged opt-out accounts retain the stronger minimum/categories.
The example flag defaults to false; do not copy real credentials into examples.

After restarting the existing launcher, hard-refresh Chrome and open My Account
→ Change Password. The form fetches fresh authenticated policy metadata and must
show **6 to 128 characters**, with optional categories. 128 is an explicit ceiling
for newly set passwords, never silent UI truncation. Existing longer passwords
can still authenticate. See [policy verification](password-policy-refinement.md)
for guards, test evidence and private browser steps. No password change is needed
to activate or inspect the policy.

### Other environment settings

`apps/api/.env.example` is the authoritative variable inventory:
`LINGAASYS_ENVIRONMENT`, `DATABASE_URL`, `ALLOWED_ORIGINS`,
`SECRET_ENCRYPTION_KEY`, session/pending-auth/OTP TTLs and SMTP/TLS settings
all use the `LINGAASYS_` prefix. Agent interval/offline thresholds and artifact
paths are defined in `apps/api/app/core/config.py`. Keep optional SMTP absent
until configured and tested. TLS verification remains enabled.

If npm's PowerShell wrapper is blocked, use `npm.cmd` instead of changing system
execution policy. Missing Python/Node after install usually needs a new terminal.
Occupied ports require inspecting the owner, not terminating arbitrary processes.
Database revision rejection requires checking identity and obtaining migration
approval; startup never repairs it automatically. DPAPI failures require Windows
diagnosis; do not switch to plaintext storage. Never display the real `.env`.
