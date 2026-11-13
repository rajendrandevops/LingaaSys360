# Phase 3: administration, governance and reporting

Windows-local validation: October 16, 2026. Phases 0–2 are preserved. This phase
implements the supported administration contracts below; it does not certify
monitoring collection, policy delivery or Windows Agent deployment.

## Delivered behavior

| Module              | Supported workflow                                                                                                                                                                                                                                                                                                                         | Explicit limits                                                                                                                                                                                                                                                                                                                                    |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Roles & Permissions | Server search/paging; custom role create/edit; permission descriptions; unused custom role deletion; role assignment through existing Users editor. Built-in and Super Admin roles protected. Grant changes revoke affected sessions; promotion into a privileged tier requires password change under the existing stronger policy.        | Role governance remains global RBAC, not a department-owned role catalog. In-use roles must be reassigned before deletion. Non-root operators cannot grant permissions they do not possess.                                                                                                                                                        |
| Audit Log           | Server search, actor username/action and inclusive UTC date filters, deterministic pagination, accurate timestamps and event details. No UI/API mutation operation. Secret-bearing metadata keys are recursively removed on write and read, including legacy responses.                                                                    | Legacy/global events remain Super Admin only. New explicitly tagged organization events use event-time department metadata. Cross-department transfer events stay root-only; no historical backfill or inference from current assignments.                                                                                                         |
| Settings            | Organization name/contact/IANA timezone validation and persistence; existing branding/privacy/idle-time controls retained. Explicit SMTP configuration form uses existing encrypted-secret save and confirmed-recipient test endpoints, fresh MFA and server dependency checks. Organization GET no longer creates a default database row. | Privacy/retention flags are configuration only. Email MFA, alert delivery and retention execution remain unavailable. No real SMTP delivery was attempted in this phase; private Chrome fixtures saved a disabled transport only. SMTP authentication usernames must be re-entered privately; blank password preserves the existing stored secret. |
| Policies            | Scoped server search/status/scope/paging, fresh department choices, create/edit/activate/deactivate, pending guards and duplicate/active-target conflict feedback. Referenced policy deletion returns a safe conflict.                                                                                                                     | Endpoint enforcement is not implemented. Active policies cannot duplicate the same normalized target/type and exact scope. Organization and department scopes may coexist; overlap/precedence for future endpoint enforcement requires a separate design.                                                                                          |
| Alerts              | Scoped persisted list, search/status/severity/date filters/paging, acknowledgment/resolution and immutable lifecycle history. Explicit Super Admin heartbeat evaluation creates deduplicated alerts from active device-status policies and actual server heartbeat state.                                                                  | No scheduled evaluator, monitoring collectors, other policy evaluators, notification dispatch or fabricated events/counts. Resolved alerts cannot be reopened. A subsequent explicit check can create a new alert if the device is still offline.                                                                                                  |
| Reports             | Scoped device inventory, immutable assignment history and persisted alerts; search, inclusive UTC date filters, paging and permission-checked CSV export. Spreadsheet formula prefixes are neutralized. Empty exports retain headers.                                                                                                      | No activity/attendance/screenshots/productivity analytics, scheduling or report jobs. Exports are capped at 10,000 rows with explicit filter-narrowing errors, never silent truncation. Inventory dates mean first enrollment and current status/assignment; assignment dates mean assignment start; alert dates mean event time.                  |

Audit scope is an explicitly reserved metadata field, supplied only by server
callers. Caller metadata cannot override it. Department, employee, assignment,
policy and alert operations supply the scope when it is unambiguous. Historical
records and existing relationships are not rewritten.

The existing premium shell, branding, navigation, login/MFA screens and password
policies are unchanged. Governance tables wrap long values without expanding the
whole viewport. Stable accessible names fix populated description textareas and
timezone/policy selectors without changing their design. Save/refresh requests
have loading, empty, success and error handling. Native confirmation protects
unused-role deletion, alert resolution/evaluation and email actions.
Paged governance/policy lists also return to page one when a refresh discovers
that every matching row has disappeared. Chrome verifies this with private role
fixtures removed while page two is open.

