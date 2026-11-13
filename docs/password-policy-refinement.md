# Windows development password policy refinement

## Current Windows-local Super Admin override

The later Priority 1 request explicitly approves the six-character test policy
for the existing local Super Admin too. This section supersedes the role-only
local rules in the original phase report below; production remains strong.

Root cause: the previous implementation deliberately retained the 14-character,
four-category privileged rule. It was not a password-hash or PostgreSQL failure.
My Account also depended on policy metadata cached with the account payload.

`LINGAASYS_WINDOWS_LOCAL_TEST_PASSWORD_POLICY=true` is now enabled only in the
existing restricted, Git-ignored `apps/api/.env`. The override activates only if
all these conditions hold:

- Windows host, environment exactly `development`, and explicit opt-in flag.
- Database driver `postgresql+psycopg`, host `127.0.0.1`, port `5432`, database
  `lingaasys360`, dedicated role `lingaasys360_app`, and no URL query overrides.
- Nonempty frontend origin list limited to `http://127.0.0.1:5173` and
  `http://localhost:5173`.

With those guards satisfied, all local roles, including Super Admin, use the
development minimum (default **6**) and **128 Unicode code points maximum**.
Character categories are optional; spaces and Unicode are allowed. Common,
identity/organization-name, whitespace-only and invalid-Unicode rejections remain.
128 is an explicit new-password resource/security ceiling, not an Argon2 hashing
limit or a claim of unlimited support. Inputs are rejected above the ceiling,
never silently truncated; existing longer hashes still authenticate unchanged.

The opt-in defaults to false. If any guard fails, privileged accounts retain
14+ characters and their existing categories. Production/staging cannot activate
the override merely by setting the flag. Ordinary development/test accounts
retain their existing relaxed policy. Changing configuration needs an API restart;
password changes themselves commit immediately without a restart.

`GET /api/v1/auth/password-policy` returns the authenticated user's freshly
computed effective rules with `Cache-Control: no-store`. My Account fetches it
on entry rather than trusting stale login metadata. The password submit control
waits for successful policy loading; failure does not silently select wrong rules.
Creation, administrator reset, required password change, bootstrap and account
payloads still use the same central validator. Mandatory root MFA, fresh security
authentication, password verification, hashing, session revocation and audit
behavior are unchanged. No login page or stylesheet changes were needed.

Verification of this fix:

- **495 backend/agent tests passed**, including opt-in boundaries for disabled
  flag, production/staging/test mode, non-Windows, wrong database/role/host/port,
  query overrides, driver and origin mismatches; 14 deprecation warnings remain.
- **90 frontend tests passed**, TypeScript/ESLint/build/targeted Ruff and formatting
  passed. A regression fetches changed policy metadata rather than reusing it.
- **40 PostgreSQL checks passed**. Successful ordinary and root-specific password
  commits/reloads used verified connection-private temporary tables only, never
  the real user table. Existing direct-route persistence checks do not substitute
  for MFA dependency testing; HTTP and browser fixtures cover that separately.
- Real Chrome against isolated FastAPI fixtures passed ordinary and Super Admin
  password-change flows. The root test deliberately supplied stale 14-character
  account metadata, observed fresh six-character requirements, rejected too-short
  and mismatched values, changed a fixture password, revoked prior sessions,
  rejected the old password and required MFA for subsequent login. A separate
  opt-out run retained the strong privileged policy.
- The restarted local API advertises the six-character policy. A separate
  read-only check verified the existing active root's effective policy, mandatory
  MFA and verified TOTP enrollment without selecting secrets. The user confirmed
  the existing signed-in Chrome Account page shows **6 to 128; categories optional**.
  No real password change was submitted or claimed.

