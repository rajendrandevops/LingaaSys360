# Sunday Phase 7: Account and Settings feedback

15 November 2026. Source changes and synthetic qualification only; no deployment.

Account password and profile submissions now have synchronous in-flight guards.
Password changes expose pending state and disable their fields while waiting.
Only an accepted server response produces success and the existing sign-in
redirect. Successful password changes clear the component's password draft;
rejected requests retain the server's error and permit correction/retry.

Profile Cancel restores the current server-confirmed username/display name and
clears the current-password input. Password Cancel clears all three password
fields. Neither action sends a request. Account form errors now have one alert
region instead of duplicate global/local announcements. A failed password-policy
lookup offers retry and keeps password submission disabled until policy loads.

Organization Cancel restores the last loaded or successfully saved organization
values. Appearance remains the existing immediate preference, separate from that
server draft. SMTP Cancel restores sanitized configuration metadata and clears
privately entered credentials. Disabling SMTP authentication clears hidden draft
credentials; editing or attempting a new action clears obsolete feedback.
View-only SMTP users receive an explicit explanation with controls disabled.
Blank SMTP passwords still preserve the stored secret under the existing server
contract; credentials are never hydrated from configuration responses.

Settings' existing section loading/retry, permission guards, TOTP setup/cancel,
mandatory-factor restrictions and Phase 3 logo decoder remain unchanged. Privacy
and retention settings remain truthful policy/capability controls; saving them
does not create collectors or automatic deletion. SMTP tests still require an
explicitly confirmed recipient and use saved configuration. No live email is sent
by these regressions.

Passkeys retain password-first MFA and explicit replacement semantics. The UI
does not add a second credential, choose an Apple/Google provider or draw a browser
pairing QR. The app's displayed TOTP QR is distinct from browser-managed WebAuthn.
Rollout, HTTPS, exact RP/origin, schema, current-factor and recent-MFA checks are
unchanged. No actual runtime flag or staging readiness is attested here.

Credential inventory, names, additive registration and individual deletion still
need a reviewed backend/persistence contract: owned metadata IDs, timestamps,
recent authentication/proof, audit/session effects and atomic last-required-factor
protection, with qualified PostgreSQL concurrency. No such endpoint or schema is
invented by this phase.

Tests use the existing Node/TypeScript VM framework, production React in Chrome
with intercepted synthetic APIs, the guarded in-memory API suite and real browser
virtual-authenticator responses. The new browser suite covers light/dark and
320/390/768/1024/1440 pixels. Its simulated revocation refuses subsequent session
reads after password success/logout; actual backend revocation is tested separately.
Synthetic browser data does not qualify live cookies/TLS, physical authenticators,
screen-reader speech or production SMTP delivery.

See the external Phase 7 report for before/after failures, final results, exact
source/backup hashes and recovery instructions. Shared dependencies, Agent state,
backend/authentication, migrations and staging remain untouched. Stop after Phase 7.
