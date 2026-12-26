# Phase 3: secure organization-logo uploads

15 November 2026. Source implementation and isolated qualification. No deployed
logo, approved artwork, runtime configuration, database or service was changed.

The former endpoint checked an image magic prefix and persisted the original
bytes. A truncated PNG therefore returned HTTP 200. The new validator checks
container framing, declared MIME versus decoded format, image integrity and full
pixel decoding before creating or changing the organization profile or audit row.

Accepted inputs are static PNG, JPEG and WebP. Limits are 5 MiB encoded input,
4096 pixels per side, four million pixels total and 5 MiB normalized output.
PNG framing/CRC and compressed metadata are checked before Pillow parses them;
PNG ancillary metadata has a cumulative 64 KiB budget. WebP canvas dimensions are
checked before its native decoder is constructed. Animation is rejected. Pillow
decompression warnings/errors fail closed; its global decoder limits and truncated
image policy are not relaxed.

Accepted pixels are EXIF-oriented and copied to a fresh RGB/RGBA PNG. Transparency
is retained; EXIF, ICC, text and other input metadata are not copied. Color profiles
are removed rather than converted, so some color-managed inputs can look different.
Only validated normalized bytes, their PNG MIME type and digest are persisted.

The upload route has a streaming multipart budget of 5 MiB plus 64 KiB framing
overhead. Two processing slots per API worker bound active validation/persistence;
additional uploads receive a retryable 503. Decoding runs outside the event loop.
These bounds do not constitute an OS process sandbox or a hard CPU-time deadline.
Overall worker count, HTTP concurrency, disk-spooling limits and reverse-proxy
limits still need deployment capacity qualification.

Existing Super Admin, permission, recent-authentication, audit and response-envelope
contracts remain. Rejections occur before profile/audit modification. Existing
stored logos are not rewritten or retroactively validated. Public retrieval retains
the existing cache/ETag behavior and adds nosniff and an inline disposition with a
fixed filename. This phase does not alter the visibility of public branding.

The Organization Settings section now offers a labelled file input, accepted-format
and limit guidance, saved-logo preview, indeterminate upload/validation status,
server errors and confirmation only after API success. Rejection keeps the prior
preview. Duplicate submits are blocked. Fetch does not expose upload-byte progress;
no percentage is invented. Read-only users cannot select or upload files. The
approved LingaaSys infinity artwork and previous branding assets are unchanged.

Tests use synthetic images and accounts with the Phase 2 Pillow 13.0.0 overlay and
isolated Vite 6.4.5 dependencies. The shared Python and npm environments are not
replaced. Browser upload tests use actual production frontend assets and forward
multipart bytes to the real in-memory FastAPI application. This qualifies source
integration, not deployed TLS/cookies, PostgreSQL, physical devices or live branding.

See the external Sunday Phase 3 report for exact test counts, evidence paths,
before-change failure, verified backups and preservation hashes. Any deployment
must separately build and qualify the reviewed Phase 2 dependency manifests.
There is no schema migration or automatic deployment in this phase. Stop after
Phase 3; search/navigation work remains a separate scope.

Container-header checks follow the [WebP container specification](https://developers.google.com/speed/webp/docs/riff_container).
