# Reports export contract — Phase 4F

Version **4F.1**, verified October 19, 2026 (America/Los_Angeles). Implementation:
`apps/api/app/domains/governance/router.py` and `pdf.py`.
Machine-readable subset: [reports.openapi.json](reports.openapi.json).

## Supported data and shared filters

All formats use the same `report_data` query and projection. No monitoring
feature flags or agent collectors are needed for these administration records.

| `kind`                | Data / date basis                                                                          | Exported columns                                                                                     |
| --------------------- | ------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------- |
| `inventory` (default) | Persisted devices; UTC first enrollment date; current assignment and connectivity snapshot | id, hostname, device_uid, agent_version, connection_status, last_seen_at, employee_id, department_id |
| `assignments`         | Persisted assignment history; UTC assignment start date; immutable assignment department   | id, device_id, employee_id, department_id, assigned_at, unassigned_at                                |
| `alerts`              | Persisted alerts; UTC event date and event-time department                                 | id, rule_name, event_summary, severity, status, device_id, department_id, occurred_at                |

`q`: optional literal search, maximum 120 characters, same semantics as the
existing list/CSV implementation. Inventory searches existing device inventory
fields; assignments search device hostname; alerts search rule name/event summary.
`date_from` and `date_to`: optional ISO dates. Start is inclusive UTC midnight;
through includes the whole UTC day. Both supplied: ordered, at most 366 days
apart. One-sided dates retain existing behavior. `9999-12-31` as through is rejected.
Whitespace-only search means all matching records in the authorized scope.

The server derives scope from the authenticated account, never from request IDs.
Only actual Super Admin has organization-wide scope; other accounts use explicit
department assignments. Inventory uses current assignment; historical assignments
and alerts use their recorded department. No scope yields no rows. The application
has a single organization model; this change adds no cross-organization access.

## Existing GET list and CSV — preserved

`GET /api/v1/governance/reports`

Query: filters above plus `page` (>=1, default 1), `page_size` (1–100, default 20),
`format` (`json`, `csv`, `csv_data`; default `json`). JSON requires `reports:view`;
CSV requires both `reports:view` and `reports:export`. These GETs remain read-only.

JSON: `{data:{items,columns,total,page,page_size,date_basis,notice,export_formats}}`.
New additive field `export_formats: ["csv", "pdf"]` advertises server capability;
it does not grant permission. An older server omitting it leaves PDF disabled.
CSV exports all filtered rows, maximum 10,000, independent of current page.
Existing spreadsheet formula escaping, filenames, response envelopes and media
types remain unchanged. No new audit writes are added to CSV GETs.

## Genuine audited PDF

`POST /api/v1/governance/reports/pdf`

JSON body (unknown fields rejected; no pagination or caller-supplied scope):

```json
{
  "kind": "inventory",
  "q": "workstation",
  "date_from": "2026-10-01",
  "date_to": "2026-10-18"
}
```

Requires **both `reports:view` and `reports:export`**, a valid active session,
and the existing governance fresh-MFA gate (MFA-strength login within five minutes).
Cookie requests require the established allowed Origin and
`X-LingaaSys-Request: browser`. Existing bearer authentication remains supported.
No permissions, MFA policy or session lifetimes were changed.

Success: binary `200 application/pdf`, beginning `%PDF-`, with:

```text
Content-Disposition: attachment; filename="lingaasys360-inventory.pdf"
Cache-Control: no-store
X-Content-Type-Options: nosniff
```

Filename varies only by the three allowed kind values. The frontend downloads the
authenticated response Blob, using the same fixed filename convention. It neither
builds PDF content nor follows a public document URL.

The PDF contains the approved original logo, title, UTC generation time, applied
search/date filters, data basis, scope explanation, total exported records, tables
with repeated column headings, and page numbers. Empty datasets produce an
explanatory PDF. Null data is marked rather than invented. No monitoring content,
account credentials, session tokens or agent credentials are selected.

Only successful generation and audit commit return the PDF. Audit action:
`report.pdf_exported`; metadata allowlist: `kind`, `row_count`, `date_from`,
`date_to`, `search_applied`, `format`. Actor and request source IP use existing
audit handling. Search strings and row contents are not recorded. Single-department
exports carry that immutable audit scope; multi-department/root exports are global
security events visible under existing audit rules. This records preparation,
not proof the browser saved the download. No application report file is retained.

### Errors and limits

Errors use the existing `{error:{code,message,...}}` envelope; clients must not
attempt to download an error body as PDF.

| Status | Meaning / client action                                                                                                |
| ------ | ---------------------------------------------------------------------------------------------------------------------- |
| 401    | Missing, revoked or expired session; existing login handling                                                           |
| 403    | Missing permission, invalid cookie CSRF headers, or `fresh_mfa_required`; sign out and sign in with MFA when requested |
| 422    | Unsupported report, invalid filters, unknown body fields, or rendering limits; narrow filters or use CSV               |
| 503    | Both PDF generation slots occupied in this process; `Retry-After: 5`; retry                                            |
| 500    | Unexpected generation/storage/audit failure; existing redacted error handling; no successful document response         |

Limits: **1,000 rows**, 2,000 characters per cell/metadata paragraph, 600,000 input
characters overall, 100 pages, 10 MiB output. Two concurrent exports per process.
A 15-second cooperative layout deadline is checked between flowables/pages;
this is not a hard process-kill CPU timeout or database statement timeout.
Limits reject the export rather than silently omitting rows/text. Very tall cells
that cannot fit a page are rejected. Existing global request/session protections
remain active. Multi-worker deployments multiply the per-process concurrency limit.

ReportLab 5.0.1 uses local raster/logo and embedded Bitstream Vera fonts. Data is
XML-escaped before paragraph layout: it cannot supply markup, external images,
links, scripts or fonts. Unsupported font glyphs/control characters are shown as
explicit `[U+XXXX]` code points with a note; CSV preserves original text. Full
shaping of every writing system is not claimed.

## Installation and compatibility

Install the updated `apps/api` package dependencies (`reportlab>=5.0.1,<6`).
The logo is bundled under its Python package; deployment does not require the web
source tree. The existing app restart process loads the endpoint. **No migration,
monitoring activation, role change or security-setting change is required.**
Normal exports intentionally append audit records after deployment. Validation
for this phase used only isolated fixtures, never the live Windows database.

Attendance/activity/productivity/screenshot/USB/usage monitoring PDFs remain
unsupported. They require separate contracts and genuinely available collection
and consent controls; this implementation does not start Windows Agent work.

References: [ReportLab tables](https://docs.reportlab.com/reportlab/userguide/ch7_tables/),
[embedded fonts](https://docs.reportlab.com/reportlab/userguide/ch3_fonts/),
[paragraph markup](https://docs.reportlab.com/reportlab/userguide/ch6_paragraphs/).
