# LingaaSys360 V2 UI and backend completion audit

Audit baseline: October 15, 2026, Windows local development. Approved Phases 0,
1, 2 and 3 implementation now supplement the original findings.
See [Phase 0 evidence](auth-ui-phase0-results.md),
[Phase 1 implementation and verification](organization-phase1-results.md), and
[Phase 2 results](ui-phase2-results.md), and
[Phase 3 results](ui-phase3-results.md).
These phases preserve live organization/account data and security;
no migration, agent installation, commit or push occurred. Further phases require approval.

## Evidence and classification

Reviewed the React route composition, API client, FastAPI routers, SQLAlchemy
models/repositories, authorization guards, stylesheets and existing tests after
reading the password-policy and Windows-local verification reports.

The original read-only audit ran only `apps/api/tests_windows_postgres/test_local_runtime.py`:
**39 passed** with PostgreSQL enforcing read-only transactions. It verifies the
local dedicated role/database identity, revision `9a4e2c7d1b60`, and queryable
migrated model tables. It does not prove complete module write workflows or UI
behavior. At that audit stage no write fixtures, browser authentication or live
credential/session operations were performed. The previous 472 backend/agent and
89 frontend passes are historical password-policy evidence. Approved Phase 1 now
adds fresh isolated write/browser evidence and a full backend/frontend rerun below.
Live authenticated browsing was avoided because some GET paths can initialize or
rewrite configuration, as described below; Chrome used the isolated fixture API.

- **Complete**: the whole current module contract is integrated and evidenced,
  without the material gaps below.
- **Partially Complete**: real functionality exists, with workflow, API,
  validation, consistency or pagination gaps.
- **Blocked by Agent**: a UI/contract foundation exists, but real operation needs
  unimplemented endpoint capabilities. Backend/UI work remains necessary too.
- **Not Implemented**: no usable module workflow/read API beyond a model,
  unavailable screen or route. Some also depend on future telemetry.

Current: **5 Complete, 10 Partially Complete, 5 Blocked by Agent, 0 Not Implemented**.
Phases 4B?4D provide verified backend/frontend foundations and real isolated
full-stack evidence. Collection and deployment remain unavailable; see
[Phase 4D results](ui-phase4d-results.md) and [KiloCode findings](phase4d-kilocode-handoff.md). See [Phase 4B results](ui-phase4b-results.md)
and [KiloCode API handoff](contracts/phase4/README.md).
Phase 3 completes supported role governance and audit-list contracts. Settings,
Policies, Alerts and Reports now have working supported workflows; their whole
modules remain partial because execution/monitoring/delivery capabilities are
explicitly unavailable. Absolute session caps are implemented and fixture-tested
but not activated in live configuration. See the Phase 3 report for fresh evidence.
Departments administration is complete for the approved contract. Employee
administration/device integration is verified; its whole module remains Partially
Complete because monitoring tabs depend on unimplemented agent capabilities.
Historical Phase 2 evidence: 428 backend, 96 frontend and 40 PostgreSQL checks passed,
plus Chrome fixture workflows, type/lint/format/build and read-only live restart
integrity/heartbeat checks. Devices inventory/assignment and ordinary Users
administration meet their supported contracts. Dashboard and Agent Management
retain explicit monitoring/service/release boundaries described in the Phase 2 report.

## Module-by-module findings

API paths are relative to `/api/v1`. Legacy persistent models are defined in
`apps/api/app/models/entities.py`; Phase 4 monitoring models are in
`apps/api/app/domains/monitoring/models.py`. Existing PostgreSQL tables were verified
read-only; model existence alone does not prove a working collection pipeline.

