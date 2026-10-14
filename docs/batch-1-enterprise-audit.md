# Enterprise monitoring roadmap: Batch 1 boundary

Reviewed locally on 2026-10-10. The release target includes administration, live monitoring, and a Windows agent. Batch 1 changes only the web and administration API experience. No telemetry collector, screenshot path, agent privilege, or database migration was added here.

## Current architecture and readiness

```mermaid
flowchart LR
  Browser[React / Vite UI] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  Agent[Windows agent prototype] -->|enroll and heartbeat| API
  API -. no ingestion contract yet .-> Timeline[Activity timeline UI]
```

Authentication, mandatory TOTP MFA, account administration, departments, employees, devices, assignments, and enrollment/heartbeat routes exist. The employee activity endpoint explicitly returns `not_implemented` with no intervals. Screenshot, app/URL, USB, live-view, and attendance collection are unavailable. The web UI must continue to say so; sample timeline data remains browser-only. The agent service runtime sends heartbeats, but there is no validated Windows installer/service lifecycle or enterprise monitoring collector. The current Alembic head is `e53a7f4b2c19`; it was applied to the local development database in the separately approved rollout preceding this batch. No Batch 1 migration is needed: `users.email` is already nullable.

The remaining production security gate is server-side department scoping. A Department Manager role exists, but explicit administrator-to-department assignments and historical object-level checks do not. Device assignment is temporarily Super Admin only. Do not enable real telemetry collection or broad Department Manager access until that gate is implemented and tested. MFA, session generation, and isolated test fixtures are present, but production deployment, abuse controls, retention enforcement, and Windows validation still need staged review.

### Current entities and proposed extension

| Entity         | Current contract                                                                                  | Later extension requiring review                                                          |
| -------------- | ------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Employee       | Immutable UUID, employee code, optional name/EC number, category, department and status           | Effective-dated department history, consent and retention policy binding                  |
| Device         | Server UUID, agent installation UID, mutable hostname/IP, platform metadata and connection status | Rotatable cryptographic identity, inventory versions, retirement and revocation lifecycle |
| Assignment     | Employee/device association and history                                                           | Validated effective-time attribution across transfer and concurrent Windows sessions      |
| Authentication | Mandatory MFA challenges, sessions and security generation                                        | Department assignments and object-level access policy                                     |
| Activity       | Read-only `not_implemented` response and browser-only sample                                      | Raw event store, deduplicated state intervals and derived summaries                       |

The agent/server exchange should use TLS, a one-time enrollment authorization, server-issued immutable device ID, and a protected device credential bound to that ID. Later event uploads need idempotency keys, bounded batches, explicit acknowledgement, credential rotation/revocation, a protected bounded offline queue, and separate device, user-session, and event clocks. IP address is display metadata, never device identity. A Windows service cannot observe an interactive desktop directly from Session 0; any approved desktop observations require a separate user-session component with a narrow authenticated IPC boundary. Package signing, Windows service integration, and lab validation are pending.

## Batch 1 implementation

- Keep the original sidebar logo and account menu; remove the redundant lower brand card.
- Return `actor_username` for audit entries from the user table, including soft-deleted users. Keep `actor_user_id` for traceability. For a missing actor, display “Former user”; keep “System / unauthenticated” for null actors. Historical hard-deleted users cannot be named without a future immutable display snapshot.
- Permit admin-created users without email. Validate uniqueness only for supplied addresses. Keep the mandatory MFA policy and TOTP enrollment challenge unchanged; email is not a fallback factor.
- Show a searchable employee list and selected employee summary in each department. Persist selection in `department`, `section`, and `employee` hash parameters; the selected ID is resolved only among employees assigned to that department. Link to Employee 360 using the immutable employee ID and department context. On narrow screens, show the selected detail with a return-to-list link.

## Staged data and security design for later approval

1. Add explicit `user_department_assignments` with unique `(user_id, department_id)` and effective dates; enforce scope in every query and object action, including search, dashboard, exports, audit, devices, employees, and historical assignments. Unassigned records require a privileged exception path. Transfers use event-time department attribution rather than today’s department alone.
2. Specify versioned, device-bound ingestion envelopes with event ID, device ID, boot/session IDs, UTC occurrence and receipt times, offset, sequence, and consent-policy version. Authenticate each device, deduplicate event IDs, cap batch size, quarantine invalid or stale events, and document retry/backpressure behavior. Store raw events separately from derived intervals.
3. Derive attendance from explicit login/logout and approved attendance events, not uptime or heartbeat. Derive ACTIVE/IDLE only from approved state transitions; BREAK only from explicit break signals; gaps are UNKNOWN or OFFLINE. Clip intervals to reporting windows, deduplicate and resolve overlaps, preserve original timestamps and offsets, and version recalculation rules.
4. Treat screenshots and live view as separate high-sensitivity features: explicit policy and user notice, per-session authorization, short-lived grants, access audit, rate/retention limits, secure object storage, encryption, and deletion. Do not start capture through an ordinary page visit. Do not store full browser URLs or page content in general activity records.
5. Design Windows installation and uninstall as managed workflows: signed packages, protected device credentials, operator authorization, device revocation and audit, uninstall token expiry and single use, and recovery for offline endpoints. Validate service lifecycle and upgrades on disposable Windows machines before publishing artifacts.
6. Establish deployment gates: isolated PostgreSQL migration/recovery rehearsal, complete backend/UI/agent suites, browser accessibility and mobile checks, package provenance and vulnerability review, staging telemetry with consenting synthetic users, retention/deletion verification, operational alerts, and incident/backup drills.

For attendance, an interactive Windows login starts an observed session, not a work interval. Logout closes that session. Missing logout, shutdown, sleep, disconnect, agent outage and clock discontinuity create an explicit unknown boundary requiring review; they never extend active time. A locked session is distinct from idle or break. Multiple users and remote desktop sessions require unique OS session IDs; the same device assignment cannot by itself prove which employee used a session. Store instants in UTC with the source offset and derive reporting days using the configured business timezone. Keep correction records and original events so derived results can be recomputed and audited.

The UI plan retains the existing visual system and top-left logo. Batch 1 establishes the Department employee list/detail pattern. Later batches should apply the same employee context to Devices, Activity, Attendance, Apps/URLs, Alerts, and Reports, with permission-aware empty and failure states. Dashboard and monitoring charts must identify their data source and observation window; no zero or sample preview may masquerade as live telemetry. Accessibility and responsive audits remain required.

## Priority and release decision

**P0:** department/object authorization and ingestion security design. **P1:** Windows agent lifecycle, event transport, durable ingestion and timeline/attendance derivation. **P2:** screenshots/live view with separate consent and audit controls. **P3:** installer distribution, deployment automation, accessibility, observability, and recovery drills. Production release remains **NO-GO** until these are implemented and independently verified. No later batch begins without a separate approval checkpoint.
