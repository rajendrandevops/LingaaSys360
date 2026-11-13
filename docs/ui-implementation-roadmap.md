# LingaaSys360 V2 UI implementation roadmap

Updated October 16, 2026. Phase 0 and approved Phase 1 organization
administration/device integration are implemented and verified. See
[Phase 1 results](organization-phase1-results.md) and
[the updated checklist](ui-completion-checklist.md). Approved Phase 2 Dashboard/Devices/Users/Agent Management UI is now verified;
see [Phase 2 evidence](ui-phase2-results.md). Approved Phase 3 governance workflows
are now implemented and verified; see [Phase 3 evidence](ui-phase3-results.md). Further modules and Windows Agent
development/deployment require separate approval.

## Objective and limits

Complete existing website modules and their real backend contracts incrementally
before Windows Agent V1 deployment. Preserve the premium design, navigation,
existing working modules, uncommitted work, original identities/relationships and
mandatory MFA/session protection. No application rewrite, live seeding, account or
credential changes, destructive cleanup, deployment, commit or push is authorized.

Two different acceptance gates are needed:

1. **Before deployment:** administration workflows, backend read/write contracts,
   model integration, authorization, honest capability/empty states, responsive UI
   and isolated fixture-based tests. No monitoring status is falsely called live.
2. **Operational monitoring:** approved collectors/streams, visible authorization,
   ingestion and storage, real end-to-end and Windows VM evidence. This cannot be
   certified before those agent capabilities exist. Separate approval remains
   necessary for installing/deploying the agent or changing security policies.

“Blocked by Agent” does not postpone all UI/API work. Conversely, completing
fixture-based views does not make real monitoring operational. Administrative
reports and server-side device-status alerts can use existing data without new
agent deployment; attendance can use another explicitly approved source.

## Historical Phase 2 status

The user-approved Phase 2 slice spans Dashboard, Devices, Users and supported
Agent Management UI from sections 2-4 below. It is complete and verified: 428
backend, 96 frontend and 40 PostgreSQL checks, Chrome fixture workflows and
read-only live restart/heartbeat checks. No live fixture records, credentials,
MFA policy, migrations, role grants, deployment, commit or push were introduced.

Delivered: shared heartbeat/count semantics; current scoped organization totals;
UTC record-date filters; bounded Device/User directories; refresh and off-page
Device Details; safe user mutation/cache behavior and role policy metadata;
non-mutating role reads; reported agent inventory and confirmed existing credential
revocation/replacement contracts. Read [the report](ui-phase2-results.md) for limits.

Role editing/creation UI, lock/unlock workflows, other modules, absolute session
policy and agent binaries/service/release work are not implied by this approval.
Phase 2 stopped at its approved boundary. Phase 3 subsequently approved the governance slice below. The sections remain the broader roadmap; future
items are not automatically approved implementation tasks.

## Recommended order

### 1. Departments and Employees

Status: **Completed for the approved administration contract**. Single-PATCH
edits, optional-field semantics, category/status validation, cache revalidation,
protected dependency handling, main directory server paging/search/filtering,
PostgreSQL TEMP-table persistence and Chrome cross-module workflows all pass.
Employee lifecycle uses supported active/inactive status; assigned devices must
be unassigned before deactivation or department transfer. Hard deletion was not
introduced. Employee monitoring remains Blocked by Agent. Legacy array selectors
and department-local client paging remain compatible scaling follow-ups.

The approved implementation addressed:

- Reproduce F01/F02 with isolated HTTP/browser fixtures. Remove the duplicate
  legacy employee PATCH; update cached state from its single successful response.
- Correct omitted-versus-cleared optional display name handling without clearing
  EC numbers or changing IDs. Validate configured categories and allowed status
  values consistently on create/update.
- Revalidate Employee 360 edits in Department/Employee lists (F04), including
  department transfers blocked by active assignments. Do not invent automatic
  reassignment or migrate history to a new department.
- Reproduce policy/productivity/historical references on department deletion
  (F06); return useful conflicts and preserve all dependent records.

Bounded main list/search/stable-sort/page contracts are implemented, retaining
department-local employee controls and current styling. Deactivation is the
supported lifecycle; any future hard-delete/archive semantics require separate
approval. There is no employee delete endpoint.

