# Employee activity contract (pre-agent)

The employee profile is keyed by the immutable employee UUID. Existing `GET
/api/v1/employees/id/{employee_id}` and `/devices` routes return the saved
identity, department, status, and active device assignments. The new `GET
/api/v1/monitoring/employees/{employee_id}/activity?date=YYYY-MM-DD` route requires
both `employees:view` and `activity:view`, checks that the employee exists, and
currently returns `collection_status: "not_implemented"` and `intervals: []`.
There is **no activity ingestion or stored timeline** in this sprint. The UI's
opt-in **Sample data** preview is deterministic browser memory only.

## Read response

`data` contains `employee_id` (UUID), `date` (UTC calendar day), `time_zone`
(`UTC`), `collection_status`, nullable `system_boot_at`, `session_login_at`,
`first_activity_at`, `last_activity_at`, and `intervals`. An interval has a
stable `id`, `started_at`, `ended_at`, `state`, and optional non-sensitive
`detail`. States are `ACTIVE`, `IDLE`, `BREAK`, `OFFLINE`, and `UNKNOWN`.
Timestamps must be timezone-aware ISO 8601 instants. The UI clips intervals
to the selected UTC day, deduplicates identical coverage, marks conflicting
overlaps as `UNKNOWN`, and marks uncovered gaps as `UNKNOWN`. It counts
`ACTIVE + IDLE + BREAK` as observed duration. Boot time and uptime never count
as work; inactivity alone never becomes a break; missing data never becomes
idle. Offline and unknown intervals are excluded from observed duration.

## Future authenticated event envelope

No ingestion endpoint is exposed yet. Before implementing one, define an
authenticated, device-bound event with `event_id` (idempotency key), `device_id`,
`session_id` where applicable, `event_type`, `occurred_at` (UTC instant),
`observed_offset_minutes` (source offset for display/audit), and `received_at`
(server time). Supported event types should include:

| Event                    | Required context                          | Meaning                                               |
| ------------------------ | ----------------------------------------- | ----------------------------------------------------- |
| Device enrollment        | Device identity and authorized enrollment | A managed device is registered; no activity implied.  |
| Agent heartbeat          | Device identity                           | Agent connectivity only; no active-work claim.        |
| System boot              | Device identity and boot ID               | New system lifetime begins.                           |
| Session login/logout     | Device and OS session ID                  | User session boundary, separate from active work.     |
| Active/idle state change | Device and OS session ID                  | Explicit observed state transition.                   |
| Lock/unlock              | Device and OS session ID                  | Session state, not an inferred break.                 |
| Break start/end          | Device and OS session ID                  | Only an explicit approved break source may emit this. |
| Offline/reconnection     | Device identity                           | Observation gap boundary, not idle time.              |

Event ingestion must authenticate each device credential, reject or quarantine
unassigned and revoked devices, bind events to the assignment effective at the
event instant, and deduplicate `event_id`. Persist UTC instants and source offset;
handle late, reordered, and duplicated events without double counting. A
session must never be attributed to an employee merely because a device is
currently assigned to them. Define assignment-history and multiple-session
rules before enabling collection.

Collection requires an approved consent and notice policy, configurable
retention, and a supported deletion process. Every read and export must enforce
server-side role, department-assignment, and object-level authorization; never
rely on browser filters. Department Manager assignments and historical
department scope are not implemented yet, so the current endpoint must **not**
be enabled for real telemetry until those controls exist. Do not store page
content, secrets, or full browsing URLs in this activity feed. Audit access to
sensitive records and test retention and authorization in a disposable
database before agent rollout.
