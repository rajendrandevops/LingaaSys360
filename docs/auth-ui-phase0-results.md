# Phase 0: enterprise authentication UI and text rendering

Completed October 15, 2026, Windows-local development. Scope is presentation only.
No password rules, authentication/MFA logic, sessions, authorization, production
settings, live credentials or PostgreSQL records were modified. Departments and
Employees implementation has not started. Nothing was committed or pushed.

## Rendering investigation and limits

Confirmed application legibility issue: auth inputs inherited their label's
**12.48px size and 750 weight**, making entered text unusually small and heavy.
Shared operational/product forms had the same `font: inherit` pattern. Shared
control tokens now specify **16px, weight 400, line-height 1.5**, independent of
label typography; auth labels are **14px, weight 600**. Account controls were
measured at 16px/400 after the change. This fixes a reproducible typography issue,
not a proven universal cause of every reported blurry area.

Evidence from fresh Chrome, installed Windows font files and computed styles:

- Chrome reports actual rendered **Segoe UI / SegoeUI-Bold**, not a downloaded
  Inter font. The repository had no bundled fonts, `@font-face` or font download;
  its initial Inter declaration was unused on this host. Shared typography now
  names the actual native system stack through `--font-ui`, without a network
  font dependency. Native normal/bold files are present. Intermediate CSS weights
  do not establish that a variable font is available.
- Controlled Chrome captures used DPR 1, visual viewport scale 1 and CSS zoom 1.
  Additional login coverage used DPR 2 at scale 1. This is controlled browser
  rendering, not inspection or alteration of the user's existing Chrome profile.
- Auth text/card have no CSS transform or foreground filter and opacity is 1.
  The card's `backdrop-filter: blur(18px)` affects its background; no persistent
  text-blur failure was established from it, so it was retained. Decorative and
  transient interaction transforms were not mistaken for global text scaling.
- No app-wide CSS zoom/scale or custom antialiasing override was found. Decorative
  motion, interaction animations and the existing reduced-motion behavior remain.
- A DPI-aware Windows probe reports 96 system DPI and an RDP session. This does
  not prove every monitor's scale, the user's Chrome zoom, or remote-client
  resampling/compression. No matching remote-session screenshot was supplied.
  A local-vs-remote pixel comparison and attribution of the remaining reported
  softness therefore remain unverified. Windows scaling, ClearType, Chrome
  settings and remote-client settings were not changed.

Conclusion: small/heavy inherited control text was reproduced and corrected.
A separate systemic raster blur was not established. Do not claim that remote
compression caused it merely because RDP is present, or apply speculative GPU,
font-smoothing, transform or animation changes.

## UI changes

- MFA heading: **Verify your identity**.
- Authenticator guidance: **Enter the six-digit verification code from your
  authenticator app.** Recovery mode instead asks for a saved recovery code.
- Primary action remains **Verify and continue**; recovery toggle remains usable
  as **Use a recovery code** / **Use authenticator code**.
- Account switch: **Sign in with another account**.
- Assistance: **Having trouble verifying? Contact your IT administrator.** The
  long root/operator recovery explanation is removed from public-facing copy.
- Known `mfa_recovery_required` errors display concise IT assistance; the backend
  error/security behavior is unchanged. Other validation messages remain useful.
- Enrollment retains QR/restart/cancel/verification/recovery-code-save flows with
  shorter instructions and **Set up your authenticator** as its heading.
- Refined existing two-column hierarchy, smaller story headline, reduced excess
  brand spacing, consistent 44px secondary actions, rounded controls and hover/
  focus/disabled states. Mobile retains the existing single-column concept.
- Recovery input has its own readable letter spacing/size; six-digit input keeps
  the larger tabular-numeric treatment. Error descriptions are associated with
  the field through `aria-describedby` and `aria-invalid`.
- Internal status-only phrases such as “API connected” no longer appear on auth
  screens. Meaningful session-expiry/sign-out messages are retained.
- Supporting text/labels use shared typography tokens. Footer text is darker for
  contrast; dark-mode secondary actions and assistance remain legible.

## Typography audit coverage

Inspected root styles, product shell/sidebar, Account/Settings forms, Dashboard,
Departments, Employees, Devices, dialogs, filters and table styles. The shared
tokens correct input inheritance through auth, operations and product forms;
search fields use the same control font. Existing page layouts, table structure,
sidebar navigation, heading hierarchy and compact metadata styles were retained.
No blanket increase or page-specific stack of text-rendering overrides was added.

Representative computed text-color checks (normal text):