Files: `apps/web/src/components/Departments.tsx`, `Employees.tsx`,
`EmployeeDetail.tsx`, `department-employee-directory.ts`,
`apps/web/src/data/operational.ts`, `apps/web/src/lib/api/client.ts`,
`apps/api/app/domains/departments/{router,repository,schemas}.py`,
`apps/api/app/domains/devices/{router,repository,schemas}.py`.

Acceptance: one request and audit event per edit; clearing/omission round-trips;
invalid category/status rejected; stable IDs/EC/history preserved; source and
destination scope denial tested; referenced deletion returns a conflict with no
record loss; list totals/page boundaries/search/empty/no-match/error states agree.
Use disposable/connection-private PostgreSQL fixtures and independent ORM reloads;
do not create real organization records as tests.

### 2. Users, Roles & Permissions

Phase 3: supported role create/edit/unused deletion, permission descriptions,
existing Users assignment, built-in protection, escalation prevention, audited
persistence and affected-session revocation are verified. Global RBAC remains
distinct from workforce department scope. Lock/unlock is not implemented.

Phase 2 status: supported Users workflows and non-mutating role reads are verified.
Role editing/creation UI and lock/unlock workflows remain outside the approved slice.

- Address F05 before exposing role editing. Define protected built-in roles and
  explicit initialization; role/permission GET must not rewrite grants or seed
  live records. Any initialization/migration requires a separate reviewed plan.
- Add role creation UI using the existing API, then guarded role edit/delete
  contracts and a permission editor in the existing design. Protect root account
  semantics, prevent unintended escalation, block deletion of roles in use or use
  an explicitly reviewed reassignment workflow.
- Invalidate affected sessions/challenges and require stronger password change
  when an account's effective privilege/policy increases, including changes to a
  role's permissions. Preserve current MFA requirements and fresh-MFA gates.
- Finish user action feedback and server-side search/paging. Decide whether a
  lock/unlock workflow is required; do not reset locks as part of audit/testing.
- Document global user/role administrative authority separately from explicit
  departmental access. Keep Super Admin outside ordinary managed-user CRUD.

Files: `apps/web/src/components/AdministrationPage.tsx`,
`apps/web/src/lib/api/client.ts`, `apps/api/app/domains/admin/{router,schemas}.py`,
`apps/api/app/core/security.py`, `apps/api/app/domains/auth/{state,freshness,service}.py`;
role/permission association models only if an approved contract requires it.

Acceptance: no GET configuration mutations; role changes durable and audited;
unauthorized/escalation/last-root/in-use cases denied; security generations,
password tiers and MFA unchanged or strengthened as intended; action matrix tested
for root, security administrator, scoped manager, read-only and custom roles.
Never modify existing live account grants or credentials automatically.

### 3. Dashboard

Phase 2 status: count semantics, scoped current totals, UTC record-date filtering,
refresh and honest unsupported states are verified. Monitoring ingestion remains future work.

- Resolve Offline count/drill-down semantics (F03) with an explicit contract.
  Preserve the four-card Devices design; do not change meanings silently.
- Use consistent scoped totals and cache revalidation after organizational or
  assignment changes. Define refresh behavior that does not count background
  polling as user activity or extend authentication freshness.
- Keep recent monitoring visibly unavailable until implemented. Link supported
  administrative summaries to real views; avoid zero-valued invented telemetry.
- Verify global search permission boundary and authorized deep links.

Files: `apps/web/src/components/Dashboard.tsx`, `GlobalSearch.tsx`,
`apps/web/src/lib/device-dashboard.ts`, `apps/web/src/data/operational.ts`,
`apps/api/app/domains/monitoring/router.py`, `apps/api/app/domains/search/router.py`.

Acceptance: dashboard count equals destination rows for each defined filter;
online/stale/offline/never/unknown and future timestamps covered; empty/loading/
failure states remain truthful; summary scope matches lists; background refresh
cannot sustain an otherwise idle session.

### 4. Devices and Agent Management UI

Phase 2 status: inventory paging/filter/counts, independent device details, refresh,
assignment consistency and existing reported-status/credential APIs are verified.
Unsupported enrollment-list APIs, SCM controls and release/installation gates remain future work.

- Add bounded inventory paging/count contracts, safe refresh and conflict handling
  while retaining assignment confirmation and stable agent identity/credentials.
- Expose supported credential revocation/replacement operations through explicit
  authenticated/fresh-MFA browser confirmation, only after agreeing on recovery
  consequences. Add enrollment list/revoke APIs/UI if approved; they do not exist
  merely because the enrollment model stores lifecycle fields.