| Module              | Classification     | Implemented and integrated                                                                                                                                                                                                                                                                 | Missing or incomplete                                                                                                                                                                                                             |
| ------------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Dashboard           | Partially Complete | Shared scoped PostgreSQL inventory/organization counts; Offline/drill-down definitions match Devices; UTC event date filters, visible-page 30-second/manual refresh, loading/errors and honest unsupported metrics verified.                                                               | Supported summary UI complete. Real activity/idle feed and operational monitoring analytics remain unavailable pending approved ingestion/agent capabilities.                                                                     |
| Departments         | Complete           | Scoped audited CRUD and activation, trimmed validation and duplicates, server search/status/paging/counts, complete dependency preflight/delete guard and mutation protection. Department employee/device links revalidate on entry.                                                       | Legacy selector arrays and department-local employee client paging remain scaling follow-ups. No protected history is deleted.                                                                                                    |
| Employees           | Partially Complete | Administration and Devices integration verified: creation, one-PATCH edit, optional clearing, category/status validation, scoped server search/filter/paging/counts, cached identity refresh and guarded transfer/deactivation. PostgreSQL commit/reload and Chrome fixture coverage pass. | Monitoring tabs remain Blocked by Agent. Hard deletion intentionally unsupported to preserve history. Legacy selectors still use array APIs.                                                                                      |
| Devices             | Complete           | Current inventory/assignment contract verified: four cards, server search/filter/paging/counts, off-page details, fresh version/heartbeat diagnostics, scoped audited assignment lifecycle and identity retention.                                                                         | Monitoring/observed OS sessions remain unavailable; agent service/release certification is separate. Legacy selector array calls remain a scaling follow-up.                                                                      |
| Attendance          | Partially Complete | Manual directory/create/correction/history/CSV contracts and Phase 4C UI verified through real Chrome, FastAPI and isolated PostgreSQL; immutable provenance, one-PATCH correction, conflict handling and scoped filters persist.                                                          | Live migration/activation and supported Windows backup/key-recovery workflow pending. Manual source only; no automatic attendance, split shifts or historical HR reconstruction.                                                  |
| Activity            | Blocked by Agent   | Event-time scoped observations and compatible Employee 360 timeline integrate with session-bound grants; real PostgreSQL pagination, state/date/scope filters and empty/error states verified.                                                                                             | No activity collector, boot/login source or complete observed-day coverage. K4D-02 text-search control needs frontend correction; live activation pending.                                                                        |
| Screenshots         | Blocked by Agent   | Private encrypted media gallery, object-bound viewing, real 503 handling, deletion/tombstone, expiry denial and audited bounded purge verified with synthetic geometric fixtures.                                                                                                          | No capture, public image URLs, real-user images or purge scheduler. Live migration/activation and protected recovery tooling pending.                                                                                             |
| Live View           | Blocked by Agent   | Real request/approval/withdrawal/expiry/termination and session invalidation verified in Chrome/PostgreSQL; operator approval never supplies endpoint consent.                                                                                                                             | No positive endpoint consent transport, stream, control or capture. K4D-01 new-request idempotency UI defect remains; live activation pending.                                                                                    |
| Apps & URLs         | Blocked by Agent   | Normalized application/domain directory and aggregate UI verified against real records, employee/department scope, overlap union, date/type/search paging, and audited CSV.                                                                                                                | No collectors, unrestricted URL history or page content. Aggregate sorting is current-page only; analytics has no device filter. Live migration/activation pending.                                                               |
| USB Events          | Blocked by Agent   | Root-only masked event directory, filters/paging, grants/exports and ordinary-user denial verified; event-time scope and manual retention foundation tested.                                                                                                                               | No collector or blocking. K4D-02 offers text search without searchable event identity. Live migration/activation pending.                                                                                                         |
| Productivity        | Partially Complete | Existing classification editor preserved; non-mutating GETs and real scoped operator-observation aggregates, overlap handling, meters and null coverage/scores verified.                                                                                                                   | No agent collection or verified work denominator; no employee performance score. Live migration/activation and Windows recovery tooling pending.                                                                                  |
| Alerts              | Partially Complete | Scoped persisted alert list with server search/status/severity/UTC dates/paging, acknowledgment/resolution/history, audited transitions and explicit deduplicated real server-heartbeat policy evaluation.                                                                                 | No automatic scheduler, other monitoring evaluators, collection or notification dispatch. Resolved history is preserved; no fabricated events/counts.                                                                             |
| Policies            | Partially Complete | Scoped CRUD/activation with server search/status/scope/paging, refreshed department choices, validation/conflict/pending feedback and referenced-history deletion protection. Configuration-only guidance retained.                                                                        | No agent enforcement, delivery/acknowledgment or notification dispatch. Device-status alert evaluation requires an explicit Alerts action. Future overlapping-scope enforcement precedence is not specified.                      |
| Reports             | Partially Complete | Scoped persisted inventory/assignment-history/alert reports, UTC date/search/paging, permission-checked bounded CSV exports, spreadsheet-formula protection and truthful empty states.                                                                                                     | No monitoring analytics, report jobs/scheduling or attendance source. Inventory is a current snapshot filtered by enrollment date. Export is capped at 10,000 rows with an explicit error.                                        |
| Users               | Complete           | Supported ordinary-user create/edit/enable/disable, server search/status/role/paging, role password metadata, protected Super Admin boundaries, audit and session revocation verified. Role reads no longer mutate grants; unchanged multi-role edits preserve roles.                      | Governance remains global RBAC rather than workforce department scoping. Role editing is verified in Phase 3; lock/unlock remains future work; Super Admin changes stay in protected My Account flows.                            |
| Roles & Permissions | Complete           | Paginated/searchable custom-role creation/editing, permission descriptions, unused deletion and existing Users assignment; protected built-ins/root, grant escalation prevention, audited persistence and affected-session revocation.                                                     | Global RBAC catalog; reassign associated accounts before deletion. No live role/account changes were performed. Future department-owned role catalogs are outside this contract.                                                  |
| Audit Log           | Complete           | Immutable server-paged/searchable audit events, actor/action/UTC date filters, read-time/write-time metadata redaction and explicit event-time department scope for new organization events.                                                                                               | Legacy/global/cross-department security events remain root-only. No historical backfill, export, correlation tracing or audit mutation UI was introduced.                                                                         |
| Agent Management    | Partially Complete | Published artifact metadata/download and safe empty state; scoped paged inventory with reported version/heartbeat/health/service; confirmed fresh-MFA credential revoke/replacement enrollment, private one-time token expiry/dismissal and readiness disclosures.                         | Enrollment list/revoke APIs, remote SCM/update/uninstall/policy delivery and collectors unavailable. Signing, clean VM service installation and deployment certification remain outside Phase 2.                                  |
| Settings            | Partially Complete | Persisted supported organization/branding/privacy/idle controls; non-mutating organization reads; validated IANA timezone choices; explicit fresh-MFA SMTP save/confirmed test forms using existing encrypted storage. Absolute cap implementation is opt-in and live-disabled.            | Privacy/retention/agent flags do not execute collectors/deletion. No real SMTP delivery verified. Live absolute-cap rollout requires separate approval and supported revocation/re-login.                                         |
| My Account          | Partially Complete | Self-service username/display update, password plus recent MFA for root rename, atomic audit/session revocation, role-aware password persistence/revocation, Security / 2FA link.                                                                                                          | Errors displayed globally and inline (F10). Factor management lives on Settings; finish consistent single-error/focus feedback and verify cross-page profile/factor state refresh. Core account flows are implemented and tested. |