| Pair                                                         | Contrast ratio |
| ------------------------------------------------------------ | -------------- |
| Light supporting text vs conservative tinted-card background | 4.73:1         |
| Light label vs same background                               | 8.32:1         |
| Primary white text vs active teal action                     | 6.49:1         |
| Dark supporting text vs dark card                            | 9.30:1         |
| Dark secondary action text vs dark card                      | 11.26:1        |
| Error text vs error background                               | 8.15:1         |

These are targeted checks of specified color pairs, not certification of every
pixel, gradient, disabled control or screen-reader experience across the app.

## Before/after artifacts

Ignored local artifacts are in `dist/ui-phase0/`, outside Vite's cleaned build
output. All input values, QR images and displayed recovery codes are masked.
Magenta rectangles in captures are privacy masks, not product styling. Only
synthetic fixture accounts appear; no live screenshot or real credentials were used.

- [Before MFA desktop](../dist/ui-phase0/before/mfa-1366.png)
- [After MFA desktop](../dist/ui-phase0/after/mfa-1366.png)
- [Before recovery mobile](../dist/ui-phase0/before/recovery-390.png)
- [After recovery mobile](../dist/ui-phase0/after/recovery-390.png)
- [After dark recovery](../dist/ui-phase0/after/recovery-dark-390.png)
- [After high-DPI login](../dist/ui-phase0/after/login-390-dpr2.png)

Both stages include `rendering.json` and `platform-fonts.json` diagnostics. The
initial shared-module sample was limited; the final harness explicitly waits for
each route and samples controls separately from sidebar links. Quantitative
before/after claims above use the directly measured auth controls.

## Validation

- **91 frontend tests passed** after the final copy/error presentation regression.
- **66 backend MFA/session/UI-contract tests passed** against in-memory fixtures;
  no live database mutation or authentication was used.
- TypeScript, ESLint, targeted Ruff, formatting and production build passed.
- Chrome fixture journeys verified initial login rendering, normal password ->
  authenticator enrollment -> recovery-code-save -> authenticated shell, subsequent
  password -> MFA, recovery-mode toggle, invalid fixture-code error, visible
  loading/disabled action and keyboard focus order/rings. No actual passwords,
  TOTP values or recovery codes were submitted; generated fixture values only.
- Layout checks covered 360/390/768/1024/1366 widths, DPR 1, a DPR 2 login capture,
  dark recovery and horizontal-overflow checks. Other auth states were captured
  at 1366/390. Manual screenshot review covered desktop MFA and mobile recovery.

The fixture enrollment affects only a private SQLite in-memory account. Every
browser API call is intercepted and forwarded to a private fixture server; an
existing SQLAlchemy guard rejects non-memory database connections. Captures mask
secrets; no traces, HAR files or browser console dumps are recorded.

## Files modified in this phase

- `apps/web/src/components/AuthPreview.tsx`: copy, presentation-only error message,
  action styling hooks and accessible field/error relationships.
- `apps/web/src/components/auth-preview.css`: auth typography/layout/action states.
- `apps/web/src/styles.css`: shared native font and control/label/caption tokens.
- `apps/web/src/components/operations.css`: shared filter/dialog/control typography.
- `apps/web/src/product.css`: shared product/search/form typography.
- `apps/web/tests/authentication.test.mjs`: enterprise wording and safe error-copy
  regressions; existing MFA flow tests retained.
- `scripts/verify_auth_visuals.py`: isolated masked visual/Chrome validation.
- This report. Generated ignored visual artifacts are local review evidence.

## Private Chrome verification

1. Open `http://127.0.0.1:5173/#/login`, hard-refresh (Ctrl+Shift+R), then set Chrome
   zoom to 100% with Ctrl+0. Do not change Windows display settings for this check.
2. Sign in manually with your existing credentials and authenticator, privately.
   Confirm the concise heading, guidance, primary action and assistance.
3. To inspect recovery mode without consuming a code, click **Use a recovery code**,
   check the input and **Use authenticator code** toggle, and switch back without
   submitting a recovery code. Do not deliberately fail verification on a real
   account; invalid-code behavior was verified in fixtures.
4. Check keyboard Tab/Shift+Tab focus, show-password action, desktop/laptop layout
   and mobile viewport at 390/360 widths. Compare Account, Settings and dialog input
   text with auth input text; password policy and actual credentials are unchanged.
5. For remaining softness, compare the same viewport/100% zoom locally on Windows
   and through the remote client, using an original-resolution PNG rather than a
   resized chat image. A screen with no secrets is sufficient. Differences confined
   to remote viewing need remote-display diagnosis; they are not grounds for
   speculative app CSS changes.

Phase 0 stops here. Departments/Employees work requires approval of the next phase.
