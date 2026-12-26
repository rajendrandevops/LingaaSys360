# LingaaSys infinity branding - 14 November 2026

The approved user-supplied PNG is `apps/web/public/brand/lingaasys-infinity.png`.
Original dimensions: 2172 x 724. Original bytes: 877597. SHA-256:
`0f489c95c8db4158d6a6145b5a900f0b344711e35d4ee0de17a8dd18dd512c14`.

The file is used directly and remains byte-identical. No recolor, redraw, crop,
filter or blend is applied to the official image. Shared sidebar/login/recovery
branding preserves the complete wordmark, infinity symbol and tagline. Collapsed
navigation displays a contained miniature of the same full artwork; expand/pin
navigation for the full-size treatment. Tiny favicon/collapsed tagline readability
is inherently limited by the available pixels; complete accessible text remains.

The browser favicon is a square SVG **container** embedding the exact original PNG,
with preserveAspectRatio and vertical letterboxing. It adds no drawn glyph, edits
no raster pixel, and keeps the old favicon.svg. The browser title is LingaaSys?.
The old composite login background contained visible old-product branding and is
no longer rendered; its original PNG and all older assets remain in the repository.
The existing navy gradient/decoration/motion preference behavior is retained.

Only the legacy default organization display name is aliased to the new product
name; persisted data, customer organization names and uploaded customer logos retain
their existing override. Nothing writes a logo/name into the database automatically.
If a deployment explicitly configured an old product logo as a custom organization
logo, review/update that setting through its authorized workflow; source code does
not overwrite customer configuration. Windows service/agent names, API paths,
database/Docker identities, local-storage keys and download compatibility remain.
Backend PDF-template artwork is not a frontend asset and remains unchanged.

Tests cover the exact original artwork hash/dimensions, full/collapsed components,
customer overrides, favicon embedding, title, responsive computed proportions and
light/dark browser rendering. Existing VM test loaders resolve the real new static
branding module without changing security expectations. Existing browser harnesses
accept the new asset as well as old assets for retained baseline comparisons.
No real account, private QR/code or deployment is used for branding screenshots.
