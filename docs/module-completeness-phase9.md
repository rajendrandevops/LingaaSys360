# Sunday Phase 9: module completeness and publication hygiene

Completed 20 November 2026, continuing the 15 November sprint. Source and synthetic
integration evidence only; no deployment or operational account was accessed.

## Module completeness

Working means the stated existing scope works in isolated tests. Partial means
useful functionality exists with the listed gaps. Blocked means the requested
end-to-end capability cannot currently operate. None of these classifications
attests deployed flags, schema, transport or endpoint readiness.

| Module                       | Status  | Existing scope and limits                                                                                                                    |
| ---------------------------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| Dashboard                    | Working | Authorized stored summaries and whole-card navigation; not live endpoint telemetry.                                                          |
| Departments                  | Working | Scoped paginated directories, employee membership and assigned-device summaries.                                                             |
| Employee Management          | Working | Existing directory, identifiers, category and UUID-based relationships; no HRMS import or organizational-level mapping.                      |
| Employee 360                 | Partial | Employee context, devices and existing security/observation views; unavailable collectors do not become available here.                      |
| Devices / Unassigned         | Working | Enrollment identity, received heartbeats, paginated search, explicit UUID assignment and history; connectivity is a receipt-age calculation. |
| Agent Management             | Partial | Authorized artifact catalog/integrity and enrollment foundation; no approved signed production installer is supplied.                        |
| Live View                    | Blocked | Session request/control records exist; endpoint consent transport, streaming and remote control are unavailable.                             |
| Screenshots                  | Partial | Authorized stored-image foundation; endpoint capture is not implemented.                                                                     |
| USB Events                   | Partial | Root-authorized stored observations and masking; endpoint detection is not implemented.                                                      |
| Application / URL Monitoring | Partial | Authorized stored observations and aggregates; collection is not implemented.                                                                |
| Attendance                   | Partial | Manual/stored records; automatic endpoint attendance is not implemented.                                                                     |
| Activity                     | Partial | Stored timeline foundation; active/idle collection is not implemented.                                                                       |
| Productivity                 | Partial | Approved stored aggregates and rules; no live employee-performance measurement.                                                              |
| Reports                      | Working | Existing scoped administrative CSV/PDF exports and filters; unavailable collection cannot supply complete endpoint reports.                  |
| Alerts                       | Partial | Stored observations and supported manual operations; no automatic endpoint detector or dispatch pipeline.                                    |
| Policies                     | Partial | Scoped configuration, CRUD and audit; configuration is not endpoint enforcement.                                                             |
| Notifications                | Partial | Existing SMTP configuration and authorized test flow; no automatic alert delivery, inbox or email MFA.                                       |
| Audit Logs                   | Working | Existing authorized/root-restricted event views; no invented audit export.                                                                   |
| User Management              | Working | Existing permission-protected operations; global administrative-directory scope policy remains unresolved and unchanged.                     |
| Roles / Permissions          | Working | Existing protected management, authority and freshness checks.                                                                               |
| Settings                     | Working | Existing supported organization/security/privacy/SMTP/branding forms; retention settings do not establish collection or automated deletion.  |
| My Account                   | Partial | Server-confirmed profile/password and current-factor management; no session inventory or additive passkey CRUD.                              |

Not Implemented capability rows: active/idle collector, screenshot collector, USB
detection, application/browser collector, Live View stream/remote control and
endpoint-consent transport. Their stored-record modules are not misclassified as
entirely absent. WebAuthn activation remains blocked on qualified HTTPS/RP/origin,
schema, rollout and authenticator prerequisites. No custom cross-device QR protocol
or credential inventory was introduced.

## Corrections

- The empty Department's employee action now opens the existing Employees route
  with its Department UUID. It previously opened Devices with misleading intent.
- Shared navigation descriptions distinguish stored observations from collection
  and avoid promising account session inventory. Actual monitoring pages already
  had capability-aware unavailable states; these remain intact.
- Production Vite builds disable bulk public-directory copying and explicitly
  emit only the unchanged approved infinity PNG and current favicon. All original
  artwork, provenance and reference archives remain in the source tree.

The original reference ZIP was 2,834,306 bytes. Actual public assets excluded from
the new build total 8,092,533 bytes. Total output changes from 10,865,115 to
2,772,802 bytes; the small difference from the public-asset delta is changed JS.
Synthetic future archive/database/key/dotenv files in the isolated build workspace
are also excluded. This is a production-publication allowlist, not a promise that
the development public directory is private. New runtime public assets require
explicit review and allowlist updates.

## Verification and boundaries

The focused units record three failures before correction and four passes after.
The real production-React baseline records ten wrong-destination failures; final
module checks pass all 184, including keyboard activation and Department UUID
context. Both themes and 320/390/768/1024/1440px widths are exercised. Root-only
USB, denied User/Audit routes and disabled collection make no unauthorized reads
or business mutations in those fixtures.

Full frontend units pass 268; the guarded API suite passes 914 with zero isolation
violations. Search/navigation passes 216; the all-page accessibility/responsive
matrix passes 1,473. Existing module tests cover stored/manual operations and
Live View records without streaming. Additional assignment/account/Settings/MFA
results and exact commands are recorded in the external Phase 9 task report.

Employee ID/EC/name lookup remains a search mechanism; actual assignment uses the
selected employee UUID, explicit confirmation and existing server authorization.
Category is not L1/L2/L3/Manager/HR organizational level. Hostname/IP is not
authority. Heartbeat acceptance is not an independent live probe or service-health
attestation. No runtime flag, credential, identity or authorization contract changed.

Only three original files changed: Vite configuration, navigation descriptions and
the Department action. All have pre-edit hash-verified external backups. The task
report records final preservation, test receipts and a task-only patch. Recovery
requires comparing final hashes and verifying backups before restoring only those
specific bytes; stop on later edits and never reset the working tree.

Existing dependency advisories, administrative-account policy, PostgreSQL/native
installer/signing/removal gates and physical-authenticator qualification remain.
Chrome synthetic results do not certify real TLS, PostgreSQL, live data, screen
readers, other engines or full WCAG compliance. Production readiness is not claimed.
No Agent, installer, backend, migration, staging, service or dependency-environment
change occurred. Stop after Phase 9; Phase 10 is not authorized by this work.
