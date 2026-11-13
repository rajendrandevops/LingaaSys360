# Device assignment, contextual agent actions and MFA switching

Verified locally on 22 October 2026 (Asia/Kolkata). This continues the existing
enterprise UI implementation. No live accounts, device records, credentials,
security settings, migrations or Agent processes were changed. No Git commit,
push, reset, clean or restore was performed.

## Outcome and classification

| Requirement | Actual result | Classification |
| --- | --- | --- |
| First authorized enrollment creates an unassigned device | Existing backend behavior retained and tested. Enrollment needs no employee binding. The UI shows hostname, observed IP, platform, heartbeat and Unassigned. | Implemented and verified in fixtures |
| Department → employee assignment | Existing department-first selector searches employee code/ID, EC number and name; shows selected employee details and requires confirmation. Initial assignment, reassignment, unassignment, counts, reload persistence and history verified. | Implemented and verified |
| Installed Windows Agent appears in Devices | Server enrollment contract verified; this task did not install/run an endpoint or verify a fresh physical installation. | Live installation verification blocked on separate approval/readiness |
| IP lookup | Devices, Dashboard inventory and Agent Management use the shared scoped directory. Server-observed IP lookup already existed. Exact normalized local IPv4/IPv6 lookup now also uses only the latest heartbeat. Clicking the table IP opens device context. | Implemented and verified |
| Contextual Revoke Token | Now in Device details → Security, with selected hostname, inline confirmation, busy/error handling and success refresh. Backend requires Super Admin and fresh MFA and audits the action. | Implemented and verified |
| Replacement / rotation | Device Security links to the existing replacement workflow with the stable device ID selected. Actual rotation occurs only when the authorized endpoint consumes the replacement token. | Implemented and verified server contract; no live rotation |
| Protected uninstall / tamper code | Explicitly unavailable. Revocation does not uninstall software, delete records or establish that removal is safe. No removal success is fabricated. | Not implemented; requires backend and Agent support |
| One primary MFA method | Existing backend retires the previous method only after successful replacement verification; old recovery codes and sessions are invalidated. No MFA policy/model rewrite needed. | Implemented and verified in isolated backend/Chrome tests |
| Live Passkey/phone QR | Deployment gate, migration and origin prerequisites remain unmet; physical authenticator not tested. | Implemented but feature-gated; live rollout blocked |
| Mandatory Super Admin MFA | Disabling the only verified method remains forbidden. Replacement and method switching preserve protection. | Implemented and verified |
| Enterprise workflow/readability | Contextual actions and explanatory text refined without changing branding/navigation or unrelated layouts. Three widths verified. | Implemented; awaiting user acceptance |
| Employee monitoring, tamper enforcement, remote uninstall/service control | No collectors, enforcement or endpoint deployment added. Existing architecture is not live monitoring. | Foundation only / unavailable |

## Changes and root causes

### Assignment and lifecycle

The reported initial-assignment expectation was already supported. Enrollment
creates an unassigned device; heartbeat updates connectivity independently of
assignment. Administrative assignment is a separate authenticated operation.
Existing records, device identity and credential hashes are not rewritten by
assignment. Missing departments/employees have explicit empty states and links
to their existing management pages; no fictional record is created.

The existing assignment flow was retained, not duplicated. Browser fixtures
verified one POST for assignment, one PUT for reassignment and one DELETE for
unassignment; identity and two assignment-history records survived. The same
agent credential continued to send heartbeats after assignment. Employee editing
still sent exactly one PATCH.

### Contextual actions

Previously the drawer had only a generic credential-administration link, while
Agent Management listed a direct revoke action. The drawer now contains the
selected device's **Revoke Token** control and explicit consequence/confirmation.
Agent Management links back to that device's Security section rather than
offering a competing revoke button. Replacement enrollment remains in the
existing token-handling workflow, opened with the device already selected; no
new token storage/display implementation was introduced.

The action is a call to the existing server endpoint, not local UI simulation.
No POST occurs on opening, canceling or inspecting the drawer. Failed/stale MFA
shows the API error and ordinary reauthentication guidance. The existing fresh
MFA window is five minutes; it was not extended. Successful revocation refreshes
the directory and detail response and reports that replacement enrollment is
needed to reconnect. Identity, assignment and history remain.

### IP lookup

The directory searched `Device.ip_address` (server-observed address), but not
agent-reported local addresses in heartbeat metadata. A valid IP query now also
matches an exact normalized JSON array element in the latest heartbeat, using
portable PostgreSQL/SQLite JSON text extraction. It does not search historical
heartbeats or treat a local-IP substring as a full address. Existing text search
semantics for hostname/observed IP/employee remain unchanged.

Department authorization predicates remain outside the search OR expression.
Empty/out-of-scope queries return no rows or counts. GET queries remain read-only.
Observed and local IPs are separate facts; a NAT address can match several devices,
so search does not automatically choose one. Open the matching hostname/IP.

