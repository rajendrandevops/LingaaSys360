# Final local stabilization — 2026-10-09

Database backup and restore verification passed. Development startup now checks
revision compatibility and never runs migrations. The primary remains at
`c82b4e916fa0`. Live UI testing requires starting the currently absent API and
frontend; neither service was started, stopped or restarted in this batch.

## A. Backup and restore

Confirmed primary: PostgreSQL **18.6**, cluster **18/main**, loopback port **5432**,
database and connection role **lingaasys360**, revision **c82b4e916fa0**. Source
connections enforced read-only transactions. Writer/open-transaction/DDL checks
passed. No primary records, credentials, account policies or schema were changed.

Protected archive:

`.local-backups/lingaasys360/20261009T183709-e7812f6a/database.dump`

- Custom-format PostgreSQL 18 archive: **111,514 bytes**.
- SHA-256: `e7ffbc82d6907c3fe0bf09b1a3bec2a274edd0d5fd43fedb4d493eb3542e53c2`.
- Dump execution: **0.172 seconds**; restore execution: **0.371 seconds**.
- Backup directories 0700; files 0600; ignored by Git and Prettier.
- Matching backend configuration/encryption material retained privately in a
  separate configuration directory. No secret values were displayed.
- Owner-role and database recovery metadata retained separately, without role
  password exports. Working-tree hashes include tracked and untracked source;
  these hashes are an inventory, not an archive of source files.

The dump and source schema/counts used the same exported repeatable-read snapshot.
Restoration used a new, unprivileged PostgreSQL 18 instance under
`apps/api/.venv-test/pg-mfa-795a9f333d2b`, private Unix socket, port identifier
55432, **TCP disabled**, marker `mfa-test-795a9f333d2b`, system identifier
`7694654020826564019`. It had no primary database. Inherited database settings were
cleared; restore and application connections checked their explicit identities.

Verification matched **37 public tables**, all columns/defaults, **323 constraints**,
**133 indexes**, object owners/ACLs, schema ACLs, migration revision, per-table
counts, account-policy counts and factor-state counts. All constraints were
validated and indexes valid/ready. There were **zero restore errors**. Required
source owner roles were recreated as non-login roles only in the disposable
cluster. Its database identity/role intentionally differed from the source.

Read-only SQLAlchemy model queries on the restored copy returned aggregate counts:
users **1**, departments **0**, employees **0**, devices **0**, sessions **9**.
Session strengths were legacy **6**, password **3**. No real login, factor
verification or session creation was attempted.

Cleanup reverified identity, marker, system identifier, socket, data directory,
PID and OS ownership. Only the temporary postmaster was stopped and only its
verified private directory removed. The archive remains intact; final SHA-256,
private permissions and cleanup checks passed. A final read-only primary check
matched all source schema and aggregate counts and the unchanged revision.

Retained private evidence: `backup.json`, `source-state.json`,
`restore-report.json`, `final-integrity.json`, `RECOVERY.md`, and configuration
recovery files alongside the archive. Sanitized instance lifecycle evidence is
in `apps/api/.venv-test/pg-mfa-results-795a9f333d2b/`. Keep the whole protected
backup directory. Do not delete it with a disposable test directory.

See [recovery instructions](local-database-recovery.md). Actual primary recovery,
role changes and service maintenance require separate approval. The measured
restore time covers this small database only; allow additional time for identity,
configuration, role, schema and application verification. Preserve uncommitted MFA
source separately; the database archive cannot recover missing application code.

## B. Startup migration safety

`scripts/dev.sh` replaces `alembic upgrade head` with
`scripts/check_db_revision.py`, before launching API or frontend. `npm run db:check`
exposes the same check separately. It requires the supported repository head and
database revision to both equal `c82b4e916fa0` and refuses missing, behind, ahead,
unknown, divergent or multiple revisions. Only local development database targets
are accepted. Failures suppress connection details and provide approval/recovery
guidance. The checker never imports Alembic's migration environment or executes DDL.

README and recovery documentation separate normal startup from an explicit,
pinned manual migration command. That command was documented, **not executed**.
The guard is a startup check; it cannot prevent a separately launched migration
or a schema change after startup. Direct `uvicorn` starts bypass the launcher;
follow the README's explicit revision check when starting manually.

## C. Smoke checks