## Absolute session lifetime: implemented, not activated live

The new opt-in configuration is **off** by default and remains off in the actual
local environment. No live session, database security setting or `.env` value was
changed. The implementation uses the existing immutable `AuthSession.created_at`;
activity, cookie restoration and MFA-preserved sessions cannot renew that login
timestamp. The earliest of idle expiry, existing session expiry, revocation and
the absolute deadline wins. Existing CSRF, MFA, security-generation and cookie
protections remain in place.

Proposed operator configuration, **only after separate rollout approval**:

```dotenv
LINGAASYS_WINDOWS_LOCAL_ABSOLUTE_SESSIONS=true
LINGAASYS_ABSOLUTE_SESSION_HOURS=8
LINGAASYS_PRIVILEGED_ABSOLUTE_SESSION_HOURS=4
```

The guard requires Windows, development mode, the exact PostgreSQL database
`lingaasys360`, role `lingaasys360_app`, `127.0.0.1:5432`, no URL options and the
existing loopback Vite origins. It does not modify production defaults. Global
hours may be configured within 1–24; privileged hours within 1–8, clamped to the
global value. Privilege classification reuses the existing policy helper.

Activation requires an approved local configuration change, application restart
and supported revocation/re-login of existing sessions. The deadline is derived
from **current configuration**, not a persisted per-login policy snapshot.
Increasing/disabling limits could extend an unobserved expired session, so later
policy changes also require an approved revocation/re-login rollout. Do not
silently activate or change the limits against existing sessions. No migration is
needed for this implementation.

## Validation evidence

- Backend regression suite and new isolated governance tests cover protected role
  CRUD, permission escalation including an actual freshly enrolled/verified MFA
  session, affected-session revocation, scoped/redacted immutable audit reads,
  non-mutating organization reads, persisted settings, policy conflicts/filters,
  real heartbeat evaluation and lifecycle history, CSV scope/formula safety,
  pagination, empty/date errors and ordinary/privileged absolute expiry.
- PostgreSQL: 39 read-only live identity/revision/table checks plus one expanded
  connection-private TEMP-schema test. Independent commits/reloads cover Phase 1/2
  relationships and Phase 3 role grants/delete, organization persistence,
  acknowledgment/resolution/history, JSON event-time scope filtering and CSV
  output. `search_path=pg_temp` and every ORM table's temporary namespace are
  checked before writes; no public fixture rows are inserted.
- Real Chrome intercepts **all** `/api/v1` traffic and forwards it to an isolated
  in-memory FastAPI server. Combined Phases 1–3 verify role CRUD, audit filters,
  organization and disabled SMTP persistence after reload, policy creation,
  heartbeat alerts, acknowledgment/resolution/history, report pagination/CSV,
  department/device/user integration, logout, cross-tab restoration, idle/session
  expiry and 1366/1024/390px layouts. Real credentials or recovery codes are never
  entered; synthetic factors belong only to the fixture database.
- Frontend unit/API-contract tests, TypeScript, ESLint, Ruff, formatting and Vite
  production build are run against the changed code. Whole-repository Prettier
  scanning cannot enter restricted `.local-recovery`; explicit application/test/
  documentation globs avoid that private directory and preserve its ACLs.
- Windows `tzdata` is declared explicitly for IANA validation; installed timezone
  data was verified for UTC, Asia/Kolkata and America/Los_Angeles.

Final results: **440 backend, 99 frontend and 40 PostgreSQL tests passed**.
Executed suites reported no skipped tests. Backend output retains 14 existing
FastAPI/Starlette status-code deprecation warnings. Combined isolated Chrome
Phases 1–3, TypeScript, ESLint, Ruff, explicit-glob Prettier checks and production
build passed.

Live PostgreSQL service and schema revision remain healthy. FastAPI health and
Vite each return HTTP 200 at `http://127.0.0.1:8000/api/v1/health` and
`http://127.0.0.1:5173/`; OpenAPI confirms the governance routes are loaded.
Read-only fingerprints passed across the application restart for accounts, role
grants, departments, employees, assignments, device identities and credential
hashes; audit history was retained.

