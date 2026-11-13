# Remaining four-phase gaps

Verified 21 October 2026, Asia/Calcutta. This report supersedes broad completion
claims for the outstanding items; it does not replace the earlier implementation
reports. User acceptance of text clarity and the refreshed live Security screen
is **still pending**. The user confirms rough text across Login, Dashboard,
Sidebar and Settings while using Quick Connect.

## Outcome and safety boundary

Three demonstrated frontend defects were corrected: cancelled TOTP replacement
lost the enabled indicator; HTTP loopback could appear eligible for a ceremony
that requires HTTPS; and session revocation could remove the one-time recovery
receipt before it was saved. Mandatory MFA and backend enforcement are unchanged.

No Windows preference, backend implementation, database schema, live account,
credential, security policy, monitoring flag, Agent configuration or asset was
changed. No live authentication ceremony or write test was performed. No Agent
was started/installed/deployed. No Git commit, push, reset, clean or restore was
performed. Existing uncommitted work was preserved. Local generated evidence is
under `apps/web/dist/remaining-gaps/`; these are test artifacts, not live data.

## Actual environment and text clarity

Read-only checks against the existing local environment confirmed:

- Frontend `http://127.0.0.1:5173/`: HTTP 200.
- Backend `http://127.0.0.1:8000/api/v1/health`: HTTP 200.
- Unauthenticated factor-method API: HTTP 401, as required.
- Guarded PostgreSQL read-only transaction: revision `9a4e2c7d1b60`.
- Existing queried Super Admin username `superadmin`: active, MFA required,
  primary method TOTP, verified, not disabled, no pending setup. No secret or hash
  was selected or printed. The transaction was rolled back.
- Windows read-only font-smoothing query succeeded: smoothing **disabled**;
  remote-session indicator **true**. Process-reported system DPI is 96. This is
  not a measurement of the physical client monitor or Quick Connect scaling.

Evidence: `apps/web/dist/remaining-gaps/live-readonly.json`.

Fresh Chrome captured the actual public Vite Login at 1366, 1024 and 390 pixels,
with no existing profile/session and all writes, authenticated requests and
external targets blocked. CDP resolved the inspected 14px, weight-600 label to
installed **Segoe UI Semibold**, with fonts loaded. CSS uses the shared system
font stack, not a missing downloaded font. Its line-height is `normal`; no
clipping was found. Settled text ancestors have no transform, filter,
backdrop-filter or text-shadow and have CSS zoom 1. Browser viewport scale and
DPR were 1. Logo source is 2048 x 682, displayed at about 388px desktop width;
there is no source upscaling. The small embedded tagline naturally loses detail
when downsampled; the original raster is preserved.

Isolated Login checks also covered DPR 1.25, reduced motion, keyboard navigation
and all three widths. Settings fixtures measured loaded system fonts and no
retained text transforms or page overflow. Previous Login compositing fixes are
present; they were not repeated. No new reproducible CSS defect justified a
global font-weight, font-smoothing, scaling or animation override, so **no CSS
was changed in this task**.

Raw Chrome screenshots still show rough glyph edges before Quick Connect display
transport. Thus remote compression alone does not explain the issue. Disabled
Windows smoothing is a concrete contributing condition; Quick Connect scaling,
compression and physical-display settings may contribute further. Neither the
user's existing Chrome zoom nor client monitor scaling was measured. Automated
DPR settings are test conditions, not proof of the user's setup. A physical-console
or non-remote comparison is unavailable. Application-wide perceived sharpness
remains **Blocked / awaiting user acceptance**, not resolved by screenshot tests.

Safe comparison, with no Windows changes: use Chrome Ctrl+0, then Ctrl+Shift+R;
view the same Login/Settings at the same browser size; view an original PNG below
at 100% outside any scaled preview; compare with a physical-console session if
available. Record remote viewer fit-to-window scaling separately. Any change to
Windows smoothing or remote display preferences requires the user's approval.

## MFA: policy, defects, gates and stale authentication

