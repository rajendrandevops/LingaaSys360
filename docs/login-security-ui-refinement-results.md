# Login and Security UI refinement — verified results

Completed **21 October 2026**, report timezone **Asia/Calcutta**. Evidence was
collected across the preceding session and this continuation; embedded test
timestamps retain the execution host's timezone.

## Outcome and boundaries

The targeted Login/MFA and Security presentation refinement is implemented.
The approved original artwork, two-column desktop composition, mobile card,
navigation, authentication services and genuine PDF/CSV reporting are preserved.
This is a frontend refinement, not WebAuthn activation or production deployment.

No backend application code, migration, live account, credential, recovery code,
MFA policy, session setting or monitoring flag was changed. No live database write,
agent installation/start/deployment, Git reset/clean/restore/commit/push occurred.
Existing uncommitted work was retained. A start-of-task source-hash baseline under
`apps/web/dist/login-security/baseline.json` identifies this task's changes; no
previously present source file was deleted.

## Initial audit and causes

| Observation | Finding and correction |
| --- | --- |
| Disabled authenticator action after a fresh login | Intentional policy: `apps/api/app/domains/auth/service.py::disable_totp_enrollment` rejects Super Admin or `two_factor_required` accounts with `409 mfa_required`. A new session does not remove that restriction. The UI now explains it instead of offering a permanently disabled red action. Optional-MFA accounts retain their existing code-confirmation workflow. |
| Duplicate Authenticator App sections | Settings separately rendered a choice panel and an enabled-action panel. They are now one current-method panel. Incomplete setup has one restart action. |
| Passkey alternative invisible | `PasskeySecurity` returned nothing while the rollout flag was false. It now distinguishes loading, rollout-disabled, capability-check failure/retry, unconfigured, current and available methods. No usable switch button is offered with the flag disabled. |
| Passkey account mislabeled as unconfigured MFA | Settings previously used TOTP enrollment status as the overall MFA status. It now distinguishes the selected passkey method from the TOTP enrollment and routes replacement through the existing verified flow. |
| Rough text throughout screenshots | A successful Windows read-only query reported `SM_REMOTESESSION=true` and font smoothing disabled. This is a concrete environment contributor; no OS preference was changed. Remote compression and the user's physical-display settings could not be measured independently. |
| Retained Login text transform | Chrome measured `matrix(1, 0, 0, 1, 0, 0)` on the card after its entrance animation because of forwards fill. The entrance now releases its transform after completion. Settled text ancestors now report `transform:none`. This removes unnecessary retained compositing; it does not prove it caused all reported blur. |
| Floating shape rotation inconsistency | The animation replaced the base rotation with translation. Keyframes now retain rotation throughout a slower, smaller movement. |
| Dark-theme logo nearly invisible | Visual inspection confirmed that multiplying the flattened original logo onto a dark card obscured its charcoal wordmark. Login/MFA now retain the approved light card in both portal themes, preserving the original colors and seamless matte treatment. |
| Faded building | The existing source is a CSS crop of the approved UI reference, not an independent high-resolution architectural photograph. The crop and asset remain unchanged; the mask keeps more of the building visible while fading its top/right edges behind the hero. |

Read-only local environment verification succeeded after the restricted sandbox
could not read the private environment file:

- Existing schema guard: live local revision **`9a4e2c7d1b60`**, compatible with
  disabled optional features. No migration applied.
- Configured WebAuthn flag: **false**. No account inspected or altered for this check.
- Saved non-secret environment findings: `apps/web/dist/login-security/environment-audit.json`.
- Existing WebAuthn migration remains **`c7f31a9b2e60`**, separately gated.

## Login, building and motion

- Removed visible “Welcome back” and the administration-console description
  from the ordinary Login card only. The accessible, visually hidden heading is
  “Sign in to your account.” Bootstrap, MFA, enrollment and recovery instructions remain.
- Retained exactly one original logo in the card and none in the left hero.
  Original PNG files and generated brand assets are byte-unchanged from the baseline.
  Proportions, tagline, alt text, expanded Sidebar and collapsed symbol are preserved.
- Form spacing closes naturally after removing the text. Username/password,
  visibility toggle, errors, loading states and security notice remain.
- Password autofill is explicitly identified as `current-password`; username
  remains `username`. No credentials are embedded in code or screenshots.
- Strengthened the existing building mask without resizing the source crop or
  adding downloads. Mobile retains a single readable form with a subdued building.
- Floating movement reduced from 14px/8 seconds to 8px/12 seconds. Rotation stays
  consistent. Removed the redundant nested logo entrance; retained the card entrance
  and existing reduced-motion support. No animation dependency was added.
- No global font-family, font-smoothing hack, OS setting or arbitrary scaling fix
  was introduced. Existing system fonts and design tokens remain in use.

## Security UX and guarantees