**Remaining runtime check:** no newer live heartbeat arrived during the 70-second
restart verification window. A subsequent read-only check found one enrolled
device, a heartbeat more than seven minutes old and no foreground agent process.
The identity/relationship checks passed, but the heartbeat portion of the checker
failed. No agent was started, installed or deployed as part of Phase 3. Live agent
reconnection needs a separately authorized run of the existing foreground agent;
the isolated agent/heartbeat integration checks passed.

## Files in this phase

Backend paths below are relative to `apps/api/`:

- `app/domains/governance/{__init__,router}.py` — supported roles/audit/alerts/reports contracts.
- `app/domains/admin/{router,schemas}.py` — reserved role/grant validation and legacy audit redaction.
- `app/core/{audit,config}.py`, `app/domains/auth/{dependencies,router,service}.py` — safe event metadata and opt-in absolute cap/remaining time.
- `app/domains/departments/router.py`, `app/domains/devices/router.py` — explicit event-time audit scope.
- `app/domains/policies/{router,schemas}.py` — directory/conflicts/validation/history guard.
- `app/domains/settings/{router,schemas}.py` — non-mutating reads and IANA validation.
- `app/main.py`, `.env.example`, `pyproject.toml` — router/no-store wiring, inactive configuration example and Windows timezone dependency.
- `tests/test_phase3_governance.py`, `tests_windows_postgres/test_organization_persistence.py` — isolated regression/persistence checks.

Frontend paths are relative to `apps/web/`:

- `src/components/{GovernancePage,EmailTransportForm}.tsx` — new pages/forms using existing components/styles.
- `src/components/{Policies,Settings}.tsx`, `src/components/operations.css` — integrated controls and responsive governance tables.
- `src/App.tsx`, `src/lib/api/client.ts` — existing route integration and authorized contracts.
- `tests/{authentication,settings}.test.mjs` — API encoding/mutations/export and permission-aware rendering.

Also: `scripts/verify_devices_fixture_browser.py`, this report,
`docs/ui-completion-checklist.md` and `docs/ui-implementation-roadmap.md`.
Unrelated uncommitted changes are preserved and are not claimed as Phase 3 work.

## Exact browser verification

Open `http://127.0.0.1:5173/`, hard refresh once and sign in normally with MFA.
Sensitive writes require MFA within five minutes; if stale, sign out and sign in
again. Do not use real records for test writes without separate approval.

1. **Roles & Permissions:** search built-in roles and expand Permissions. Their
   edit/delete controls are absent. In an approved disposable fixture environment,
   Create Role → enter name/description → choose permissions → Save Role; edit it,
   assign through Users → Edit User → Roles, and verify referenced deletion is
   unavailable. Reassign first before deleting an unused role.
2. **Audit Log:** filter by actor username, exact action and UTC dates; page through
   results, expand Event details, clear filters and Refresh Audit Log. There are
   no edit/delete actions. Scoped operators see only explicitly scoped events.
3. **Settings → Organization:** inspect saved name/contact/timezone. Changes persist
   only after Save Settings; avoid modifying the real organization just to test.
   **Notifications** contains email transport save/test controls; do not send a
   message or change live transport/security settings without authorization.
4. **Policies:** search/filter/paginate and inspect configuration-only guidance.
   Use disposable fixtures for create/edit/enable/disable and conflict checks.
   Device-status alert evaluation is a separate, confirmed action in Alerts.
5. **Alerts:** inspect actual rows or truthful empty state, search/filter/page and
   View History. Acknowledge/Resolve and Evaluate heartbeat policies change real
   data; run those only on approved fixtures or as an intentional authorized action.
6. **Reports:** choose Device inventory, Assignment history or Alerts, set UTC date
   bounds/search, page and Export filtered CSV. Confirm only authorized persisted
   rows are included; unavailable monitoring data is clearly labeled.
7. Resize to laptop/mobile widths and check tables, dialogs and keyboard focus.
   Do not expect the new eight-hour cap live until the separate rollout is approved.

Stop after Phase 3. Windows Agent development, service installation, deployment,
monitoring collectors and later roadmap modules remain outside this approval.
