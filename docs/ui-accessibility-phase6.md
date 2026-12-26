# Sunday Phase 6: shared UI accessibility refinement

15 November 2026. Targeted source refinements; no deployment or runtime activation.

The existing navy/white palette, dark theme, approved infinity artwork, layouts,
routes and capability restrictions remain in place. Changes address measured
interaction and contrast defects rather than introducing a new visual system.

- Toast expiry pauses while the notification region contains keyboard focus or
  the pointer. Leaving both starts a fresh 4.5-second interval. Explicit dismissal
  remains available; empty stacks reset the pause state. This changes presentation
  timers only, not session, MFA or authorization expiry.
- Toast symbols use the existing success/danger foreground and background tokens
  in both themes. Previously the pale dark-theme text inherited onto a pale symbol
  background. Unbroken messages wrap inside the available width, and the dismiss
  control has a 32-pixel minimum target without shrinking into long text.
- Shared form placeholders use the existing secondary-text token at full opacity.
  Labels remain separate; placeholders are not substitutes for accessible labels.
- Login inputs have a stronger idle border and an opaque blue three-pixel focus
  ring. The auth card remains light in both themes. The existing floating backdrop
  and reduced-motion rule are unchanged.
- Organization logo uses an h2 below Settings' h1. Its upload, preview, authorization
  and validation contracts are unchanged.

`apps/web/tests/toast-accessibility.test.mjs` exercises expiry pause/resume, focus
movement inside/outside the region, empty-stack recovery, cleanup and existing
notification bounds. `verify_ui_refinement_browser.py` runs actual production React
assets with intercepted synthetic APIs, plus the actual Toast component. It covers
five viewport widths in both themes, computed placeholder/symbol/focus contrast,
long messages, keyboard focus, pointer interaction and normal/reduced motion.
`--audit` also visits the existing application modules and checks document width,
main headings and nested interactive markup. `--baseline` records prior failures
without suppressing their results. Outputs must be fresh external directories.

Example after building into an approved external directory:

```powershell
& .\.venv\Scripts\python.exe -B apps/web/tests/verify_ui_refinement_browser.py `
  --assets 'C:\ApprovedQA\production-assets' `
  --workspace 'C:\ApprovedQA\locked-frontend-workspace' `
  --output 'C:\ApprovedQA\phase6-results-FRESH' --audit
```

Use the task report for exact commands, measurements, screenshots, regression
results and verified backup hashes. The browser substitutes synthetic responses
and blocks external requests; it does not attest live TLS/cookies/API authorization,
physical mobile input, screen-reader speech or another browser engine. Passing
sampled contrast and keyboard checks is not full WCAG 2.2 AA certification.

Notifications retain their existing three-item bound. New notifications can still
evict older ones, and manual dismissal removes its focused button; this phase does
not claim a persistent notification history or exhaustive focus restoration.
Existing custom history scroll restoration, previously documented dependency
advisories and unavailable Agent features are not changed by this work.

Before rollback, obtain explicit instruction, verify the current final hashes and
their corresponding original backup hashes, then restore only those specific
bytes. Stop if a later edit exists. Never reset the working tree or undo another
phase. Phase 7 is not started.
