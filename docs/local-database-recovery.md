# Local database protection and startup

The supported development schema is `9a4e2c7d1b60`. Run `npm run db:check`
from the repository root to check the local `lingaasys360` database using a
read-only transaction. `npm run dev:fullstack` performs this check before
launching either service and never executes Alembic. Uninitialized, behind,
ahead, divergent and unsupported repository revisions fail closed. Connection
errors suppress credentials and exception details.

The revision check is a startup gate, not continuous protection against changes
by another terminal. Keep migrations under a separately approved maintenance
window. Stop existing application writers only with explicit maintenance approval.

## Manual migration: separate approval required

This is documentation only. Do not run the following until the intended target,
verified backup, administrator recovery and maintenance window are approved.
The last documented primary baseline was `e53a7f4b2c19`; PostgreSQL was not
available during D17C, so the live revision remains unverified. Confirm it with
a read-only identity query before any migration. The repository head is the
department-scope revision `9a4e2c7d1b60`. Applying it requires a protected
backup, separate approval and a maintenance window. See
`docs/department-scope-rollout.md`.

```bash
cd /home/administrator/Documents/Lingaasys360/apps/api
.venv/bin/python -B -m alembic current
.venv/bin/python -B -m alembic upgrade 9a4e2c7d1b60
```

Check the configured database identity before the explicit upgrade; `alembic`
itself uses the application configuration. Then run `npm run db:check` from the
repository root and validate health, fresh login and required MFA. Never use
`downgrade` as a routine startup or troubleshooting action.

## Protected backup and recovery rehearsal

`scripts/backup_local_database.py backup` uses PostgreSQL 18 custom-format
`pg_dump`. It accepts only local port 5432, database/role `lingaasys360`, revision
`9a4e2c7d1b60` or its immediate predecessor `e53a7f4b2c19`, and read-only
primary connections. The predecessor is accepted so a protected pre-migration
backup remains possible; the recorded source revision must remain unchanged
throughout the backup. Earlier protected `c82b4e916fa0` archives also remain
eligible for isolated restore. Open write transactions and
write/DDL locks abort the operation. Schema metadata and table counts share the
dump's exported repeatable-read snapshot. The backup is a consistent point in
time; subsequent application writes are outside its recovery point.

Archives live under ignored `.local-backups/lingaasys360/<unique-run>/` with
directory permissions 0700 and file permissions 0600. Each protected directory
retains the archive, SHA-256, source schema/counts, working-tree file hashes and
a separate `configuration/backend.env`. This environment copy contains secrets:
never display, commit, upload or include it in diagnostic output. Keep the exact
matching encryption key; generating a new key cannot decrypt stored values.
The configuration copy is checked against any visible running API key override.

The custom archive preserves object ownership and grants. Protected role and
database metadata record the owner, role attributes, database grants, encoding and
locale required for recovery, without exporting role passwords.
An actual primary recovery must recreate missing owner roles through an approved
operator process and supply protected credentials separately.

The rehearsal uses `scripts/verify_mfa_postgres.py start` to create a fresh
PostgreSQL 18 instance under `apps/api/.venv-test/`. TCP is disabled; a private
Unix socket, port 55432, unprivileged OS user, unique run marker and cluster system
identifier distinguish it from the primary. No primary database exists there.
The test role has no access to the primary instance.

`scripts/backup_local_database.py restore BACKUP_DIRECTORY TEMPORARY_MANIFEST`
validates the archive checksum and verifies the target before restoring into an
empty database. It retains owners/grants, recreating source owner roles as
non-login roles only inside the temporary cluster. Revision, all public columns,
defaults, constraints, indexes, table counts, account policy and factor counts
must match the source snapshot. Only after that comparison does it add temporary
read grants. For a `9a4e2c7d1b60` archive, it also runs read-only SQLAlchemy
model queries with connection guards and dotenv loading disabled. Older
`c82b4e916fa0` and `e53a7f4b2c19` archives are verified against their saved
schema, ownership, ACL and aggregate-count fingerprint; current application-model
queries are skipped because those models require the newer schema. Review the
restore report's `current_model_validation` flag and use a matching historical
source version for any application-level recovery rehearsal of an older archive.
Never point current API code at the older schema or restore an older archive
over the primary without separately approved migration and recovery planning.

`scripts/verify_mfa_postgres.py cleanup TEMPORARY_MANIFEST` verifies the marker,
database, socket, port, data directory, system identifier and process ownership
again, stops only that instance, and removes only its verified private directory.
Sanitized results and the protected backup remain outside the deleted directory.
If an identity check fails, leave resources intact and request investigation.

## Actual recovery: separate approval required

Retain the entire verified backup directory. Check its SHA-256, choose a verified
empty recovery database, recover required owner roles, then use PostgreSQL 18
`pg_restore --single-transaction --exit-on-error` without `--create`. Explicitly
select and verify the target; do not rely on inherited libpq variables. Restore
the matching protected application configuration unchanged, compare schema and
aggregate counts, and obtain approval before replacing a primary database or
restarting services. Fresh login may be necessary because sessions expire.

A rehearsal's restore duration measures database recovery only. Include time for
approval, role/configuration recovery, verification and service startup when
planning a real recovery window. Keep at least one verified archive and protect
it separately from the disposable instance and virtual environment.