## Concrete integration findings

These are source-confirmed paths, not newly reproduced live mutations. Reproduce
concurrency and database-error outcomes with isolated fixtures before accepting fixes.

| ID  | Evidence and implication                                                                                                                                                                                  | Exact files / functions                                                                                                                                                       | Recommended action                                                                                                                                                                                                                               |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| F01 | Legacy Employees edit directly PATCHes, then invokes an async helper that PATCHes again without awaiting. Duplicate writes/audits or uncaught second failure are possible.                                | `apps/web/src/components/Employees.tsx:310`; `apps/web/src/data/operational.ts:156` (`updateOperationalEmployee`)                                                             | Resolved in approved Phase 1; see organization-phase1-results.md for implementation and regression evidence.                                                                                                                                     |
| F02 | Optional name normalizes to null but repository only applies non-null changes. Update category/status accept arbitrary text; creation checks configured category membership.                              | `apps/api/app/domains/devices/schemas.py` (`EmployeeUpdate`), `router.py` (`create_employee`, `update_employee`), `repository.py:185`                                         | Resolved in approved Phase 1; see organization-phase1-results.md for implementation and regression evidence.                                                                                                                                     |
| F03 | Dashboard offline count uses heartbeat older than twice threshold; Devices Offline includes all non-online states. Card and linked rows can disagree.                                                     | `apps/api/app/domains/monitoring/router.py:73`; `apps/web/src/components/Dashboard.tsx`; `apps/web/src/lib/device-dashboard.ts`                                               | Resolved in Phase 2 with shared scoped heartbeat predicates, explicit overlapping Offline semantics, server totals and Chrome/API count tests.                                                                                                   |
| F04 | Initial shared Promise.all hydration is all-or-nothing. Employee 360 refetch updates its own state; Devices query refresh is local. No common invalidation/freshness contract.                            | `apps/web/src/App.tsx:212`; `data/operational.ts`; `components/EmployeeDetail.tsx` (`saveEmployee`); `components/Devices.tsx` query effect                                    | Phase 1 organization cache fixes plus Phase 2 current Dashboard/department counts, Device revalidation and page-preserving mutation cache updates implemented. Legacy global compatibility hydration remains a scaling follow-up.                |
| F05 | Role/permission GET rewrites built-in grants and commits; productivity reads attempt inserts/commit; organization reads create missing default row.                                                       | `apps/api/app/domains/admin/router.py:104`; `domains/productivity/service.py:64`; `domains/settings/router.py` (`organization`)                                               | Role/permission GET mutation resolved in Phase 2; no live initialization/grant changes. Settings organization GET initialization resolved in Phase 3; Productivity GET initialization resolved in Phase 4B with explicit fixture/operator setup. |
| F06 | Department delete checks employees/assignment history/user access, but not policy scopes/productivity rules or other historical references. Foreign keys can reject without friendly dependency feedback. | `apps/api/app/domains/departments/router.py:134`; `models/entities.py` (`PolicyScope`, `ProductivityRule`, `UsageObservation`, `Alert`)                                       | Resolved in approved Phase 1; see organization-phase1-results.md for implementation and regression evidence.                                                                                                                                     |
| F07 | Usage endpoint fetches at most 100 observations but returns records:[] and total=len(fetched). Page has no real usage listing integration.                                                                | `apps/api/app/domains/monitoring/router.py:97`; `apps/web/src/lib/api/client.ts`; `components/MonitoringPage.tsx`                                                             | Scoped paginated read DTO/list UI with real totals before collection delivery.                                                                                                                                                                   |
| F08 | Raw audit correctly fails closed for non-root due to absent immutable event-time scope. Navigation uses permission catalog, so can disagree. Global user governance is distinct from workforce scope.     | `apps/api/app/domains/admin/router.py:138`; `apps/web/src/App.tsx` (`pagePermissions`); `apps/api/tests/test_department_scope.py`                                             | Resolved for the supported Phase 3 contract: new scoped audit reads require reserved event-time department metadata; legacy/global events retain the root boundary. No history is rewritten.                                                     |
| F09 | Most list APIs return full arrays; audit returns a truncated window. Browser filtering/paging cannot bound DB work or find unfetched rows.                                                                | Department/device/admin/policy routers; `apps/web/src/components/AdministrationPage.tsx`, `department-employee-directory.ts`                                                  | Main Department/Employee/Device/User directories now have scoped server paging/search/totals. Phase 3 adds bounded Role/Audit/Policy/Alert/Report directories; legacy array selectors remain scaling follow-ups.                                 |
| F10 | Account errors appear in global and active Profile/Password regions.                                                                                                                                      | `apps/web/src/components/AdministrationPage.tsx:626` and account forms                                                                                                        | One appropriate accessible error region, focus recovery, no redesign.                                                                                                                                                                            |
| F11 | Legacy Employees preview contains fixed Screenshots Today=0; device mapping always sets observedSessions empty. Old local policy helpers have no active consumers.                                        | `apps/web/src/components/Employees.tsx` legacy selected preview; `data/operational.ts:242` and `getPolicies`/`setPolicies`/`createPolicyId`; active `components/Policies.tsx` | Check legacy route reachability before cleanup. Show unknown/unavailable instead of collected-zero. Do not mistake unused helpers for active persistence.                                                                                        |

