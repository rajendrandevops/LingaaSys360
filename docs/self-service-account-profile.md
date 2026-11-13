# Self-service account profile

Use the existing website at <http://127.0.0.1:5173/#/account>. No terminal,
credential file or account recovery is needed to edit your own profile.

1. Sign in normally with your current username, password and MFA. Username
   changes require an MFA-authenticated Super Admin login within five minutes.
2. Click the sidebar account name, **My Account**, then **Profile**.
3. Set **Edit Username** to `admin` and **Edit Display Name** to `Super Admin`.
4. When changing the username, enter **Current Password** privately.
5. Click **Save Changes**. A username change signs out all existing sessions.
6. Sign in again as `admin` with the same password and authenticator. The sidebar
   uses the saved display name and unchanged role.

If only the display name changes, the session remains valid and the sidebar
updates immediately. If the API requests fresh authentication, use the existing
sidebar **Sign Out**, sign in with MFA again, and repeat the save within five
minutes. No settings or MFA requirement should be disabled to complete a save.

**Change Password** remains in its existing My Account tab. It validates the
current password and password policy, saves the Argon2id hash in PostgreSQL,
and revokes all sessions. **Security / 2FA** retains its existing link to
authenticator management; profile editing never replaces MFA or regenerates
recovery codes.

## Backend behavior

`PATCH /api/v1/auth/profile` accepts only `username`, `display_name` and optional
`current_password`. It always targets the authenticated user; user IDs, roles,
permissions, email and MFA settings cannot be supplied in the request. The
normal session dependency locks the user/session rows and checks account
status, security generation, session expiry and cookie CSRF requirements.

Usernames use 3–80 ASCII letters, digits, periods, underscores or hyphens and
are stored lowercase. Uniqueness checks include case-insensitive existing and
deleted identifiers. The database unique constraint also handles concurrent
claims; conflict rollback preserves both names, audit and sessions. Display
names are trimmed and must contain 2–120 characters.

For a username change, the current password is mandatory. Super Admins and
MFA-enrolled/required users also need an MFA-strength session issued within
five minutes. Ordinary accounts with optional, unenrolled MFA can use recent
password authentication. Failed password confirmations consume the existing
five-attempt session verification budget and write a redacted audit event;
they do not change profile fields or reset the account password.

Profile fields and `auth.profile_updated` audit events commit together on the
existing user row. Username changes advance the security generation and revoke
all application sessions and pending challenges; the browser cookie is deleted.
The user ID, password hash, MFA enrollment, recovery codes, roles, devices and
relationships remain intact. Device agent credentials are independent and stay
valid. No database migration is required. Profile requests and responses are
not used to persist plaintext credentials in browser storage.

## Validation limits

Windows-local validation passed: 427 backend/agent tests, 39 read-only
PostgreSQL checks, all 12 frontend test files (with 8 final account UX tests),
TypeScript, ESLint, Python lint and the frontend production build. The local
launcher was restarted to load the endpoint; backend health, frontend and
frontend health proxy returned HTTP 200, and OpenAPI exposed the new PATCH
route. The build required the existing unrestricted local execution context
because esbuild could not read its config path inside the filesystem sandbox.

Mutation tests use isolated SQLite fixtures, including MFA login, authorization,
password confirmation limits, CSRF, collisions, rollback, session revocation,
new-session persistence, and continuing agent heartbeat after a username change.
Frontend tests exercise profile submission, sidebar state refresh, reauthentication
routing and confirmation-password clearing. The existing Windows PostgreSQL
suite verifies the migrated schema using server-enforced read-only transactions;
no live account PATCH is sent during automated checks. Live profile values
remain unchanged until the user clicks **Save Changes**.