Settings → Security now identifies required MFA, the current method, available
replacement path, and the rollout state of Passkey / Security Key. Shared method
spacing also applies in My Account → Security / 2FA. Capability lookup failure is
not mislabeled as a disabled feature; a retry action is provided.

Mandatory MFA is calculated from either Super Admin status or the account policy.
The backend remains authoritative. Optional accounts keep the supported disable
confirmation; protected accounts see the policy explanation and replacement action.
An active passkey account has no competing direct TOTP setup button. Enabled method
switching reuses the existing current-factor proof, enrollment, verification,
revocation and recovery-code APIs. Enrollment and verification-error states are
explicit. No security API contract or authorization rule was changed.

Password-first authentication, current-factor proof, recent MFA, session binding,
CSRF, RP/origin checks, expiring single-use challenges, user verification, credential
ownership, audits, recovery-code consumption and atomic method replacement remain
covered by the executed backend suite. The old factor remains usable until its
replacement is verified. Standard browser WebAuthn UI handles device selection;
there is no custom QR authentication mechanism.

## Executed verification

All counts below are newly executed for this task. Earlier 531/126/12/109 milestone
counts are not reused as new evidence. Artifact paths are relative to the project.

| Check | Result | Evidence |
| --- | --- | --- |
| Relevant backend authentication/security/PDF tests | **188 passed**, 0 failed/errors/skipped | `apps/web/dist/login-security/backend-security.xml` |
| Complete frontend Node regression suite | **126 passed**, 0 failed/skipped | `apps/web/dist/login-security/frontend.txt` |
| TypeScript and production build | Passed; **131 modules** | `apps/web/dist/login-security/build.txt`, `apps/web/dist/login-security-build/` |
| ESLint | Passed | `apps/web/dist/login-security/lint.txt` |
| Prettier across frontend TS/TSX/CSS and JS tests | Passed | `apps/web/dist/login-security/prettier.txt` |
| Python verification helpers, Ruff | Passed | Targeted command over changed browser helpers |
| Original logo / Login / MFA / recovery / Sidebar | **17 captures/checks**, plus 2 collapsed-symbol crops | `apps/web/dist/login-security/branding/results.json` |
| Mandatory/optional MFA and capability UI | **11 checks**, 4 screenshots | `apps/web/dist/login-security/security/results.json` |
| Login landing, logout and deep links | **8 groups passed** | `apps/web/dist/login-security/routing/results.json` |
| Native Chrome passkey integration with actual backend crypto | **3 groups passed** | `apps/web/dist/login-security/passkeys/results.json` |
| Rendering, keyboard and reduced motion | **6 combinations passed**: 3 widths × DPR 1/1.25, 100% browser zoom | `apps/web/dist/login-security/quality/results.json` |
| Light/dark action contrast, focus, responsive layouts | **16 captures/checks passed**, tested primary/navigation contrast ≥4.5:1 | `apps/web/dist/login-security/contrast/after/results.json` |
| Real backend organization/device/Dashboard integration | **6 groups passed**, all **20 routes × 3 widths**, no document overflow | `apps/web/dist/login-security/routes/results.json` |
| Genuine PDF/CSV integration | **8 groups passed** | `apps/web/dist/login-security/pdf/results.json` |

Backend execution covered `test_webauthn.py`, `test_health_auth.py`,
`test_hardening.py`, `test_browser_sessions.py`, `test_local_admin_recovery.py`,
`test_self_service_profile.py`, and `test_report_pdf.py` with in-memory database guards.
It includes failed/expired/replayed and incorrectly scoped authentication,
protected-factor disable rejection, replacement rollback, sessions, recovery and exports.

Browser routing covers fresh TOTP login, logout from Reports/Devices, explicit
authorized deep links, authenticated refresh, recent expired-session intent,
unauthorized-route fallback and account-switch intent clearing. Native Chrome
adds password-plus-passkey Dashboard landing and verified switch back to TOTP.
The authenticator was **virtual CTAP2**, not a physical phone.

PDF checks exercised actual authorized backend bytes, filters, empty results,
limit/retry, fresh-MFA rejection and successful export audits. The 390px Reports
table remains contained and horizontally keyboard-scrollable. No Reports code was
changed. Organization/device tests wrote only disposable fixtures; the same test
device credential remained accepted after assignment.

No isolated PostgreSQL suite was rerun: this task changes neither backend
persistence nor schema. The prior 12 PostgreSQL checks remain prior evidence only.
No live login, authenticator replacement, recovery-code consumption or account
change was performed by automation.

Initial failures were corrected before claiming these final passes: obsolete
setup-state TypeScript comparison; stale heading assertions; ambiguous test
locator; request-handler signature; private-server resource allowlist; same-page
autofocus test setup; and the measured retained animation transform. A disposable
static server also logged a canceled download during a test page reload; no live
request was forwarded. Final relevant runs exited successfully. Final CSS-only
branding corrections were followed by build, frontend, branding, rendering and
contrast reruns; unchanged backend/integration logic was not needlessly retested.