## Forms, filters, search and paging

- Departments: server directory search/status/paging with scoped totals, complete
  dependency guards and submission protection verified. Department-local employee
  search/category/device paging remains client-side for compatibility.
- Employees: server ID/name/device/department/status/category filtering and paging,
  one-request edits, optional clearing and guarded status/transfer workflows verified.
  Hard deletion is intentionally unsupported; history remains intact.
- Devices: server department/employee/search/category filters and bounded paging,
  documented scoped counts, refresh, confirmation and assignment guards verified.
- Users: server search/status/role filtering and paging, current metadata and safe
  mutations verified. Root remains excluded. Roles catalog reads are non-mutating;
  Phase 3 role-management forms are verified; lock/unlock workflows remain separate work.
- Policies: scoped server paging/search/filtering, fresh departments and conflict/pending feedback verified in Phase 3; endpoint enforcement remains unavailable.
- Productivity: client filters/rule editor remain partial; Phase 4B removes GET initialization and adds paged backend analytics. Frontend integration remains pending.
- Audit: server paging/search/actor/action/UTC date filters verified; new event-time scoped subset is available while legacy/global events remain root-only.
- Agent/Settings/Account: real supported forms and status-only capability panels;
  need token-expiry/error guidance and state synchronization. Do not add fake actions.