### MFA method model and live blockers

Settings now explicitly states that only one primary method is active. The old
method remains active during enrollment; verification activates the replacement,
retires the old method, invalidates old recovery codes and revokes sessions.
This already exists in `auth/webauthn_service.py` and `auth/service.py` and was
verified without changing either file.

The disabled control is a policy restriction, not a broken replacement API:
Super Admin must always retain a verified MFA method. Optional-MFA accounts keep
their existing current-code-confirmed disable flow. Stale authentication and
capability-check failures have separate visible errors; neither enables a bypass.

Read-only inspection of the actual local configuration/schema confirmed:

| Check | Observed result |
| --- | --- |
| `webauthn_enabled` | `false` |
| RP ID | `localhost` |
| Configured WebAuthn origin | `https://localhost:5173` |
| Configured origin allowlisted | No |
| Live Alembic revision | `9a4e2c7d1b60` |
| Required WebAuthn head | `c7f31a9b2e60`, not applied |
| Existing development browser origin | HTTP local development; not the configured HTTPS ceremony origin |
| Absolute session cap | Disabled; unchanged |
| Monitoring foundation flag | Disabled; unchanged |
| Physical phone/security-key validation | Not performed; Chrome virtual CTAP2 only |

The primary immediate blocker is the disabled rollout flag. Enabling that flag
alone would not establish readiness. A future separately approved rollout must
provide trusted HTTPS, exact origin/CORS and RP configuration, migration and
backup/rollback review, and physical authenticator acceptance. A phone QR is a
browser-provided cross-device WebAuthn ceremony; the application must not invent
a QR authentication fallback. No live factor was enrolled or switched here.

## Existing API contracts preserved

| Method / endpoint | Use and authorization |
| --- | --- |
| GET `/api/v1/devices/directory` | Scoped device read; existing q/view/department/employee/page filters. `q` additionally matches latest local IP as described above. No writes. |
| GET `/api/v1/devices/{id}` | Scoped context, diagnostics and authorized assignment history. No writes. |
| POST `/api/v1/devices/{id}/assignment` | Existing authorized initial employee assignment. |
| PUT `/api/v1/devices/{id}/assignment` | Existing authorized reassignment; department boundaries preserved. |
| DELETE `/api/v1/devices/{id}/assignment` | Unassignment only; device/history retained. |
| POST `/api/v1/devices/{id}/agent-credential/revoke` | Super Admin + recent MFA + existing CSRF/session controls; 204 on success; `agent.credential_revoked` audit event. |
| POST `/api/v1/agent-enrollments` | Existing agent configuration permission + recent MFA; replacement identity additionally requires Super Admin. Returns a one-time token through existing private UI. |
| POST `/api/v1/agent-enrollments/consume` | Existing enrollment-token authorization; new identity starts unassigned; replacement is bound to existing identity. |

No new endpoint or migration was added. Existing structured API errors are shown;
403 `fresh_mfa_required` is not silently retried. Token revocation does not remove
the endpoint. No unsupported tamper/removal API is called.

## Executed verification

Evidence root: `apps/web/dist/agent-workflow/` (ignored local artifacts).
Production test build: `apps/web/dist/agent-workflow-build/`.

| Check | Confirmed result / evidence |
| --- | --- |
| Full backend regression | **534 passed**, 0 failures/errors/skips; `backend.xml`, `backend.txt` |
| Final context security tests | **3 passed** after adding the independent role-boundary assertion; `context-final.xml` |
| Frontend regression | **128 passed**, 0 failed/skipped; `frontend.txt` |
| Isolated PostgreSQL | **10 passed, 3 skipped**; `postgres.txt`; private loopback cluster stopped afterward |
| TypeScript + production build | Passed; `build.txt` |
| ESLint | Passed; `lint.txt` |
| Prettier frontend TS/TSX/CSS and MJS | Passed; `prettier.txt` |
| Changed Python lint/format | Ruff passed |
| Isolated actual-API Chrome workflows | **12 groups**, all **20 routes × 1366/1024/390px**, no page overflow; `routes/results.json` |
| Security UI synthetic fixtures | **11 checks, 4 screenshots**; protected/optional MFA, stale auth, gating and current-method labels; `security/results.json` |
| Native Chrome MFA workflows | **6 groups**; TOTP cancel/replacement, virtual Passkey registration/login and switch back to TOTP; `passkeys/results.json` |
| Inventory edge fixtures | **5 groups**; paging, role-hidden actions, 403/404/503 handling, empty search, contrast; `inventory-edges/results.json` |
| Genuine PDF/CSV | **8 groups**; filters, empty data, limits/retry and fresh MFA; `pdf/results.json` |

