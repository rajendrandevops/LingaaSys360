# Mandatory MFA implementation and rollout

Batch 2B-2.1 PostgreSQL verification is now complete: **34 disposable PostgreSQL
cases and 187 isolated backend regression cases passed**. The temporary PostgreSQL
instance and all test credentials were removed after identity-checked cleanup.
See [the PostgreSQL verification report](mfa-postgresql-verification.md) for isolation,
concurrency, migration and rollout evidence. The primary migration remains unapplied;
primary deployment and real account changes still require separate approval.

Batch 2B-2 changes local source code only. Migration `c82b4e916fa0` follows
`3e71c9d2a6b4`; it has not been applied to a development or production database.

## Authentication contract

Login returns the existing `data` envelope. Only `authentication_state=authenticated`
includes an `access_token`. A password-change, enrollment, or second-factor challenge
includes `pending_token`, an expiry, and no application access token.

| Current account state                                          | Password-verified response       |
| -------------------------------------------------------------- | -------------------------------- |
| Password change/expiry required                                | `password_change_required`       |
| Required MFA, no enrolled factor                               | `two_factor_enrollment_required` |
| Active verified TOTP, mandatory or voluntary                   | `second_factor_required`         |
| Optional MFA, no enrolled factor                               | `authenticated`                  |
| Unsupported method, inconsistent factor state, unusable secret | HTTP 409 `mfa_recovery_required` |

`POST /auth/challenge/password` consumes its challenge and returns the next required
step. `POST /auth/challenge/totp/start` starts or replaces the pending setup secret
bound to this challenge. Repeated starts are idempotent; `restart: true` explicitly
replaces the pending secret. `POST /auth/challenge/totp/verify` confirms the setup and
atomically consumes the challenge, records MFA strength, and issues a session.
`POST /auth/challenge/totp/cancel` consumes the challenge and clears this setup;
it never clears the administrator's requirement. Sign in again to restart.

`POST /auth/challenge/verify` accepts a current TOTP or a one-use recovery code in
`XXXXXXXX-XXXXXXXX` format. Provisioning/recovery secrets and pending tokens stay
in browser memory. A refresh during a pending challenge requires a new sign-in.
Completed browser sessions now use an HttpOnly cookie and survive refresh while
valid; see [session stabilization](session-settings-stabilization.md).

## Security state

User, challenge and session security generations bind authentication evidence to
current account security. Sessions additionally record `password`, `mfa`, or
legacy/unknown strength. Every application API using the session dependency checks
current policy, factor consistency, password expiry and generation. Pending tokens
cannot authorize these APIs. All legacy sessions and challenges fail closed.

Account row locks serialize authentication and security mutations on PostgreSQL.
TOTP counters and recovery-code usage also use conditional database updates.
Successful consumption, recovery changes and session creation commit together.
Failed session creation rolls those changes back. TOTP setup confirmation is
single-use; it cannot regenerate recovery codes without starting a new setup.

Challenges expire according to the configured challenge TTL and allow five failed
verification attempts. Restarting setup does not reset a challenge's attempt count.
Authenticated setup/disable failures also have a session-level limit; exhausting
it requires sign-in again. Account-wide/distributed abuse limits remain future work.

Voluntary enrollment leaves `two_factor_required` unchanged but still enforces TOTP
on every new login. Reset/cancel/administrator factor disable preserve that policy.
Mandatory self-service disabling is rejected. Replacement leaves the current factor
and recovery codes usable until confirmation, then invalidates other sessions and
challenges. The session that verified a voluntary setup/replacement is retained
with fresh generation and MFA strength; optional factor disable retains only its
confirming session with password strength.

## Approval and rollout gates

1. Separately approve a disposable PostgreSQL database. Verify migration upgrade,
   downgrade and row-lock races: same challenge twice; same TOTP across challenges;
   same recovery code twice; setup versus reset; login versus policy change.
2. Review active account policy, factor consistency and encryption-key availability
   through an approved local operator process. Do not print secrets. Resolve legacy
   email/unsupported or unreadable-factor accounts using authorized administrator
   reset or the protected local root recovery procedure. No automatic password-only
   conversion is allowed. Verify at least one administrator's recovery access.
3. Obtain separate approval before changing any primary schema or account policy.
   Coordinate application downtime, an approved backup and migration deployment;
   old application workers must not serve requests during rollout. Upgrade the schema
   before starting the new application. All pre-upgrade sessions/challenges require
   sign-in again; unbound old setup must be restarted.
