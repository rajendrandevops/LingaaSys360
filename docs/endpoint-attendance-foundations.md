# Endpoint, attendance and activity foundations / activation checklist

Updated 2026-10-20 (America/Los_Angeles). This is an implementation audit and
bounded foundation milestone, **not agent deployment or monitoring activation**.
The existing Windows Agent and live application data were not changed.

## Current implementation and reuse

| Requirement | Current source / actual behavior | Remaining work |
| --- | --- | --- |
| Authorized install/service | `apps/agent/packaging/windows/LingaaSys360Agent.wxs`, `windows/service.py`, `windows/win32_service.py`; visible installer source, LocalService identity, ordered lifecycle operations | Signed MSI, clean Windows VM install/repair/upgrade/uninstall and crash-restart evidence; no service installed here |
| Enrollment/identity | Agent `enrollment.py`, `state.py`; API `domains/devices/router.py`, `service.py`; authorized single-use enrollment and device-bound credential | Operator-approved credential replacement UX and VM validation |
| Heartbeat/inventory/reconnect | Agent `heartbeat.py`, `service_runtime.py`, `transport.py`, `metadata.py`; bounded HTTP, jitter/backoff, interruptible shutdown, credential rejection handling | Hung inventory cancellation, SCM failure recovery policy and longer offline soak tests |
| DPAPI/logs | `credentials.py`, `windows/security.py`, `logging_config.py`; machine DPAPI plus restricted ACLs, rotated redacted JSON logs | Verify administrator-to-LocalService decryption and all failure/repair cases in VM; per-service SID isolation remains pending |
| Device assignment | `DeviceAssignment` history, unique active assignment, department snapshot, authorized assignment/unassignment APIs and directory search | New employee master fields need separate domain design/migration; do not add duplicate copies to device records |
| Manual attendance | `monitoring/foundation_schemas.py`, `models.py`, `foundation_router.py`; explicit source `manual`, timezone-aware shift validation, versioned corrections and audits | Approved external attendance integration; no heartbeat inference |
| Activity / usage | Opt-in validated operator-import observation store, event-time assignment binding, scoped timeline and union aggregates | Trusted endpoint collector/session attribution, active-only usage integration and late/offline reconciliation |
| Screenshots | Private encrypted storage, bounded sanitized images, authorized audited access/deletion and retention | Endpoint consent channel and activity-aware collector; no capture implementation |
| Live View | Scoped approval/request, expiry, termination contracts; positive endpoint consent/streaming explicitly unavailable | Endpoint approval channel and separately approved streaming design; remote control out of scope |
| Offline/update/uninstall | Reconnection and visible service removal exist; no offline event spool, signed update engine or server-issued uninstall grant | See gates below; do not claim production tamper resistance |

No ZKTeco connector was found in current source. Its device authentication,
clock/timezone mapping, employee ID mapping, event deduplication, import approval
and immutable correction workflow need a separate integration proposal. A
biometric device event is not interchangeable with Windows logon or heartbeat.
Do not import fingerprint templates or other biometric secrets into this app.

## Device and employee contracts

Existing device identity is immutable `id` (UUID) and registered `device_uid`;
IP is mutable observation metadata, never a credential or stable identity.
`hostname`, operating system/version/architecture, `agent_version`, enrollment
status, last-seen receipt time and heartbeat inventory/health/service fields use
existing authorized APIs. Never infer running service status from an open port.

Existing assignment joins employee `employee_code` (Employee ID), nullable
`ec_number`, `display_name`, `category`, department and status through employee
UUID. Device hostname and observed/local IPs remain on device/heartbeat records.
Assignment history retains `assigned_by_user_id`, `assigned_at`, `unassigned_at`
and event-time department. Employee department changes use the existing history
workflow; no rewrite of old monitoring attribution.

Current Device directory search covers hostname, registered UID, observed IP,
OS, employee ID/name/EC number. Department/employee filters are server-scoped.
`customer`, employee `designation` and employee `manager` are **not implemented
master-data fields**. Department `manager_name` is an existing separate display
field, not an employee-manager relationship. Do not overload RBAC role names.
A follow-up should define nullable employee master relationships with authorized
CRUD, validation, search and audited history, then expose read-only assignment
previews via joins. No such schema or live records were added in this milestone.

## Implemented pure foundations

`apps/api/app/domains/monitoring/endpoint_foundations.py` is executable tested
policy/accounting code with **no route, DB, network, Windows API or collector
connection**. It is deliberately not wired into existing report semantics.

- `Window`, `StateInterval`, `UsageInterval`, `IntervalInput`: strict bounded
  timezone-aware intervals, normalized to UTC (including DST folds), max one day
  per window and 1,000 state plus 1,000 usage intervals. Exactly one verified
  device/session context; mixed identity input is rejected.
- `account_intervals`: half-open clipped interval union. Duplicates count once;
  conflicting states and missing coverage become UNKNOWN. ACTIVE and IDLE are
  observed time; OFFLINE and UNKNOWN are separate. Application duration counts
  only the intersection with unambiguous ACTIVE coverage. Concurrent conflicting
  application identities remain unattributed. Application and domain aggregates
  must be calculated separately, never added together as elapsed employee time.