All browser writes were intercepted and dispatched to isolated in-memory API
fixtures, or synthetic state fixtures. No real passwords, TOTP/recovery codes,
tokens or employee monitoring records were submitted. Screenshot captures of the
new contextual actions contain fixture identities and no credentials.

The PostgreSQL suite's three skips are existing Phase-4D-only backup/restore,
monitoring browser and authorization/retention matrix checks. This run did not
claim those checks passed. New local-IP JSON lookup, scoping, history exclusion
and GET integrity passed against actual isolated PostgreSQL.

The initial PostgreSQL run had 9 passes, 1 failure and 3 skips: adding the new
unassigned fixture before an old screenshot test changed that test's unqualified
first-device selection. The new uniquely named fixture now runs after the tests
that rely on the original dataset. The clean rerun above passed; the initial
result is retained in `postgres-initial.txt`. No production change was made for
this fixture-order issue. The first sandboxed build could not read its config
ancestors; the authorized build completed normally.

### Screenshot evidence

- `apps/web/dist/agent-workflow/routes/context-security-1366.png`
- `apps/web/dist/agent-workflow/routes/context-security-1024.png`
- `apps/web/dist/agent-workflow/routes/context-security-390.png`
- `apps/web/dist/agent-workflow/routes/device-{overview,security,activity,history}-{1366,1024,390}.png`
- `apps/web/dist/agent-workflow/routes/{route}-{1366,1024,390}.png` for all 20 routes
- `apps/web/dist/agent-workflow/security/security-{1366,1024,390}.png`
- `apps/web/dist/agent-workflow/security/passkey-current-390.png`

Desktop/mobile contextual screenshots were visually inspected. The drawer scrolls
vertically and its controls wrap on mobile without horizontal overflow. Existing
rough text from the remote Windows rendering environment remains a user-acceptance
issue; this task made no smoothing, Windows display or typography changes.

## Exact changed source/document files

1. `apps/api/app/domains/devices/directory.py` — latest normalized local-IP lookup.
2. `apps/api/tests/test_agent_context_workflow.py` — three isolated query/security tests.
3. `apps/api/tests_windows_postgres/test_phase4b_isolated.py` — PostgreSQL local-IP regression.
4. `apps/web/src/components/DeviceCredentialActions.tsx` — new confirmed contextual revocation and removal limitations.
5. `apps/web/src/components/DeviceDetailsDrawer.tsx` — contextual actions and direct Security links.
6. `apps/web/src/components/Devices.tsx` — clickable IP and post-action refresh/notification.
7. `apps/web/src/components/AgentInventory.tsx` — contextual Security link replaces generic revoke action; replacement retained.
8. `apps/web/src/components/Settings.tsx` — explicit one-primary-method switching explanation.
9. `apps/web/tests/verify_agent_workflow.py` — new guarded browser runner/workflow checks.
10. `apps/web/tests/verify_enterprise_reference.py` — updated actual action names and role assertions.
11. `docs/agent-assignment-and-mfa-workflow-results.md` — this report and contract clarification.

The pre-edit source hashes are retained at `baseline.json`; the PostgreSQL test
file is separately listed above because that baseline covers `apps/api/tests`
but not its sibling `tests_windows_postgres`. Existing uncommitted files and
previous reports were preserved.

## Safe browser acceptance

Both `http://127.0.0.1:5173/` and
`http://127.0.0.1:8000/api/v1/health` returned HTTP 200 at the end of this task.
The existing `scripts/dev_windows.py` starts FastAPI without `--reload`.
Consequently, the new backend local-IP search will load on the next normal
development-backend restart; it is verified in isolated servers, not claimed
loaded into the already-running live process. No restart was performed here.
Frontend changes are served by the existing Vite development process. Observed-IP
search and the credential-action API already existed. No migration is required.

1. Hard-refresh the existing local application and authenticate normally. In
   Devices, select Unassigned and inspect an existing authorized device.
2. Search an observed IP or a full local IP reported in its latest heartbeat.
   Open the matching hostname/IP. Multiple matches are possible behind NAT.
3. Inspect Overview and History. Open Assign/Manage Assignment to review the
   department-first selector, employee number/name search and confirmation summary;
   cancel unless you intend to authorize a real assignment.
4. Open Security. Inspect Revoke Token and its consequences; cancel confirmation
   to avoid any live credential change. Protected removal is explicitly unavailable.
5. Follow the device-specific replacement enrollment link to inspect context,
   but do not issue a real token unless separately intended. The Security link
   returns directly to the same device drawer.
6. Settings → Security should show the current primary method, why Super Admin
   cannot disable its only factor, the rollout-disabled alternative and switching
   steps. Do not replace a factor merely for visual review.

No Agent installation/deployment or monitoring begins after this task. Future
live Passkey rollout, live credential actions and physical Agent installation
acceptance require their own explicit authorization and readiness checks.