| Observation | Actual cause / behavior | Result |
| --- | --- | --- |
| Super Admin cannot disable authenticator | Backend `disable_totp_enrollment` rejects a final-factor disable for Super Admin or account-required MFA with `409 mfa_required` | Intentional and preserved; current UI explains the restriction |
| Cancelled TOTP replacement appeared unconfigured | Settings discarded cancellation's `enabled` result and overwrote presentation state | Fixed: active-factor state is separate from pending enrollment, cancellation restores backend status, existing factor remains active |
| Replacement rejected after time in application | Recent MFA is required; an old authenticated session is not fresh proof | Explicit five-minute guidance; stale errors remain visible; normal sign-in/MFA is the supported next step |
| Passkey alternative unavailable | Live rollout flag is false; additional rollout blockers below | Current UI explicitly says `Disabled by rollout configuration`; no usable switch is falsely offered |
| HTTP localhost looked supported | Chrome may treat loopback as a secure context, but backend requires HTTPS | Browser eligibility now requires HTTPS as well as secure context/native WebAuthn support |
| New recovery receipt disappeared | Correct session revocation caused the authenticated shell's poll/activity request to receive 401 | Receipt now lives outside the authenticated workspace; access state is cleared and polling ends. Codes remain memory-only until explicit download/acknowledgment; reload discards them |
| Capability request fails | Network/auth/server failure differs from a false rollout flag | Existing error/retry state retained and tested; it is not relabeled as disabled rollout |

The current source and isolated final-build Security screen show:

- `Status: Enabled - Required for Super Admin`.
- `Current method: Authenticator App` for the verified TOTP fixture/state.
- A policy explanation requiring at least one verified method and the supported
  replacement action, rather than an impossible disable action.
- `Disabled by rollout configuration. Available only after approved WebAuthn rollout.`
- Current Passkey status when selected, fresh-proof controls when available, and
  enrollment/error/confirmation states without a competing unverified method.

These exact states were verified in isolated Chrome using the current application
build and compared with the non-secret live configuration. The user's existing
authenticated tab was **not** inspected or operated; its hard-refresh acceptance
is pending. No live credentials, TOTP or recovery codes were submitted.

Optional-MFA accounts retain the permitted code-confirmed disable workflow.
Protected accounts retain a verified method throughout replacement. Password-first
login, backend MFA checks, replay protection, CSRF, RBAC and session revocation
are unchanged. Passkey registration and switching are verified with actual backend
cryptography and a virtual Chrome authenticator, not a physical phone.

## Four-group requirement audit

Statuses below distinguish executed isolated evidence from rollout and live use.
Requirements refer to the original four-group request and the two prior reports.

### 1. Login branding and visual design

| Original requirements | Status | Evidence / remaining gap |
| --- | --- | --- |
| 1: remove duplicate left logo; 2: retain WORKPLACE/building composition | Implemented and verified | Current source and fresh public Login captures |
| 3, 5, 7: exact right logo, symbol/wordmark/360/tagline, original proportions and colors | Implemented and verified | Original raster retained; source and rendering measurements; no new asset changes |
| 4, 8: remove clashing matte using seamless fallback | Implemented but awaiting user acceptance | Existing light-card/multiply presentation; no alpha-transparency claim |
| 6: transparent raster where feasible | Not implemented | Flattened source retained; expressly permitted seamless fallback is implemented |
| 9: rebalance spacing | Implemented but awaiting user acceptance | Existing layout preserved; current captures have no page overflow |
| 10: navy/teal, orange, subtle motion, responsive/accessibility | Implemented and verified | Current rendering, keyboard and reduced-motion checks; visual preference acceptance remains open |
| 11: Login/MFA/recovery/autofill functionality | Implemented and verified | Isolated backend/browser suites; no live ceremony run |
| 12: preserve expanded/collapsed Sidebar | Implemented and verified | Prior branding evidence retained; Sidebar source/assets unchanged here |
| Sharp text in the user's Quick Connect view | Blocked | OS smoothing disabled; physical/non-remote comparison and user acceptance outstanding |

### 2. Fresh Login/MFA Dashboard redirect

| Requirement | Status | Evidence / remaining gap |
| --- | --- | --- |
| Fresh password + TOTP goes to Dashboard | Implemented and verified | Routing fixtures plus real backend authentication tests |
| Logout from Reports/Devices then login goes to Dashboard | Implemented and verified | Explicit logout clears return intent; isolated browser checks |
| Authenticated refresh preserves current page | Implemented and verified | Routing checks |
| Explicit deep link/expiry restoration is bounded and permission checked | Implemented and verified | Single-use 15-minute intent; malformed/legacy/denied targets rejected |
| Preserve session, MFA, RBAC and CSRF protection | Implemented and verified | Relevant backend security tests; no live policy change |