| Check                                                             | Actual result                                                    |
| ----------------------------------------------------------------- | ---------------------------------------------------------------- |
| Primary read-only connectivity and database/revision identity     | PASS                                                             |
| Restored application-model database reads                         | PASS                                                             |
| Health, login, department, employee and device route registration | PASS, isolated app import with dotenv/network/PostgreSQL blocked |
| Live API health at localhost:8000                                 | BLOCKED: connection refused; no listener                         |
| Frontend HTTP accessibility at localhost:5173                     | BLOCKED: connection refused; no listener                         |
| Live authenticated workflow                                       | NOT RUN: no sessions or real records created                     |

Host-level checks confirmed `18/main` remains online. Both development HTTP
listeners were absent at final verification. No command stopped or restarted
existing services. Why those application processes exited was not established.

## D. Tests and checks

| Command / check                                               | Actual result                                                                                                    |
| ------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| Isolated runner: `apps/api/tests scripts/tests`               | PASS: **206 passed**, 0 failed, in **81.53 seconds**; 187 existing backend cases plus 19 new startup-guard cases |
| `node apps/web/tests/authentication.test.mjs`                 | PASS: **9 passed**                                                                                               |
| `node apps/web/tests/settings.test.mjs`                       | PASS: **6 passed**                                                                                               |
| `npm run typecheck`                                           | PASS                                                                                                             |
| `npm run lint`                                                | PASS                                                                                                             |
| Ruff lint: API, new scripts/tests, existing PostgreSQL helper | PASS                                                                                                             |
| Ruff formatting: three new Python files                       | PASS                                                                                                             |
| Repository-wide API Ruff formatting                           | FAIL: **19 existing files** need formatting; 61 files already formatted; unrelated source was left intact        |
| `npm run format:check`                                        | PASS after formatting only the existing PostgreSQL verification Markdown document                                |
| `npm run build`                                               | PASS, Vite 6.4.3 production build                                                                                |
| Python AST parsing / new script imports                       | PASS                                                                                                             |
| `bash -n scripts/dev.sh`                                      | PASS                                                                                                             |
| `git diff --check`                                            | PASS                                                                                                             |
| `npm run db:check` against primary                            | PASS, read-only                                                                                                  |

The isolated runner disables dotenv loading and PostgreSQL/network connections;
the existing fixtures restrict SQLAlchemy to in-memory SQLite. The PostgreSQL
concurrency suite was not rerun on the restored business database. Earlier **34**
passing concurrency cases remain historical evidence, not a new result here.
No packages were installed or updated. Test XML is retained in ignored
`apps/api/.venv-test/local-stabilization-tests.xml`.

## E. Files changed in this batch

- `.gitignore` — protect local backup directory.
- `.prettierignore` — exclude private backups and virtual/test environments.
- `package.json` — add read-only `db:check`.
- `scripts/dev.sh` — remove implicit migrations and add revision gate.
- `scripts/check_db_revision.py` — guarded read-only compatibility checker.
- `scripts/tests/test_db_revision.py` — 19 isolation, mismatch and safe-error cases.
- `scripts/backup_local_database.py` — protected backup and guarded restore verification.
- `README.md` — safe startup and migration guidance.
- `docs/local-database-recovery.md` — backup/configuration/restore and manual migration instructions.
- `docs/local-stabilization.md` — this sanitized report.
- `docs/mfa-postgresql-verification.md` — Markdown formatting only; historical results unchanged.

Earlier uncommitted application/MFA/frontend/migration files remain intact. No
authentication, department authorization, agent or Jenkins implementation was
changed in this batch. The new migration was neither applied nor downgraded.

## F. Remaining blockers

Live health/frontend/manual browser verification awaits development startup.
Repository-wide Python formatting has existing drift. The verified backup covers
one point in time, not later writes; retain it privately and arrange another
backup when further data changes need protection. The startup gate does not
replace explicit migration approval or continuous operational monitoring.

## G. Manual Department → Employee testing

**Database and code are ready for manual local testing after startup; the UI is
not currently accessible.** The next manual command from the repository root is:

```bash
npm run dev:fullstack
```

This command now checks compatibility without migrating. If existing services
occupy either port, it refuses startup; do not stop them without maintenance
approval. Once API health and the frontend URL are reachable, sign in with the
existing authorized administrator and perform Department → Employee testing
manually. No real credentials or records were created/reset by this verification.