- Monitoring: generally unavailable/context screens; Activity sample/date controls
  are clearly illustrative. Add forms/filters only after backend contracts exist.

Global search (`GET /search`) is real and scoped: maximum eight employees plus
eight devices. It requires devices:view; employee results additionally require
employees:view. Employee-only roles cannot use it. Review this boundary explicitly
instead of silently broadening access to make search available.

## Authorization and PostgreSQL persistence

Departments/employees/devices use explicit database department assignments; root
is the account flag, not the role name. Empty non-root scope denies departmental
data. Unassigned devices are root-only. Transfers check source/destination and
block active device assignments. Historical data must retain event-time scope.

Employee detail/device-subresource endpoints require employees:view; direct
Devices requires devices:view. Review intended field disclosure and test
employee-only roles: hiding a tab is not backend field authorization.
Organization policies/productivity writes are root-only; scoped writes need
explicit department grants. Admin/policy/settings writes retain fresh MFA gates.
User/role governance is global under administrative RBAC. USB future APIs must
use the root guard; raw audit intentionally remains root-only.

Organizational/account/configuration/device workflows have real database writes;
telemetry models largely have no application writer. Tables include Attendance,
Activity, Application/DomainUsage, USB, ScreenshotMetadata and Alert/Event, but
there is no operational pipeline merely because those tables exist. Agent release
manifests/binaries are filesystem artifacts, not PostgreSQL release records.
Screenshot object storage, streaming session and report-job persistence are absent.
No public/live write persistence was rehearsed. Phase 3 temporary-table commits
and independent reloads verify supported persistence without changing live records.

## Exact source and test ownership

Frontend components below are in `apps/web/src/components/`; APIs are in
`apps/api/app/domains/`; models share `apps/api/app/models/entities.py`.
API tests are under `apps/api/tests/`, browser-unit files under `apps/web/tests/`.