- Improve token expiry/copy/failure guidance and artifact type/version/hash status.
  Keep unsigned/unpublished build states honest. No install/start-service action
  should run from a decorative control.
- Specify device-scoped audit/history and maintenance/update contracts. Keep
  tamper, uninstall authorization and updates unavailable until enforced end to end.

Files: `apps/web/src/components/Devices.tsx`, `AdministrationPage.tsx`,
`apps/web/src/lib/api/client.ts`, `apps/api/app/domains/devices/{router,service,schemas}.py`,
`apps/api/app/domains/agent_artifacts/{router,service}.py`.

Acceptance: every assignment refreshes card/table/details consistently; role/scope,
expiry/replay and revoke/recovery failures tested with fixtures; regular assignment
never rotates agent credentials. No Windows Agent installation or deployment.

### 5. Administration and cross-module integration

Phase 3 completed supported role/audit/settings/policy/alert/report contracts.
Audit now has scoped server filters and explicit event-time metadata for new
organization events, with legacy/global events still root-only. Organization GET
is non-mutating; SMTP forms use supported encrypted-save/confirmed-test APIs.
Policies have server paging/conflict guards; alerts support real heartbeat checks
and durable lifecycle history; inventory/assignment/alert reports have scoped safe
CSV exports. Privacy/retention, endpoint enforcement, automated notifications and
monitoring analytics remain unavailable. The historical recommendations below
are superseded where covered by [Phase 3 results](ui-phase3-results.md).

1. **Audit Log:** align root-only availability (F08), server filters/cursors,
   useful target/event details and bounded export if approved. Scoped audit needs
   immutable event-time department data and an approved migration; retain root
   gate until that design exists.
2. **My Account:** one accessible error region, focus feedback and profile/factor
   state synchronization across Account/Settings (F10). Preserve current password,
   MFA, password-tier rules, fresh-auth checks and revocation semantics.
3. **Settings:** decide whether safe SMTP configuration/test forms belong in UI;
   backend already supports them. Email test sends require an explicitly chosen
   authorized recipient. Remove initialization from GET using an approved plan.
   Keep privacy/retention as configuration-only until enforcement is implemented.
4. **Policies/Productivity:** complete paging/conflicts, department hydration and
   inherited-rule editor tests. Keep configuration separate from endpoint
   enforcement. Category initialization must be explicit, not a read side effect.
5. **Reports/Alerts/Attendance:** agree on smallest usable contracts. Start with
   inventory/assignment reports, explicit alert lifecycle and an approved attendance
   source/correction policy. Add real APIs/UI instead of waiting indefinitely on
   monitoring data or displaying simulated success.

Files: existing `AdministrationPage.tsx`, `Settings.tsx`, `Policies.tsx`,
`Productivity.tsx`, `MonitoringPage.tsx`, API client and matching admin/settings/
notifications/policies/productivity/monitoring routers. New attendance/alerts/
reports components/routers are proposed only after their contracts are approved;
they are not existing implemented files.

Phase 3 approved implementation and isolated testing of an eight-hour ordinary /
four-hour privileged absolute session cap. It is implemented behind a Windows-local
opt-in, with live activation **not approved or performed**. Current configuration
determines the deadline from immutable login time; approved revocation/re-login is
required before activation or later policy changes. See the Phase 3 rollout limits.
Idle expiry, MFA, CSRF, revocation and production defaults are preserved.

### 6. Monitoring UI and API contracts before deployment

- Define event-time employee/device/department identity, timestamp semantics,
  retention/privacy authorization and bounds. Existing legacy monitoring tables
  are not automatically sufficient for immutable historical scope.
- Implement actual paginated Activity/Apps & URLs/USB read DTOs and integrate
  views; fix the empty usage contract (F07). Retain missing/unknown distinctions.
- Define screenshot storage/access auditing and authorized upload/gallery paths;
  design Live View authorization, visible notification, audit and termination
  before transport/agent collection. Do not enable unsupported controls.
- Link operational Alerts/Reports/Productivity only to real stored data; validate
  joins against event-time scope after employee/device reassignment.
- Use isolated synthetic observations for API/UI tests, visibly separate from
  live mode. Never seed live monitoring data to make screenshots or dashboards look
  complete. Keep opt-in sample preview clearly labeled and out of metrics.