### 3. TOTP and Passkey authentication

| Original requirements | Status | Evidence / remaining gap |
| --- | --- | --- |
| Mandatory Super Admin MFA, no final-factor removal, preserve existing TOTP | Implemented and verified | Backend denial and isolated mandatory/optional UI tests; live TOTP state read only |
| One selected primary factor: TOTP or WebAuthn | Implemented but feature-gated | Schema/services and UI implemented; live method remains TOTP |
| Native browser/server cryptographic ceremonies; compatible authenticator choice | Implemented but feature-gated | Actual isolated registration/assertion verified with Chrome virtual CTAP2 |
| Phone/QR alternative without guaranteeing browser QR availability | Blocked | Native browser hybrid UI depends on HTTPS, client support, authenticators and physical-device verification; no custom QR login |
| Current-factor proof and recent authentication before switching | Implemented and verified | Backend proof/freshness tests and native switching test |
| Verify new method before revoking old; same account retained | Implemented and verified | Isolated registration/TOTP replacement and cancellation checks |
| Random expiring single-use challenges, replay rejection | Implemented and verified | Backend security suite; production activation still gated |
| RP/origin/user/challenge/purpose binding and user verification | Implemented and verified | Backend crypto tests; HTTPS browser eligibility corrected |
| Public keys only; unique credential ownership | Implemented and verified | Existing models/service/security tests; private keys remain in authenticator |
| Audit transitions, secure recovery and revocation | Implemented and verified | Backend suite and signed-out recovery receipt survives old polling boundary |
| Isolated rollout with flags off live | Implemented and verified | Read-only flag/schema checks; no live activation |
| RBAC and individual-account attribution | Implemented and verified | Backend scope/authorization tests; no shared-account bypass |
| Live physical phone/security-key registration, login, replacement and recovery acceptance | Blocked | Separate rollout and user interaction required; virtual success is insufficient |

### 4. Attendance, idle accounting and Agent foundations

| Requirement | Status | Actual boundary / remaining work |
| --- | --- | --- |
| A: stable device UUID/UID, enrollment, heartbeat metadata, assignment history | Implemented and verified | Existing API/Agent foundation from prior milestone; no new live Agent run here |
| A: reliable installed Windows service lifecycle in target environment | Blocked | Source exists; signed package, clean-VM lifecycle/crash/reconnect validation outstanding |
| B: department/employee ID, EC/name/category and device assignment/search | Implemented and verified | Existing persisted organization/device contracts; prior evidence retained |
| B: employee designation, customer and employee-manager master data/customer search | Not implemented | Department manager display text is not an employee-manager relationship |
| C: explicit manual attendance and audited corrections | Implemented but feature-gated | Monitoring foundation APIs; never inferred from heartbeat or boot |
| C: ZKTeco attendance integration | Not implemented | Needs approved device auth, timezone/ID mapping, deduplication and correction design; no biometric secrets |
| D: active/idle/offline/unknown interval accounting, configurable threshold, active-only usage intersection | Foundation only | Pure validators/accounting exist; no collector or end-to-end event pipeline |
| D: verified uptime, session duration, attendance or productivity score from endpoint events | Not implemented | Unsupported values remain unavailable; heartbeat cannot establish them |
| E: consent/assignment/activity/freshness-gated screenshot eligibility | Foundation only | Pure decision always reports capture not implemented; no screen capture |
| E: private encrypted screenshot storage, scoped access, deletion and retention | Implemented but feature-gated | Backend foundation exists; live collection/consent channel is unavailable |
| F: normalized app/domain observations and aggregates | Implemented but feature-gated | Validated operator-import data only; no unrestricted browsing capture |
| F: Allowed/Restricted/Unwanted classification and active-only collection | Foundation only | Labels/interval rules are not endpoint enforcement or productive-time proof |
| G: short-lived device/admin/reason-bound uninstall authorization intent | Foundation only | Pure validation; no signed grant, API, durable one-time consumption or execution transport |
| G: authorized local removal | Implemented and verified | Existing visible service removal source/prior tests; no uninstall performed here |
| H: bounded heartbeat retries, reconnect, DPAPI/ACL and diagnostic logs | Implemented and verified | Existing source/prior unit evidence; deployment acceptance outstanding |
| H: encrypted offline event queue, signed update engine, anti-rollback and transactional rollback | Not implemented | Version metadata alone is not an update system |
| Live attendance/activity/screenshot monitoring or production Agent deployment | Blocked | Collection, privacy/consent, package/security and Windows VM acceptance gates remain |

