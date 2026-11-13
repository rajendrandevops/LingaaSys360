# LingaaSys360 V2

LingaaSys360 V2 is a local full-stack foundation for workforce administration
and future, authorized endpoint monitoring. This phase includes the React administration console, enforced authentication
state machine, and PostgreSQL-backed administration domains. A development
endpoint agent supports authorized enrollment, basic inventory and heartbeats.
It does **not** include endpoint activity collection, screenshots, USB collection,
browser interception, Live View streaming, or production deployment. SMTP is
available only after a real local configuration test succeeds.

## Requirements

For native Windows 11 setup and recovery, follow
[Windows development](docs/windows-development.md). The Windows launcher is
`npm run dev:windows`; its database check is `npm run db:check:windows`.
See [verified Windows recovery results](docs/windows-recovery-results.md) for
live application and agent validation, retained test resources and limitations.

- Node.js 20 or newer and npm
- Python 3.12
- PostgreSQL 15 or newer
- Git and VS Code (recommended)

## 1. Configure PostgreSQL

Create a local database and user using your normal PostgreSQL administration
tool. Copy the safe template:

```bash
cp apps/api/.env.example apps/api/.env
```

Edit the local apps/api/.env with your database URL and a private Fernet key
in LINGAASYS_SECRET_ENCRYPTION_KEY. The local npm run db:setup helper generates
both secrets without displaying them. The environment file is ignored by Git.
Never place production or SMTP credentials in this repository.

Server-managed SMTP/Zimbra can be supplied with `LINGAASYS_SMTP_*` variables
in a protected server environment file. When those variables form a complete
valid SMTP configuration, they are authoritative and the Administration UI
shows SMTP as read-only server-managed configuration. Use placeholders only in
repository examples; real SMTP passwords must never be committed.

## 2. Start the API

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e 'apps/api[dev]'
cd apps/api
../../.venv/bin/python -B ../../scripts/check_db_revision.py && \
  uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for the local OpenAPI interface. On first
use, `#/login` shows the one-time administrator bootstrap form. Bootstrap
closes after the first user is created; there are no default credentials.

## 3. Start the web application

In a second terminal, from the repository root:

```bash
npm install
npm run dev
```

Open the Vite URL, normally `http://127.0.0.1:5173/`. The web client defaults
to `http://127.0.0.1:8000/api/v1`. Override it only for local development with
`VITE_API_BASE_URL`.

## Checks

```bash
npm run check
.venv/bin/ruff check apps/api
.venv/bin/pytest apps/api/tests
```

Check migration compatibility without changing the database:

```bash
npm run db:check
```

Normal startup never runs migrations. A missing, older, newer, divergent or
unsupported revision refuses startup. Follow
[local database recovery and migration approval](docs/local-database-recovery.md)
before any explicit migration. Upgrade/downgrade rehearsals belong only in a
verified disposable PostgreSQL instance, never the primary development database.

## Repository structure

- `apps/web/`: React 19, TypeScript, Vite, product shell, and API client.
- `apps/api/`: FastAPI, SQLAlchemy models, Alembic, modular domains, tests.
- `docs/architecture.md`: data flow, module boundaries, and deferred work.
- `docs/authentication-architecture.md`: enforced password/TOTP/Email OTP flow.
- `docs/monitoring-boundary.md`: privacy-conscious agent/data boundary.

The repository is local and has no configured deployment workflow. Do not
connect it to V1, production databases, real employee data, or production
servers.

## Start the local full stack after reboot

PostgreSQL must be installed and running on this computer. The development
launcher does not install packages or start a system service; it checks the
PostgreSQL prerequisite, checks the database revision using a read-only
connection, starts FastAPI, checks its health endpoint, then starts Vite. Press
Ctrl+C once to stop both development processes.

One-time PostgreSQL setup on Ubuntu (choose your own local database password):

```bash
sudo apt install postgresql postgresql-client
sudo systemctl enable --now postgresql
sudo -u postgres psql
```

At the PostgreSQL prompt, create a dedicated development role and database:

```sql
CREATE ROLE lingaasys LOGIN;
\password lingaasys
CREATE DATABASE lingaasys360 OWNER lingaasys;
\q
```

Copy `apps/api/.env.example` to `apps/api/.env` and replace the database URL
placeholders with that local role, password, host, and database. Copy
`apps/web/.env.example` to `apps/web/.env.local` if you need to customize the
frontend API address. Both real environment files are ignored by Git. Keep
credentials in those files only; URL-encode reserved characters in the
database password.

Install project dependencies once, then start the stack after a reboot with:

```bash
cd /home/administrator/Documents/Lingaasys360
npm run dev:fullstack
```

The browser URLs are `http://127.0.0.1:5173/#/login` and
`http://127.0.0.1:8000/api/v1/health`. The initial setup form lets you choose
the first Super Administrator username and password. The launcher will stop
with a clear prerequisite message if PostgreSQL, the local environment file,
or installed project dependencies are missing.
