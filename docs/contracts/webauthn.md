# Password-first passkeys: opt-in API contract

Status: implemented behind `LINGAASYS_WEBAUTHN_ENABLED=false` by default. No live
migration or account enrollment has been performed. Source schema:
[webauthn.openapi.json](webauthn.openapi.json). These are extensions of existing
`/api/v1/auth` conventions, not a passwordless login or a trusted-browser feature.

## Deployment boundary

- Optional migration `c7f31a9b2e60` follows monitoring revision `4b7e91a0c2d3`.
  It creates only `webauthn_credentials` and `webauthn_challenges`. Existing user
  IDs, passwords, roles and TOTP enrollments are unchanged.
- An explicit approved HTTPS origin must also be in `allowed_origins`; its host
  must exactly match `webauthn_rp_id`. No HTTP exception, wildcard, parent-domain
  RP inference, forwarded-host trust or origin selected by the caller.
- Both prior database revisions remain usable when passkeys are disabled. The
  monitoring guard accepts the reviewed descendant without enabling monitoring.
- Before rollout, configure trusted TLS, approve/test migration and backups,
  test physical authenticators, and obtain explicit account-enrollment approval.
  Existing ordinary accounts enroll TOTP first, then may switch to a passkey.

## Routes and responses

All mutations are POST, JSON, `Cache-Control: no-store`. Body budget 32 KiB.
Authenticated operations inherit normal cookie CSRF, active-account, generation,
idle/absolute-policy and revocation checks. Management additionally requires an
MFA-strength session created within five minutes. There is no administrator
endpoint to enroll a credential on behalf of someone else.

| Path under `/api/v1` | Request | Successful `data` | Authorization |
| --- | --- | --- | --- |
| GET `/auth/two-factor/methods` | none | `{totp:true,webauthn:boolean}` | Existing authenticated session; no mutation |
| `/auth/webauthn/proof/code` | `{code}` | `{proof_id: UUID}` | Recent MFA; current unused TOTP or one-time recovery code |
| `/auth/webauthn/proof/options` | empty | Ceremony | Recent MFA; selected method WebAuthn |
| `/auth/webauthn/proof/verify` | Verification | `{proof_id: UUID}` | Same session/user as options; current credential assertion |
| `/auth/webauthn/registration/options` | `{proof_id}` | Ceremony | Recent MFA; atomically consumes the session-bound verified proof |
| `/auth/webauthn/registration/verify` | Verification | `{method:"webauthn",sessions_revoked:true,recovery_codes:string[10]}` | Same session/user as registration challenge; verified new credential |
| `/auth/webauthn/totp/start` | `{proof_id}` | Existing TOTP setup response with `otpauth_uri` | Recent MFA; consumes current-factor proof. Complete using existing `/auth/totp/verify` |
| `/auth/challenge/webauthn/options` | `{pending_token}` | Ceremony | Unconsumed password-authenticated WebAuthn pending challenge |
| `/auth/challenge/webauthn/verify` | Verification plus `pending_token` | Existing login/MFA continuation response | Same user/pending challenge, valid assertion and user verification |

`Ceremony = {challenge_id: UUID, publicKey: <standard WebAuthn options JSON>}`.
Binary fields use unpadded base64url. Registration includes RP, opaque UUID user
handle, random challenge, exclusion IDs, and required user verification.
Authentication includes the account's credential allowlist, RP ID, required user
verification and a 120-second client timeout. The server also enforces expiry.

`Verification = {challenge_id: UUID, credential: {id, rawId, type:"public-key",
response:{clientDataJSON, ...}}}`. Registration response includes
`attestationObject`; assertion includes `authenticatorData`, `signature` and
nullable `userHandle`. Browser code serializes those standard fields only.

The existing `/auth/challenge/verify` still accepts TOTP for TOTP accounts and
single-use recovery codes for either method. A WebAuthn account cannot use its
old TOTP secret. The pending challenge and account security generation must
still match. Existing root password-change continuation rules remain enforced.

## Security and atomicity

- Random 32-byte nonces, 120-second lifetime, account/session or password-pending
  binding, security generation, purpose and row-level account serialization.
- Every verification claims its nonce once, including failed verification.
  A successful management proof can authorize exactly one replacement setup.
- At most ten unexpired ceremonies per user; five verification failures lock
  the session/pending context under existing rules. Password rate limiting stays.
- Verify RP hash, exact HTTPS origin, type, challenge, signature, user presence,
  required user verification and signature counter. Reject cross-origin frames
  and mismatched user handles. Authenticators with zero counters use the
  library's standard zero-counter semantics; synchronized passkeys are not
  claimed to be device-bound hardware credentials.
- Database credential IDs are globally unique, including retired IDs. No shared
  credential across administrators. Public keys and counters only; private keys
  remain with the authenticator. Credentials are excluded from ordinary APIs.
- The replacement is cryptographically verified before the old factor is
  disabled. Registration invalidates all sessions and rotates recovery codes.
  Verified TOTP replacement revokes the passkey, rotates codes and uses existing
  session-generation behavior; the browser signs out its preserved session.
- No final-factor disable endpoint. Cancellation leaves the active method.
  Existing authorized operator recovery revokes passkeys as well as old codes
  and sessions; mandatory Super Admin enrollment remains required.
- Audit events: `auth.webauthn_proof_failed`, `recovery_verified`,
  `assertion_failed`, `assertion_verified`, `registration_failed`,
  `credentials_revoked`, `enrolled` (each prefixed `auth.webauthn_`);
  `auth.mfa_recovery_code_used`, plus existing TOTP/security audit events.
  No challenges, credentials, public keys, signatures, codes or secrets in audit.

## Failure states

Existing envelope `{error:{code,message,...}}`; no submitted secrets in errors.
400 invalid proof/signature; 401 missing/expired/consumed/bound-to-other-context
challenge or session; 403 stale MFA or reused proof/CSRF; 409 inactive factor or
unsupported direct method change; 413 body budget; 422 invalid shape; 429
ceremony/verification budget; 503 disabled, invalid HTTPS configuration or
required migration. The existing final-factor disable returns 409.

The browser offers the selected factor and recovery option. It delegates phone,
security-key and QR selection to the OS/browser. No generated passkey QR, static
shared token, custom confirmation bypass or assurance that every phone works.

## Operations and rollback

Do not turn the feature off while users depend on it: those accounts fail closed.
First have each affected user verify a replacement TOTP method or complete the
existing authorized recovery procedure. Then revoke/verify sessions and disable
the flag. Migration downgrade refuses while any user selects WebAuthn, including
inactive users. Downgrade destroys the two new tables only after that guard;
retain a protected backup/audit record before any separately approved downgrade.
Expired challenge rows cannot authenticate. A bounded scheduled cleanup/retention
job remains an operational follow-up; no cleanup daemon is enabled here.

Verification uses py_webauthn 2.6, pinned below 2.7 to preserve the application's
existing cryptography major-version range. Dependency upgrades require regression
verification. Standards: [WebAuthn](https://www.w3.org/TR/webauthn-2/) and
[py_webauthn](https://duo-labs.github.io/py_webauthn/).