4. Confirm required unenrolled users reach setup, verified users reach second-factor
   verification, and administrator recovery works. MFA confirmation codes cannot be
   reused for login; use a recovery code or wait for the next authenticator period.

Root recovery remains `app.cli.reset_super_admin_2fa`: it requires exactly one active
root account and optionally checks the expected username. It revokes sessions and
challenges and preserves the current MFA policy. It must only be invoked by an
approved operator against the intended database; it was not invoked against real
accounts during this batch. Managed-user recovery retains existing backend RBAC
and root-account protection.

## Rollback and limitations

The downgrade invalidates sessions/challenges before removing security columns.
Downgrading application code reintroduces the old MFA vulnerabilities, so rollback
is not a safe security remedy. Keep sign-in unavailable until an approved secure
recovery plan is ready. Never roll back to old live workers with issued new sessions.

SQLite tests verify contracts and transaction rollback, not PostgreSQL concurrency,
DDL execution, SMTP delivery or browser interaction. Offline DDL rendering does not
replace applying the migration to a disposable database. Previously consumed TOTP
steps before deployment are unknown; the new replay ledger starts when the new code
accepts a code. Database locks, distributed abuse protection, browser/XSS resistance
and end-to-end interaction need independent verification before deployment.

## Local verification results

Verification used Python 3.14.7, pytest 8.4.2, HTTPX 0.28.1 and Ruff 0.16.10
in the existing ignored `apps/api/.venv-test`. No packages were installed or updated.
Backend tests disable dotenv before application/database imports, reject non-memory
SQLite connections and PostgreSQL, and additionally block network/Psycopg connections
through the verification runner. The original API package inventory was unchanged.

- Complete isolated backend suite: **187 passed**, zero failures/errors/skips.
- New mandatory-MFA regression cases: **41 passed**, included in that total.
- Existing validation-redaction cases: **39 passed**, included in that total.
- Frontend tests: **15 passed** (9 authentication and 6 existing Settings/UI cases).
- TypeScript, ESLint, Prettier, production build, targeted Ruff and Git whitespace: **PASS**.
- Python syntax: **PASS** for all 12 Batch 2B-2 Python files.
- PostgreSQL offline DDL rendering: **PASS**, 12 upgrade and 14 downgrade statements,
  using installed Alembic 1.20.0 and a `MockConnection`; neither script was applied.
- PostgreSQL migration execution and concurrency tests: **NOT RUN**, pending separate
  approval for a disposable database. Browser end-to-end interaction: **NOT RUN**;
  frontend regression coverage uses isolated client tests and server rendering.

Result XML and offline SQL artifacts are in the ignored test environment. Repeat
backend tests locally with `apps/api/.venv-test/bin/python
apps/api/.venv-test/run_isolated_tests.py apps/api/tests` from the repository root.
Run frontend tests individually with `node apps/web/tests/authentication.test.mjs`
and `node apps/web/tests/settings.test.mjs` to see their individual case counts.

## Files changed in Batch 2B-2

Earlier Batch 1 and Batch 2B-1 changes are preserved and excluded from this list.

- `apps/api/app/cli/reset_super_admin_2fa.py`
- `apps/api/app/domains/admin/router.py`
- `apps/api/app/domains/auth/dependencies.py`
- `apps/api/app/domains/auth/recovery.py`
- `apps/api/app/domains/auth/router.py`
- `apps/api/app/domains/auth/schemas.py`
- `apps/api/app/domains/auth/service.py`
- `apps/api/app/domains/auth/state.py` (new)
- `apps/api/app/models/entities.py`
- `apps/api/migrations/versions/c82b4e916fa0_authentication_security_state.py` (new)
- `apps/api/tests/test_hardening.py`
- `apps/api/tests/test_mandatory_mfa.py` (new)
- `apps/web/src/components/AdministrationPage.tsx`
- `apps/web/src/components/AuthPreview.tsx`
- `apps/web/src/components/Settings.tsx`
- `apps/web/src/lib/api/client.ts`
- `apps/web/src/lib/authentication.ts` (new)
- `apps/web/tests/authentication.test.mjs` (new)
- `docs/authentication-architecture.md`
- `docs/mandatory-mfa-rollout.md` (new)
