# Batch 2B-2.1 — Isolated PostgreSQL MFA verification

Verified locally on 2026-10-09. **GO to the primary-rollout approval checkpoint;
primary deployment is not authorized or performed.** No authentication implementation
defect was found in the executed cases. All test resources were cleaned up.

## A. Temporary-instance isolation

The harness used `/usr/lib/postgresql/18/bin` exclusively: PostgreSQL **18.6**,
running as OS user `administrator`, UID **1000**, not root. A fresh cluster was
initialized under the Git-ignored `apps/api/.venv-test/pg-mfa-3ae3d08df88b`.
Its data directory and Unix socket were private to that directory; TCP listening
was disabled. Socket permissions and the enclosing directory were **0700**.
The socket port identifier was **55432**; no TCP listener was opened.

Database and role were both `lingaasys360_mfa_test`. The role had no superuser,
database-creation, role-creation, replication or bypass-RLS privileges. PUBLIC
database privileges were revoked inside the temporary instance; the test role
could not connect to its maintenance database. The primary database did not exist
in this instance. No primary database connection was made by this verification.

Fresh passwords and encryption material existed only in a **0600** manifest inside
the private disposable directory and in test-process memory. They were not printed
or retained in the results. Inherited `PG*`, `DATABASE_URL`, `LINGAASYS_*`, alternate
SQLAlchemy configuration and pytest options were cleared. Dotenv loading was
disabled before application/database imports and explicitly rejected by a guard.

Before migration, connections were restricted to the exact test database, role,
private socket and port. Connection/checkout checks asserted the live identity,
PostgreSQL major version and database/cluster run marker. Cleanup additionally
verified the cluster system identifier, data directory, disabled TCP listening,
postmaster PID, command line and OS ownership. Unexpected identities fail closed.

The existing `18/main` cluster remained online on port 5432 with owner `postgres`
and data directory `/var/lib/postgresql/18/main`. It was not restarted or modified.
This final observation used `pg_lsclusters`, without connecting to the primary DB.

## B. Migration results

| Operation / property                                                                                          | Actual result |
| ------------------------------------------------------------------------------------------------------------- | ------------- |
| Fresh database: complete seven-revision chain to `c82b4e916fa0`                                               | PASS          |
| Head downgrade to previous revision `3e71c9d2a6b4`                                                            | PASS          |
| Synthetic legacy users, session, challenge and verified factor inserted at previous revision; upgrade to head | PASS          |
| Security-generation, authentication-strength and attempt-count defaults / nullability                         | PASS          |
| Nullable setup bindings / expiry / replay counter; timezone-aware expiry                                      | PASS          |
| Both new setup foreign keys reject nonexistent referenced objects                                             | PASS          |
| Legacy authentication session and challenge rejected after upgrade                                            | PASS          |
| Administrator's mandatory-MFA policy and verified encrypted factor retained                                   | PASS          |
| Downgrade revokes sessions and consumes challenges before removing columns                                    | PASS          |
| Re-upgrade restores schema without reviving revoked authentication state                                      | PASS          |

The upgrade/downgrade cycle was repeated during full test reruns on disposable data.
No migration file was changed, and no primary migration was applied.

## C. PostgreSQL regression matrix

The final dedicated suite executed **34 cases: 34 passed, 0 failed, 0 errors,
0 skipped**, in **8.46 seconds**. Concurrent tests used separate real PostgreSQL
connections, and asserted observed lock contention before releasing the blocker.
They call production route/service functions and the session dependency in process;
they do not replace the locking, verification, consumption or commit logic.

| Case group                                                                                  | Cases | Security property verified                                                                             |
| ------------------------------------------------------------------------------------------- | ----: | ------------------------------------------------------------------------------------------------------ |
| Migration/schema/defaults/rollback constraints                                              |     4 | Legacy state fails closed; factor/policy preserved; both binding FKs enforced                          |
| Double redemption of one challenge                                                          |     1 | Exactly one consumed challenge and one MFA-strength session                                            |
| Same recovery code / same TOTP across different challenges                                  |     2 | Exactly one session; one durable consumption; replay rejected                                          |
| Concurrent and repeated enrollment confirmation                                             |     1 | One session, one generation increment and exactly one set of 10 recovery hashes                        |
| Verification/enrollment racing reset or policy mutation                                     |     4 | Stale challenge rejected or newly issued session subsequently invalidated                              |
| Deterministic verification-first and mutation-first transaction orders                      |     4 | Both legal serializations enforce the resulting security policy                                        |
| Password-only session creation racing mandatory-policy enablement                           |     1 | No surviving password-only session after mandatory enrollment becomes required                         |
| Injected session-insert failure: TOTP / recovery / enrollment                               |     3 | Security consumption and enrollment changes roll back; retry succeeds                                  |
| Actual PostgreSQL session FK failure (`23503`): TOTP / recovery / enrollment                |     3 | Database failure leaves no session, consumed challenge, used code or generation change; retry succeeds |
| Eight concurrent failures: verification / enrollment                                        |     2 | Five failures recorded, three rejected at the limit, no session issued                                 |
| Challenge expiration while blocked on account lock                                          |     1 | Expiration rechecked after waiting; neither contender issues a session                                 |
| Pending token against session dependency                                                    |     1 | Rejected with no application session                                                                   |
| Nonprivate socket, unexpected port/database/user/service/connection string, explicit dotenv |     7 | Rejected before driver connection or dotenv read                                                       |

