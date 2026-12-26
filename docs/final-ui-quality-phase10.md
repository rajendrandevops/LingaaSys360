# Phase 10: final source and isolated UI quality gate

21 November 2026. This gate covers the existing application with synthetic data,
production React assets and isolated APIs. It does not authorize deployment or
Agent development. Native captures and machine-readable receipts are in
`%TEMP%\LingaaSys360-Phase10-20261121-091718`.

## Corrections

- Reports prioritize identifying/status/time columns without removing fields or
  changing server projections or exports. The identifying column remains visible
  while wide datasets scroll. Compact projections avoid the blanket wide-table
  minimum; date/search controls use a responsive grid.
- Department/Employee cards now apply below 1200px. Actual 1024px captures showed
  fragmented narrow table headings at the previous breakpoint.
- Device snapshot timestamps use the existing safe formatter. A missing or invalid
  timestamp says time unavailable. The initial incomplete fixture was corrected;
  it does not demonstrate an invalid timestamp from the deployed API.
- Department details no longer describe working assignments as future work.
  The heartbeat-policy action uses shared button styling. An unavailable permission
  catalog explains why Create Role is disabled; its authority checks are unchanged.
- Vite is 6.4.6 and typescript-eslint is 8.73.0. Its supported dependency chain uses
  minimatch 11.0.9, without a forced override. Exact npm integrity locks and a fresh
  external npm ci were verified. Shared development dependencies remain unchanged.

## Verification and boundaries

The final route matrix renders 26 route states in both themes at 320, 390, 768,
1024, 1280, 1440 and 1920 pixels, including native initial/scrolled captures.
Separate suites exercise Reports projections, loading/error/empty/denied states,
pickers, assignment dialogs, drawers, policy forms, Login/MFA and account settings.
Screenshots were opened for visual review; automated assertions alone are not the
acceptance criterion. The external report distinguishes reviewed samples from
the complete automated capture matrix.

The full isolated API suite passes 914 tests; frontend units pass 271. Existing
scope, MFA, virtual WebAuthn, actual image decoding/persistence, UUID assignment,
conflict/history, account/session, CSP, report export and navigation suites pass.
TypeScript, ESLint and production build pass. Broad API formatting still identifies
17 pre-existing unchanged files; no broad formatter was applied.

The final npm audits match no known advisories. OSV matches none of the 43 exact
Linux Python lock versions at the check time. These results are not a guarantee
that vulnerabilities do not exist. Review the pinned receipts before provisioning
a separate clean runtime. Vite's corrected issue concerns development-server
exposure; no development server was started for this gate.

Reports intentionally retain scrolling for wide export datasets. Capability-disabled
monitoring pages remain disabled; stored observations do not imply endpoint
collection. No full WCAG certification, screen-reader speech, cross-browser,
physical-authenticator, live TLS/cookie/mail, PostgreSQL, Linux image or production
performance qualification is claimed. Administrative-account directory scope still
requires the organization policy decision documented in Phase 2.

## Preservation and recovery

Eight existing files have task-specific, hash-verified original backups. The
external report contains baseline/final hashes, exact changed files, a task-only
patch, source preservation and native screenshot manifests. All previous phase
changes and artifacts are retained. No rollback was performed.

After an explicit rollback instruction only, compare each current file with its
recorded final hash, reverify the matching original backup and restore only those
bytes. Stop on a later edit. Never reset the working tree or undo another phase.

No service/database/container lifecycle, migration, staging connection, enrolled
credential access, feature activation, publication or deployment occurred.
Operational release remains blocked by its separate qualification gates. See
[the Agent handoff](agent-handoff-phase10.md). Stop after Phase 10.

References: [Vite advisory](https://github.com/vitejs/vite/security/advisories/GHSA-p4f5-76q4-ffq7),
[minimatch advisory](https://github.com/advisories/GHSA-g3hv-75wg-m249).