| Module              | Frontend files                                                                  | Backend files / models                                                                                                                                                                                                                                                                     | Existing evidence inspected                                                                                                                                                                            |
| ------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Dashboard           | Partially Complete                                                              | Shared scoped PostgreSQL inventory/organization counts; Offline/drill-down definitions match Devices; UTC event date filters, visible-page 30-second/manual refresh, loading/errors and honest unsupported metrics verified.                                                               | Supported summary UI complete. Real activity/idle feed and operational monitoring analytics remain unavailable pending approved ingestion/agent capabilities.                                          |
| Departments         | Complete                                                                        | Scoped audited CRUD and activation, trimmed validation and duplicates, server search/status/paging/counts, complete dependency preflight/delete guard and mutation protection. Department employee/device links revalidate on entry.                                                       | Legacy selector arrays and department-local employee client paging remain scaling follow-ups. No protected history is deleted.                                                                         |
| Employees           | Partially Complete                                                              | Administration and Devices integration verified: creation, one-PATCH edit, optional clearing, category/status validation, scoped server search/filter/paging/counts, cached identity refresh and guarded transfer/deactivation. PostgreSQL commit/reload and Chrome fixture coverage pass. | Monitoring tabs remain Blocked by Agent. Hard deletion intentionally unsupported to preserve history. Legacy selectors still use array APIs.                                                           |
| Devices             | Complete                                                                        | Current inventory/assignment contract verified: four cards, server search/filter/paging/counts, off-page details, fresh version/heartbeat diagnostics, scoped audited assignment lifecycle and identity retention.                                                                         | Monitoring/observed OS sessions remain unavailable; agent service/release certification is separate. Legacy selector array calls remain a scaling follow-up.                                           |
| Attendance          | monitoring/MonitoringDirectory.tsx, AttendanceEditor.tsx, AttendanceHistory.tsx | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| Activity            | monitoring/MonitoringDirectory.tsx, EmployeeActivityTimeline.tsx                | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| Screenshots         | monitoring/MonitoringDirectory.tsx, MediaViewer.tsx                             | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| Live View           | monitoring/LiveView.tsx                                                         | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| Apps & URLs         | monitoring/MonitoringDirectory.tsx; lib/api/monitoring.ts                       | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| USB Events          | monitoring/MonitoringDirectory.tsx; lib/api/monitoring.ts                       | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| Productivity        | Productivity.tsx, monitoring/MonitoringDirectory.tsx                            | monitoring/foundation_router.py, foundation.py, foundation_schemas.py, models.py; migration 4b7e91a0c2d3                                                                                                                                                                                   | test_phase4b_monitoring.py; test_phase4b_isolated.py and phase4d_integration/browser.py; frontend monitoring.test.mjs                                                                                  |
| Alerts              | GovernancePage.tsx; Dashboard.tsx counter                                       | governance/router.py; monitoring/router.py; Alert/AlertEvent/Policy/Device heartbeat records                                                                                                                                                                                               | test_phase3_governance.py; PostgreSQL TEMP history persistence; isolated Chrome lifecycle                                                                                                              |
| Policies            | Policies.tsx                                                                    | policies/router.py, schemas.py; Policy/PolicyScope; protected Alert references                                                                                                                                                                                                             | test_phase3_governance.py; department scope suite; isolated Chrome create/evaluation integration                                                                                                       |
| Reports             | GovernancePage.tsx                                                              | governance/router.py; scoped Device/DeviceAssignment/Alert queries                                                                                                                                                                                                                         | test_phase3_governance.py; PostgreSQL TEMP CSV; isolated Chrome pagination/download                                                                                                                    |
| Users               | Complete                                                                        | Supported ordinary-user create/edit/enable/disable, server search/status/role/paging, role password metadata, protected Super Admin boundaries, audit and session revocation verified. Role reads no longer mutate grants; unchanged multi-role edits preserve roles.                      | Governance remains global RBAC rather than workforce department scoping. Role editing is verified in Phase 3; lock/unlock remains future work; Super Admin changes stay in protected My Account flows. |
| Roles & Permissions | GovernancePage.tsx; AdministrationPage.tsx Users editor                         | governance/router.py; admin/router.py, schemas.py; Role/Permission/User associations                                                                                                                                                                                                       | test_phase3_governance.py; authentication/settings.test.mjs; isolated Chrome and PostgreSQL TEMP persistence                                                                                           |
| Audit Log           | GovernancePage.tsx                                                              | governance/router.py; core/audit.py; department/device/policy event writers; AuditLog                                                                                                                                                                                                      | test_phase3_governance.py; scoped JSON PostgreSQL TEMP persistence; isolated Chrome filters                                                                                                            |
| Agent Management    | Partially Complete                                                              | Published artifact metadata/download and safe empty state; scoped paged inventory with reported version/heartbeat/health/service; confirmed fresh-MFA credential revoke/replacement enrollment, private one-time token expiry/dismissal and readiness disclosures.                         | Enrollment list/revoke APIs, remote SCM/update/uninstall/policy delivery and collectors unavailable. Signing, clean VM service installation and deployment certification remain outside Phase 2.       |
| Settings            | Settings.tsx; EmailTransportForm.tsx; lib/settings.ts                           | settings/router.py, schemas.py; notifications/service.py; OrganizationProfile/SystemSetting/NotificationConfiguration                                                                                                                                                                      | test_hardening.py; test_browser_sessions.py; test_phase3_governance.py; settings.test.mjs; Chrome/PG fixtures                                                                                          |
| My Account          | AdministrationPage.tsx, Settings.tsx; ../lib/password-policy.ts                 | auth/router.py, profile.py, freshness.py, service.py; ../core/security.py; User/AuthSession/TotpEnrollment/RecoveryCode                                                                                                                                                                    | test_self_service_profile.py, test_password_policy.py, test_role_password_policy.py, test_mandatory_mfa.py, account-ux.test.mjs; scripts/verify_password_fixture_browser.py                            |