Files for this follow-up: `apps/api/app/core/{config,security}.py`,
`apps/api/app/domains/auth/router.py`,
`apps/web/src/components/AdministrationPage.tsx`,
`apps/web/src/lib/api/client.ts`, `apps/web/tests/authentication.test.mjs`,
`apps/api/tests/test_windows_local_password_policy.py`,
`apps/api/tests_windows_postgres/test_password_persistence.py`,
`scripts/verify_password_fixture_browser.py`, password/development documentation,
and the nonsecret ignored local configuration flag. UI roadmap implementation
remains deferred. No accounts, credentials, MFA settings or live records changed;
no migration, agent installation, commit or push occurred.

Browser steps:

1. Open `http://127.0.0.1:5173/#/account?section=password` in the signed-in browser;
   press Ctrl+Shift+R. If signed out, sign in privately and complete MFA normally.
2. Confirm **Use 6 to 128 characters** and **Character categories are optional**.
   No password submission is needed to verify the corrected requirements.
3. Only when you personally intend a change, enter the current password, choose a
   permitted new password, repeat it exactly, and click Change Password. All
   sessions will be revoked; sign in with the new password and mandatory MFA.
   This implementation did not perform that live-account action.

## Original role-aware phase report

Validated October 15, 2026. Existing accounts, passwords, MFA, UI styling and
database schema were preserved. No migrations, live fixture accounts, credential
resets, commits, pushes or agent deployments were performed.

## Origin and effective rules

Previously `core/security.py` and `lib/password-policy.ts` independently enforced
14 characters plus all four ASCII categories for every newly set password, with
no maximum. These rules were used by bootstrap, creation, administrator reset,
required first-login change and self-service Change Password.

| Target                                                                              | Minimum        | Maximum         | Categories                                                       |
| ----------------------------------------------------------------------------------- | -------------- | --------------- | ---------------------------------------------------------------- |
| Ordinary development/test account                                                   | 6 code points  | 128 code points | Optional                                                         |
| Super Admin, administrative/management roles or custom write/export/configure roles | 14 code points | 128 code points | Uppercase ASCII, lowercase ASCII, ASCII digit, ASCII punctuation |
| Any account in other environments                                                   | 14 code points | 128 code points | Existing strong category requirements                            |

Privilege derives from the Super Admin flag, role names containing `admin` or
`manager`, or any granted permission whose operation is other than `view`/`read`.
Thus Department Manager stays strong; Auditor / Read Only is an ordinary role in
development. Multiple roles use the strongest applicable policy. A custom role
cannot obtain relaxed rules while granting write privileges.

`LINGAASYS_DEVELOPMENT_PASSWORD_MIN_LENGTH` defaults to 6 (range 6–128).
`LINGAASYS_PRIVILEGED_PASSWORD_MIN_LENGTH` defaults to 14 (range 14–128).
The relaxation applies only when environment is exactly `development` or `test`.
Deployment configuration is not modified by this task. Account hashes and role
assignments remain in PostgreSQL; environment configuration selects policy only.
Changing policy configuration requires an API restart; changing a password does not.

All forms receive effective policy metadata from the API. Missing browser metadata
falls back to strong rules; the API always recomputes policy from stored roles.
Promotion to stronger rules sets the existing required-password-change flag and
invalidates old sessions before privileged access is possible.

Both policies permit spaces and Unicode. Whitespace-only input and lone Unicode
surrogates are rejected. Length counts Unicode code points, not UTF-8 bytes or
JavaScript UTF-16 code units. Argon2id hashes the exact input; no trimming,
normalization or truncation occurs. Excessive new passwords receive an error.
Existing longer hashes still authenticate; they are not reset automatically.

The existing local common-pattern blocklist and identity/organization checks are
retained, with common numeric passwords added. This is a limited local blocklist,
not a comprehensive breached-password corpus or remote breach lookup. Passwords
are not sent to an external service.

Current password confirmation, exact new/confirmation matching, fresh security
authentication, mandatory Super Admin MFA, hashing, authorization, rate limiting,
audit events and session security generations retain their existing flows.

## Changed files