- Uptime, session duration, attendance and productivity score are returned null
  because this observation stream cannot establish them. Existing operator-import
  usage responses still describe observed durations, not verified productive
  time; future collector integration must explicitly adopt the new accounting.
- `CapturePolicy` and `CaptureContext`: default collection and screenshots off;
  configurable 60–3,600 second idle threshold (default 300), 1–120 second
  observation freshness (default 30). Eligibility requires current policy,
  unexpired consent, verified assignment, unlocked session, fresh observations,
  ACTIVE state and input age below threshold. Stale/future/inconsistent input
  fails closed. Resuming activity re-evaluates every gate.
  `capture_implemented:false` remains in every decision. No images are captured.
- `UsageClassification`: Allowed, Restricted, Unwanted are administrative labels,
  independent of existing productive/neutral/unproductive configuration and
  employee scoring. `enforcement_status` can only be `not_implemented`.
- `UninstallAuthorizationIntent`: device UUID, administrator UUID, reason,
  authorization UUID, issue/expiry/consumed instants; max 15-minute lifetime.
  The advisory eligibility function rejects wrong devices, expired/future and
  consumed intents. It is **not a signed token, an API, persistent consumption,
  a command executor or tamper protection**.

These foundations require an authorized adapter before any real data use. API
contracts already deployed under Phase 4B are unchanged by this module. No new
employee API, collector endpoint or uninstall authorization route is invented.

## Future protocol and safety requirements

1. Validate a device credential and server-issued policy before accepting agent
   data. Include event UUID, device/session/boot identifiers, UTC event and receipt
   times, source clock offset/quality and immutable assignment reference. Resolve
   employee/department server-side at event time; quarantine unassigned or
   ambiguous multi-user events. Retry by idempotency key, not new records.
2. Separate machine uptime, interactive-session duration, verified ACTIVE/IDLE,
   explicit OFFLINE, UNKNOWN gaps and attendance. Windows startup establishes
   none of the other quantities. Sleep, lock, logoff, fast user switching and
   missing collectors require explicit states. No keystroke content collection.
3. Screenshot scheduling consumes an authenticated, expiry-bound policy and
   explicit endpoint consent; never accept viewer approval as employee consent.
   Pause on idle/lock/stale identity and recheck on resume. Retain current private
   storage encryption, object-level scope, audited access, deletion and TTLs.
4. Minimize apps to approved executable/product identity; domains only after
   normalization. No URLs, query strings, page titles, content or unrestricted
   browsing history. Idle intervals cannot accrue active application usage.
   Classification conflicts need versioned scope/precedence, not inferred scores.
5. Uninstall grant issuance must require appropriate device-management permission,
   current MFA, explicit reason and audit. Bind a signed nonce to device + action
   + administrator + expiry. Store a hash and atomically consume once under lock;
   retries return prior outcome rather than a second authorization. Device checks
   signature, target, trusted time and current state. Retain a documented local
   administrator/offline recovery removal path. Never make the service unremovable.
6. Offline events require bounded encrypted per-device queues protected by DPAPI
   and ACLs, maximum bytes/count/age, backpressure and explicit drop metrics.
   Persist acknowledgments transactionally and replay original UUIDs with event
   time. Do not store screenshots offline without separately approved retention.
7. Updates require signed manifests/packages, pinned publisher validation, hash,
   platform/version checks, anti-rollback policy and operator-authorized rollback
   to a known-good signed version. Stage atomically, stop visibly, install, health
   check, revert safely. No arbitrary remote execution/update URL.

## Implementation and activation gates (not completed by documentation)

- [x] Inspect/reuse existing lifecycle, credential and assignment architecture.
- [x] Implement bounded, tested interval accounting and eligibility schemas.
- [x] Keep attendance independent and all collectors disabled.
- [ ] Approve designation/customer/manager domain model and isolated migration.
- [ ] Implement signed policy delivery and trusted endpoint/session binding.
- [ ] Implement collector, consent UI, minimization and monotonic timing; test
      lock/sleep/reboot/clock skew/multi-user/DST and all privacy exclusions.
- [ ] Integrate active-only usage accounting with explicit API version/coverage.
- [ ] Implement transactional uninstall grant lifecycle; verify legitimate local
      administrator removal and offline recovery in a disposable Windows VM.
- [ ] Implement encrypted bounded spool and signed update/rollback lifecycle.
- [ ] Sign EXE/MSI and test install/start/stop/restart/repair/upgrade/uninstall as
      LocalService in a clean Windows 11 VM, including DPAPI and ACL compatibility.
- [ ] Review privacy notice/authorization/retention; approve a limited lab pilot.
- [ ] Separately approve any live migration, monitoring activation or deployment.

No runtime/installer/collector changes were made to `apps/agent/**`. The existing
agent milestone remains a foundation awaiting these tests and approvals, not a
production-ready or deployed monitoring product.