Files: `apps/api/app/domains/monitoring/{router,schemas}.py`,
`apps/api/app/models/entities.py` and any explicitly approved migrations;
`apps/web/src/components/MonitoringPage.tsx`, `EmployeeActivityTimeline.tsx`,
`EmployeeDetail.tsx`, `apps/web/src/lib/activity-timeline.ts`, API client. Dedicated
new feature modules are preferable to expanding a single generic placeholder
into an unreviewable component; preserve working shared modules.

Acceptance: actual scoped read APIs, paging/filters, authorization and privacy
tests pass with fixtures; no sample-to-live leakage or cross-department history
disclosure. Operational status remains Blocked by Agent until real collection or
streaming exists. No claim of full monitoring completion from fixture rendering.

## Common acceptance gate for every implementation slice

- Small reviewable changes, exact changed-file list, preserved unrelated work.
- Backend workflow/authorization/department-scope tests and real PostgreSQL
  commit/reload tests in isolated fixtures where writes are involved.
- Frontend form/filter/route/error tests and real browser integration against
  private fixtures; assert request counts, persisted values and audit outcomes.
- Verify 360/390, 768, 1024 and 1366+ widths, dark mode, 200% zoom, long IDs/names,
  keyboard focus and single error announcements with empty and large datasets.
- Verify backend-denied actions even when requests bypass frontend visibility.
- Keep API error handling truthful; prevent repeated submits and partial success.
- No secrets in browser storage/logs/reports; no live accounts/data as test fixtures.
- Run type/lint/build checks appropriate to changed files. Historical passing
  counts are not substitutes for fresh evidence after each slice.

## Deferred Windows Agent release gate

After UI/API milestones and separate approval, follow
`docs/windows-local-e2e-and-agent-production-gaps.md`: signed package, clean Windows
11 VM install/start/stop/restart/uninstall/upgrade/rollback, service-account ACL and
DPAPI compatibility, boot/network outage recovery, identity retention, diagnostics
and resource soak. Foreground heartbeat and mocked SCM tests are not installation
certification. Do not install/deploy the agent or publish artifacts now.

Next approval target: a separately selected remaining module or operational
contract. Phases 0?3 supported UI/administration work is verified. Remaining work
includes attendance source/workflows, persisted monitoring read APIs, productivity
editor completion, automated alert dispatch/evaluation, analytics/report scheduling
and agent delivery/installation certification. Do not begin these automatically.
Live absolute-session rollout also requires separate approval. Stop after Phase 3.

## Phase 4B backend foundation delivered

The approved backend-only scope is implemented and verified; see
[results](ui-phase4b-results.md) and the [canonical KiloCode handoff](contracts/phase4/README.md).
Attendance manual workflows, validated event-time observations, normalized usage,
read-only productivity aggregates, root-only USB, private media and Live View
control contracts now exist behind inactive flags and an additive migration.
No endpoint collector, capture/stream, live migration or frontend implementation
is implied. Catalog GET initialization is resolved. Remaining monitoring UI/API
recommendations above are superseded where covered by this backend contract.

Next gates: review/accept the handoff; separately approve KiloCode frontend work
and a safe live migration/activation procedure. Agent deployment remains a distinct
future approval. Codex must not edit apps/web/**; KiloCode must not edit backend,
migrations, security or canonical contracts. Stop after Phase 4B.

## Phase 4D verified ? next work remains approval-gated

Phase 4C frontend integration and Phase 4D real Chrome/FastAPI/disposable-PostgreSQL
verification are complete. [Results](ui-phase4d-results.md) and the
[KiloCode handoff](phase4d-kilocode-handoff.md) supersede the earlier frontend-pending
notes. No monitoring collector, consent transport or stream is operational.

Recommended next order, without starting implementation:

1. KiloCode fixes terminal Live View request-id reuse and unsupported Activity/USB
   text search, and clarifies ordinary fresh-auth wording; rerun isolated regression.
2. Codex prepares a supported Windows backup/key-recovery/restore workflow, with
   reviewed schema allowlists and PostgreSQL 18 CHECK parser compatibility. Native
   fixture dump/restore passed; the legacy Linux operator helper is not Windows-certified.
3. Propose a separately approved live backup, migration and feature-activation plan.
   Keep existing identities, data, credentials and absolute-session configuration.
4. Only after separate approval address agent collection/visible consent/capture/
   streaming and Windows Service/installer/VM release gates.

This is a plan, not activation approval. No frontend changes in Phase 4D, no live
migration or flags, no agent operation, commit or push. Stop after Phase 4D; do not
start Phase 4E or Phase 5 automatically.