Relevant architecture sources: `apps/api/app/domains/monitoring/endpoint_foundations.py`,
`foundation_router.py`, `foundation_schemas.py`, monitoring models/services;
`apps/api/app/domains/devices/`; `apps/agent/src/lingaasys_agent/`;
`docs/endpoint-attendance-foundations.md`; `docs/windows-agent-v1-readiness.md`.
Pure validators and successful tests do not constitute live employee monitoring.

## Executed tests and screenshots

Counts below are executions for this task, not the earlier full milestone totals.

| Check | Result | Evidence under `apps/web/dist/remaining-gaps/` |
| --- | --- | --- |
| Relevant backend authentication/security/PDF suite | 188 passed; no failures/errors/skips | `backend-security.xml` |
| Complete frontend Node regressions | 127 passed; no failures/skips | `frontend.txt` |
| TypeScript and production build | Passed, 131 modules | `build.txt`; build in `../remaining-gaps-build/` |
| ESLint / Prettier | Passed | `lint.txt`, `prettier.txt` |
| Python helper Ruff check/format | Passed | Executed on both changed helpers |
| Mandatory/optional MFA, stale auth, method states, responsive Security | 11 checks | `security/results.json`, `security.txt` |
| Native passkey, real backend TOTP replacement/cancel, recovery receipt, switching | 6 groups | `passkeys/results.json`, `passkeys.txt` |
| Fresh login/logout/deep-link/expiry routing | 8 groups | `routing/results.json`, `routing.txt` |
| Existing genuine PDF/CSV integration | 8 groups | `pdf/results.json`, `pdf.txt` |
| Rendering, keyboard, reduced motion at DPR 1 and 1.25 | 6 checks | `quality/results.json` |
| Actual public Vite Login at three widths, GET only | 3 captures/checks | `live-public/results.json` |

Native passkey fixtures use isolated in-memory SQLite, a temporary TLS origin and
Chrome virtual CTAP2. Other browser UI states use isolated synthetic responses;
PDF integration uses its isolated backend fixture. No physical phone was tested.
No PostgreSQL write/migration suite was rerun because this task changed no backend
or schema; the actual PostgreSQL check was read-only. Earlier PostgreSQL and Agent
test totals remain historical evidence and are not counted as new passes.

Screenshots (all fixture data or public unauthenticated UI; no secret values):

- `apps/web/dist/remaining-gaps/live-public/login-1366.png`
- `apps/web/dist/remaining-gaps/live-public/login-1024.png`
- `apps/web/dist/remaining-gaps/live-public/login-390.png`
- `apps/web/dist/remaining-gaps/security/security-1366.png`
- `apps/web/dist/remaining-gaps/security/security-1024.png`
- `apps/web/dist/remaining-gaps/security/security-390.png`
- `apps/web/dist/remaining-gaps/security/passkey-current-390.png`
- `apps/web/dist/remaining-gaps/passkeys/registered-1366.png` (signed-out receipt)
- `apps/web/dist/remaining-gaps/passkeys/verify-1366.png`
- `apps/web/dist/remaining-gaps/quality/login-{1366,1024,390}-dpr-{1,1.25}.png`

Before-fix cancellation reproduction is retained in `replacement-before.txt` and
`replacement-before/`. The failing UI assertion reproduced the status mismatch;
the final six native groups pass. Existing prior branding comparisons remain in
`apps/web/dist/login-security/branding/`. They are prior evidence, not rerun claims.

## Live Passkey readiness and approval checklist

1. **Approval required:** choose a stable HTTPS hostname/origin and trusted local
   TLS serving configuration. Actual application currently uses HTTP. Do not
   introduce an HTTP exception. Decide RP ID before enrolling credentials because
   authenticators bind credentials to that RP.
