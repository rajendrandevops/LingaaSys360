# Sunday Phase 8: governance and response hardening

15 November 2026. Source and synthetic qualification only; no deployment.

Policies now distinguishes a failed directory request from an empty successful
result. An initial failure offers Retry even when pagination has never loaded.
Failed reads hide stale rows/counts; retry retains filters and places focus on the
stable page heading before removing its button. Existing create/edit/delete,
scope, duplicate handling, audit and explicit configuration-only boundaries remain.

Returned API responses receive nosniff, DENY framing and same-origin referrer
policy. Paths under /api/v1 receive a deny-by-default document CSP and no-store.
Existing no-store directives, including private artifact-download cache policy,
are preserved. Successful public organization-logo retrieval retains its existing
five-minute public cache and ETag; failures and private logo mutations do not.
Development Swagger documents outside /api/v1 retain their current behavior.

The packaged HTTPS proxy adds a separate frontend CSP: no default resources,
same-origin scripts/styles/fonts/connections, self/data/blob images, no frames,
objects, workers or embedding, and constrained base/form navigation. Data images
support existing TOTP QR images and blob images support existing media previews.
There is no unsafe-inline, unsafe-eval or wildcard allowance. Existing HSTS and
TLS settings remain. The proxy owns duplicate nosniff/framing/referrer headers
while preserving the API's additional restrictive CSP, so both policies apply.

Production React browser tests enforce that exact proxy CSP. They cover policy
failure/retry/cancel and keyboard focus, governance routes, real browser CSV/PDF
downloads, account/login/logout/expiry, real in-memory API logo uploads and
synthetic TOTP QR rendering. The download fixture uses the actual local bounded
PDF renderer; API authorization and filtered PDF contents are independently
tested by the full guarded API suite. Separate negative tests demonstrate that
inline script execution is refused. Automation init scripts are fixture plumbing,
not scripts served by the application.

Reports retain kind/search/UTC-date/page filters and authorization-derived scope.
They have no newly invented explicit department selector. Existing CSV formula
escaping, PDF text escaping/bounds, literal dataset filenames, export permission,
existing write/PDF recent-MFA gates, event-time alert/audit scope and root-only restrictions remain. Audit
export and unsupported automated enforcement/dispatch are not fabricated. CSV
remains the existing authorized GET export without a new audit-write side effect;
successful PDF preparation retains its existing audited POST contract.

Tests add private-cache/error-header checks and malformed report/export inputs.
Packaging tests render non-secret example Compose configurations without an
engine. These are not actual Nginx syntax/runtime, Linux image, deployed TLS,
cookie, PostgreSQL, physical-authenticator or production performance qualification.
API headers cover returned/handled responses; raw framework/unhandled failures
and external error pages require separate deployed-path qualification. HTTPS
proxy security headers use always; HSTS is still HTTPS-only.

The external Phase 8 report records failures before fixes, final results,
screenshots, exact backup/source hashes and recovery instructions. All previous
phases, credentials, Agent/installer, migration history, admin-read policy and
rollout remain intact. No Phase 9 work starts automatically.

The policies follow the [W3C CSP model](https://www.w3.org/TR/CSP3/) and
[Nginx header inheritance rules](https://nginx.org/en/docs/http/ngx_http_headers_module.html).