All modules use `apps/web/src/lib/api/client.ts` where APIs exist. Route composition
and permission visibility are in `apps/web/src/App.tsx` and `navigation.ts`.
Shared scope/security are `apps/api/app/domains/auth/department_scope.py`,
`dependencies.py`, `freshness.py` and `state.py`. This source map is ownership,
not a finding that every listed file needs an edit.

## Responsive layout and design review

Existing premium shell, light/dark tokens, panels, dialogs and table patterns are
present. `operations.css` has 900/700/480 px rules, overflow tables and bounded
modals; `departments.css` has 780/700/520 px rules and wrapping directory cards.
`employee-detail.css` supplies responsive navigation and focus styles. App.tsx
handles mobile navigation, account dismissal, route restoration and heading focus.

The original audit inspected CSS and responsive contract tests. Phase 1 adds
Chrome checks for organization lists at 1024/1366 px and Devices at 390/1024/1280 px;
see the Phase 1 report. No fresh human screen-reader session was performed. Do not certify every module from CSS alone. Acceptance
needs 360/390, 768, 1024 and 1366+ widths, 200% zoom, long IDs/names, dark mode,
keyboard dialog navigation, focus restoration, single error announcements, empty
and large datasets. Wide tables may scroll intentionally; clipped/unreachable
actions may not. Preserve existing branding/navigation/tokens rather than redesign.

## Agent boundary and next step

Operational completion of all monitoring features cannot precede capabilities
that supply their data. Before deployment, finish administration UI, scoped read
APIs, contracts and isolated fixture integration. Keep monitoring unavailable
until authorized collectors/streams exist and their real E2E path passes. Never
ship sample data as collection. See the [roadmap](ui-implementation-roadmap.md)
for implementation order and approval gates. Approved Phases 1?3 supported administration workflows are complete;
subsequent modules and Windows Agent development require new approval.

References: [password evidence](password-policy-refinement.md),
[Windows-local and agent gaps](windows-local-e2e-and-agent-production-gaps.md),
[agent management contract](windows-agent-management-ui-contract.md), and
[employee activity contract](employee-activity-contract.md).

## Phase 3 evidence and stop boundary

See [ui-phase3-results.md](ui-phase3-results.md) for exact files, tests, browser
steps and deployment limits. The supported governance workflows are implemented;
no monitoring collector, agent installer/service, live account/credential/security
setting change, migration, commit or push was performed. Further implementation
requires separate approval. Live absolute session activation remains pending.

Latest evidence: **440 backend, 99 frontend and 40 PostgreSQL tests passed**,
plus combined isolated Chrome Phases 1?3, type/lint/format/build. Live app HTTP
checks and read-only identity preservation pass. The heartbeat portion of the
restart check failed: no foreground agent process is running and the last stored
heartbeat is stale. No agent was restarted or deployed; see the Phase 3 report.

## Phase 4B backend delivery and ownership

[Phase 4B results](ui-phase4b-results.md) records 466 backend, 7 disposable-cluster
PostgreSQL, 39 live read-only and 23 schema-gate passes. Six additive tables and
typed API contracts are implemented but not deployed: live revision remains
9a4e2c7d1b60, monitoring/import flags and absolute cap remain off. Existing identities
and frontend work are preserved. Codex owns backend/contracts; KiloCode owns
apps/web/**. New frontend, live migration/activation and agent work require separate
approval. Phase 4C was subsequently delivered and Phase 4D verified its integration; see the latest evidence below.

## Phase 4D integration verification

[Phase 4D results](ui-phase4d-results.md) supersedes the older monitoring UI-pending
statements above. Real Chrome ? FastAPI ? disposable PostgreSQL verifies all seven
module foundations. No agent-dependent feature is marked operational or Complete.

Evidence: 466 backend, 115 frontend, 10 isolated PostgreSQL and 23 schema-guard
checks; real HTTP 401/403/404/409/422/503, zero GET DML/DDL, native backup/restore
round-trip with encrypted media recovery. Build/type/lint/format checks passed;
frontend files remain unchanged during Phase 4D.

Activation remains unapproved. Resolve the [KiloCode findings](phase4d-kilocode-handoff.md),
review Windows operator backup/key-recovery/restore tooling and only then propose
a separately approved live migration/activation plan. Saved flags, live schema,
records, credentials, absolute session cap and Windows Agent remain untouched.
Stop after Phase 4D; no Phase 4E or Phase 5 begins automatically.