2. **Approval required:** backup and rehearse the optional migration chain on an
   isolated PostgreSQL copy. Live revision is `9a4e2c7d1b60`; required WebAuthn
   revision is `c7f31a9b2e60`, following monitoring foundation `4b7e91a0c2d3`.
   Approve any live migration separately. Keep monitoring flags off.
3. **Approval required:** configure coherent exact RP/origin and backend origin
   allowlist. Current configured RP is `localhost`, origin is
   `https://localhost:5173`, but that origin is **not allowlisted**. Enabling only
   the feature flag will not make this a ready environment.
4. Rehearse configuration-failure, unauthorized/stale proof, cancellation,
   recovery, credential conflict, expiry and downgrade behavior in isolation.
   The capability endpoint currently exposes the rollout flag; it is not a full
   TLS/schema/physical-authenticator readiness assessment.
5. **Approval required:** enable the rollout only after the preceding gates and
   a recovery plan are accepted. The current flag is false and remains false.
6. **User interaction required:** prove the current factor, complete native
   registration/user verification, save newly issued recovery codes privately,
   and reauthenticate after session revocation. Verify a physical security key
   or platform authenticator and any desired phone/hybrid QR flow. Browser/OS
   support and device proximity/connectivity determine whether a QR choice appears.
7. Confirm secure switching back to verified TOTP, no final-factor disable,
   individual audit attribution and failure recovery. Do not turn the gate off
   for accounts using Passkeys without an approved supported recovery plan.

## Windows Agent readiness summary

No Agent work was performed. Before deployment: signed installer/EXE provenance;
clean Windows VM install/start/stop/restart/repair/upgrade/uninstall; least-privilege
LocalService DPAPI/ACL compatibility and recovery; per-service SID isolation;
hung-inventory cancellation; SCM restart policy and long offline/reconnect soak;
bounded encrypted offline events; signed update/rollback implementation; authorized
consent and collection design; retention/privacy review and operational acceptance.
Existing heartbeat/inventory/service architecture is not a completed monitoring
collector. Deployment and collection each require separate approval.

## Exact files changed in this task

Source hashes were compared with `apps/web/dist/remaining-gaps/baseline.json`.
Existing unrelated changes were preserved. Generated test artifacts are separate.

1. `apps/web/src/components/Settings.tsx` — retain active TOTP state during pending
   enrollment/cancellation; freshness guidance; pass recovery receipt callback.
2. `apps/web/src/lib/webauthn.ts` — require HTTPS for native ceremony eligibility.
3. `apps/web/src/components/PasskeySecurity.tsx` — hand completed method changes
   to signed-out recovery receipt; preserve normal verification/logout flow.
4. `apps/web/src/App.tsx` — memory-only receipt outside authenticated workspace,
   clear access/session presentation, explicit download and acknowledgment.
5. `apps/web/src/components/AdministrationPage.tsx` — pass receipt callback to
   shared My Account factor-management component.
6. `apps/web/tests/webauthn.test.mjs` — HTTPS loopback eligibility regression.
7. `apps/web/tests/verify_passkey_integration.py` — real isolated TOTP cancel and
   replacement plus post-revocation receipt regression.
8. `apps/web/tests/verify_remaining_gaps.py` — isolated final-build suite wrapper
   and read-only actual public-page/font diagnostics.
9. `docs/remaining-four-phase-gaps.md` — this report.

## User acceptance and next browser action

In the existing browser, use **Ctrl+0**, then **Ctrl+Shift+R**, and open
**Settings → Security**. Check the enabled Authenticator App, the Super Admin
mandatory-MFA explanation, and the rollout-disabled Passkey message. Do not
start replacement or submit any security change merely to verify wording.

If the page shows a stale-authentication error, use normal sign-out/password/MFA
sign-in and return to Settings; do not disable security controls. Compare Login,
Sidebar, Dashboard and Settings text in the Quick Connect window and, if available,
at the physical console. Report only visible state/clarity, never codes or secrets.

Outstanding acceptance: refreshed live Security wording, rough text on the real
remote display, physical Passkey ceremony after separate approved rollout, and
all Agent/collection deployment gates above. **The remaining issues are not
declared fully resolved.**