## D. Existing backend security regression

The original SQLite-isolated runner executed the complete backend suite:
**187 passed, 0 failed, 0 errors, 0 skipped**, in **48.77 seconds**. This includes
the 39 validation-redaction cases and 41 mandatory-MFA cases. That runner blocks
PostgreSQL and network connections; its existing fixture rejects non-memory SQLite.
The PostgreSQL suite lives outside `tests/`, so their conflicting database guards
are never loaded in the same process.

Targeted Ruff lint and formatting checks, Python syntax parsing and Git whitespace
checks: **PASS**. Imports were exercised by both successful suites. Frontend checks
were not rerun in this batch; frontend code was not changed.

Packages were not installed or updated. Test Python was **3.14.7**, pytest **8.4.2**,
Psycopg **3.3.6**, SQLAlchemy **2.1.4**, FastAPI **0.143.0**, Ruff **0.16.10**.
Guarded migration subprocesses used installed Alembic **1.20.0** in the existing API
virtual environment; that environment was not modified.

## E. Defects and intermediate results

No production authentication or migration defect was discovered. The first run had
**18 passed / 1 failed** because the test observer reused a cached PostgreSQL
statistics snapshot and missed some waiting workers. Using autocommit for observation
fixed the harness; the targeted case passed, then the expanded complete suite passed.
No security assertion was weakened or deleted.

Preparation also corrected private Unix-socket URL encoding and a startup-harness
variable after guards rejected the attempt. The sandbox initially prevented Unix
socket binding; approved escalation allowed only the disposable instance operation.
Automatic approval review rejected an initial guard test that explicitly named the
primary connection target. No tests executed in that rejected call. The revised case
uses a nonexistent test socket and verifies rejection without targeting the primary.

## F. Files changed in this batch

- `scripts/verify_mfa_postgres.py` — guarded lifecycle, dotenv/connection isolation,
  migration entry point, pytest entry point, evidence and identity-checked cleanup.
- `apps/api/tests_postgres/conftest.py` — separate guarded PostgreSQL fixtures.
- `apps/api/tests_postgres/test_00_migrations.py` — real DDL and legacy migration tests.
- `apps/api/tests_postgres/test_10_mfa_concurrency.py` — durable MFA race, rollback,
  expiry, attempt-limit and isolation assertions.
- `docs/mfa-postgresql-verification.md` — this report.
- `docs/mandatory-mfa-rollout.md` — link to completed PostgreSQL verification.

Earlier uncommitted changes remain intact. No application, migration, frontend,
dependency, environment-secret or monitoring-agent source was changed in this batch.

## G. Cleanup and retained evidence

Cleanup rechecked both administrative and test connection identities plus the unique
run marker/system identifier. It stopped only the verified temporary postmaster,
confirmed the PID and `postmaster.pid` were absent, rejected symlink/shared/unresolved
deletion targets, and removed only `pg-mfa-3ae3d08df88b`. Removal also discarded all
temporary credentials, encrypted test material, database records and raw server logs.

Sanitized results remain outside that deleted directory, in the ignored workspace:

- `apps/api/.venv-test/pg-mfa-results-3ae3d08df88b/isolation.json`
- `apps/api/.venv-test/pg-mfa-results-3ae3d08df88b/migrations.json`
- `apps/api/.venv-test/pg-mfa-results-3ae3d08df88b/postgres-tests.xml`
- `apps/api/.venv-test/pg-mfa-results-3ae3d08df88b/backend-regression.xml`
- `apps/api/.venv-test/pg-mfa-results-3ae3d08df88b/postgres-tests-first-run.xml`
- `apps/api/.venv-test/pg-mfa-results-3ae3d08df88b/cleanup.json`
- Non-secret initdb/start/stop command logs.

## H. Primary rollout risks and requirements

This is functional and concurrency verification on a small disposable dataset, not
a primary database backup/restore rehearsal or a workload/DDL-duration benchmark.
DDL requires locks; assess primary size, active transactions, backup/restore readiness
and the deployment window before applying it. Coordinate workers so old authentication
code never serves requests with the new schema. Expect legacy sessions and challenges
to require sign-in again and old unbound setup to restart.

Review unsupported/unreadable existing factors through an approved operator process
and verify administrator recovery access before deployment. No real account, factor,
encryption key or account policy was inspected or changed by these tests. Downgrading
schema revokes authentication state; restarting the old vulnerable implementation
remains unsafe. Distributed abuse limits, worker/network-level end-to-end behavior,
browser interaction and production load remain outside this verification.

## I. Recommendation / next approval checkpoint

**GO for review and separate approval of a coordinated primary-development rollout.**
This does not mean an unconditional production readiness sign-off. **NO-GO for applying
anything to the primary database under the current authorization.** Obtain a separate
approval covering the backup/recovery plan, deployment window, administrator recovery
checks, primary migration and post-deployment verification. No department authorization
work or real MFA policy changes have begun.