- `apps/api/app/core/config.py`: bounded minimum settings.
- `apps/api/app/core/security.py`: role/environment policy, maximum and local common checks.
- `apps/api/app/domains/auth/service.py`: effective policy in account payloads.
- `apps/api/app/domains/auth/router.py`: both password-change flows and bootstrap policy metadata.
- `apps/api/app/domains/admin/router.py`: create/reset policy, role metadata, stronger-policy promotion gate.
- `apps/web/src/lib/password-policy.ts`: metadata-aware validation and helper text.
- `apps/web/src/lib/api/client.ts`: policy types and in-memory pending-account context.
- `apps/web/src/components/AdministrationPage.tsx`: create/reset/Change Password hints and validation.
- `apps/web/src/components/AuthPreview.tsx`: bootstrap/required-change policy consumption; login design unchanged.
- `apps/api/tests/test_password_policy.py`: maximum and legacy-hash regression updates.
- `apps/api/tests/test_role_password_policy.py`: roles, environments, promotion, persistence, revocation and invalid inputs.
- `apps/api/tests_windows_postgres/test_password_persistence.py`: real PostgreSQL private-table commit/reload checks.
- `apps/web/tests/password-policy.test.mjs`: ordinary/strong boundaries and Unicode regressions.
- `apps/web/tests/account-ux.test.mjs`: policy helper test doubles.
- `apps/web/tests/authentication.test.mjs`: accurate required-change regression description.
- `scripts/verify_password_fixture_browser.py`: real Chrome checks against isolated fixtures.
- `docs/authentication-architecture.md`, this report and `docs/ui-completion-checklist.md`.

## Test evidence

- 472 backend and agent regression tests passed; 14 existing-style Starlette
  HTTP 422 constant deprecation warnings remain.
- 40 Windows PostgreSQL checks passed. Password creation/reset/change used real
  commits in connection-private temporary ORM tables. `public` was excluded from
  the search path and each relation's temporary namespace was verified. Existing
  accounts and records were never written. Fixtures disappear on connection close.
- 89 frontend tests passed; TypeScript, ESLint, targeted Ruff checks and Vite build passed.
- Real Chrome exercised required first-login change, ordinary Account helper,
  common-password rejection, confirmation mismatch, incorrect current password,
  successful change, revoked-session redirect, old-password rejection and
  new-password login. A Super Admin fixture completed mandatory MFA and retained
  the strong rule without changing its password. Create User helper text changed
  with the selected ordinary/Administrator role; Reset Password displayed the
  target account's six-character policy. Those dialogs were inspected and canceled.
- Live frontend, API health and frontend-to-API health proxy returned HTTP 200
  after restarting the owned development launcher. Schema remained `9a4e2c7d1b60`.

The PostgreSQL test covers production route/service persistence using direct
function calls; API authentication/dependency enforcement is covered separately
by isolated HTTP regressions and Chrome. It does not claim full live-account
credential rotation or cross-process durability of disposable temporary tables.

## Private browser verification

1. Open `http://127.0.0.1:5173/#/login` and sign in normally, completing MFA.
2. Open the account menu → My Account → Change Password. Your Super Admin must
   show **14 to 128**, including the retained category instructions.
3. To inspect ordinary policy without creating anyone, open User Management →
   Create User, select **Auditor / Read Only**, and check **6 to 128**, with
   optional categories. Selecting Administrator must switch the helper to 14.
   Cancel the dialog.
4. With an already authorized ordinary test account, open My Account → Change
   Password. Confirm the six-character helper, matching confirmation and current
   password requirement. Submitting Save/Change Password changes that account:
   perform this step only when you intend a password change, then sign in with
   the new password and confirm older sessions are rejected. Do not use your
   Super Admin for this ordinary-policy check.
5. An authorized administrator can inspect an ordinary user's Reset Password
   dialog for the same effective helper and cancel without changing credentials.

No production or Kali services/settings were accessed. No agent was installed.