## Visual evidence and manual review

All following paths are actual PNG files. `{width}` expands to 1366, 1024 and 390.

- Before Login: `apps/web/dist/four-groups/branding/login-1366.png`.
- Before Settings: `apps/web/dist/login-security/security-before/security-{width}.png`.
- Final Login/MFA: `apps/web/dist/login-security/branding/login-{width}.png`,
  `mfa-{width}.png`, `mfa-error-{width}.png`, `recovery-{width}.png`.
- Sidebar: same branding folder, `sidebar-expanded-{width}.png`,
  `sidebar-collapsed-1366.png`, `sidebar-collapsed-1024.png` and `symbol-*.png`.
- Final Security: `apps/web/dist/login-security/security/security-{width}.png`;
  isolated passkey state: `passkey-current-390.png`.
- Display-scale comparison: `apps/web/dist/login-security/quality/login-{width}-dpr-1.png`
  and `login-{width}-dpr-1.25.png`.
- Dark theme: `apps/web/dist/login-security/contrast/after/login-dark-1366.png` and
  `dashboard-dark-1366.png`; Dashboard at all widths is in that same folder.
- Reports: `apps/web/dist/login-security/pdf/reports-{width}.png`.
- Native passkey presentation: `apps/web/dist/login-security/passkeys/verify-1366.png`.

The original source images, Login before/after, mobile Login, both Security layouts,
125% simulated-DPR Login, Reports 390px and final dark-theme Login were opened for
visual inspection. No generated mockup is substituted for browser screenshots.

## Exact files changed in this task

Application presentation:

- `apps/web/src/components/AuthPreview.tsx`
- `apps/web/src/components/auth-preview.css`
- `apps/web/src/components/Settings.tsx`
- `apps/web/src/components/PasskeySecurity.tsx`
- `apps/web/src/components/operations.css`

Regression fixtures and verification helpers:

- `apps/web/tests/settings.test.mjs`
- `apps/web/tests/verify_branding_visuals.py`
- `apps/web/tests/verify_enterprise_visuals.py`
- `apps/web/tests/verify_login_landing.py`
- `apps/web/tests/verify_login_security.py` — new isolated verification entry point
- `apps/web/tests/verify_passkey_integration.py`
- `apps/web/tests/verify_phase4c_browser.py`
- `apps/web/tests/verify_phase4e_browser.py`
- `scripts/verify_auth_visuals.py`

Documentation:

- `docs/login-security-ui-refinement-results.md`

Existing browser helpers that expected “Welcome back” now expect the accessible
Login heading. They are not all claimed as individually rerun. Ignored build,
JSON evidence and screenshots are under `apps/web/dist/login-security*`.

## Browser verification and remaining work

1. Open the existing local frontend in Chrome. Press **Ctrl+0**, then **Ctrl+Shift+R**.
2. Review Login: one original logo, no welcome/console description, readable fields,
   intact hero/building and password toggle. Use Tab to check focus visibility.
3. Sign in privately with your existing password and TOTP. A fresh login should
   open **Dashboard**; an explicit authorized deep link may restore its destination.
4. Open **Settings → Security**. Expect required MFA for Super Admin, one current
   Authenticator App panel, **Replace authenticator**, and a disabled-rollout passkey
   explanation. No direct disable action should appear for your protected account.
   Do not initiate replacement merely to verify this presentation.
5. Check mobile emulation at 390px and laptop at 1024px, then 1366px. Inspect the
   Sidebar and Reports; scroll within the report table rather than the whole page.
6. Compare with a directly viewed local Chrome session when possible. This remote
   Windows session reports font smoothing disabled. Review Windows visual-effects /
   ClearType and remote-client quality options privately if text remains rough;
   those OS settings were not changed or verified on the physical display.

The UI is ready for local review/demonstration. The small source building crop and
raster tagline have finite resolution; neither was regenerated or represented as
vector-quality artwork. There was no independent physical-monitor versus remote
stream comparison, so remaining environment-induced blur is not claimed resolved.

Live WebAuthn remains unavailable pending a separately authorized rollout: trusted
HTTPS and correct RP/origin, isolated migration/backup readiness review followed by
approved live migration, controlled feature activation, existing-factor verification,
user enrollment, and physical authenticator testing. Real iPhone/Samsung cross-device
compatibility remains unverified. Production rollout, physical accessibility review
and deployment are separate work. See `docs/contracts/webauthn.md` for secure
replacement, recovery and rollback; no production readiness claim for live passkeys
or Windows Agent is made here.

Stop at this milestone. No Agent, monitoring, policy activation or further module
development is authorized by completion of this UI task.
