# Batch 1 — Enterprise UI/UX quality and navigation

Completed implementation and isolated verification on **23 October 2026,
Asia/Calcutta**. Ready for user visual acceptance; Quick Connect/physical-display
text quality remains an acceptance item. Batch 2 has not started.

## A. Initial audit and preserved behavior

Resumed the existing App.tsx, enterprise.css and verify_batch1.py changes rather
than restarting them. Read Git status/diffs, the 20-route registry, App layout,
shared UI/styles, Dashboard/Devices/drawer, Agent Management, Settings, monitoring
components and the latest enterprise/agent workflow completion reports. Existing
uncommitted work was preserved.

Both approved reference PNGs and the original logo were visually inspected.
`docs/design-references/lingaasys360_device_dashboard.png` contains the Security
reference; `lingaasys360_security_settings_dashboard.png` contains Dashboard,
inventory and a drawer. Their names are reversed relative to their content. No
reference was substituted for a functioning page and no logo was recreated.

| Route/component | Confirmed issue/root cause | Severity | Change and functional risk | Verification |
| --- | --- | --- | --- | --- |
| Agent Management | Generic `.product-form` imposed an 820px maximum; inventory shared a narrow form wrapper with releases/enrollment | High | Full-width inventory; grouped release/enrollment sections; existing action handlers retained | Computed width, three viewport screenshots, context and confirmation checks |
| Route headings | Global `:focus-visible` orange outline applied after programmatic route focus | Medium | Pointer-specific heading guard; keyboard ring and heading focus retained | Actual mouse vs keyboard navigation, Tab continuation |
| Table text | Secondary `small` elements compounded already small table text; headings used tight -1.4px letter spacing at 40px | Medium | Shared 14px table labels/cells, explicit 13px secondary text, 600 header weight, 1.5 line height; heading spacing -0.02em and line height 1.2 | Computed styles, inspected screenshots, no page overflow |
| Dashboard | Embedded the complete Devices tabs/filter/pagination experience | Medium | Five-device quick-access preview, all six genuine metrics retained; full inventory link | Preview vs full Devices controls, drawer, assignment and count checks |
| Contextual navigation | Important page transitions used plain underlined links | Medium | Shared anchor control styling; mutations remain buttons; record links remain record links | Correct href/context, keyboard access and browser workflows |
| Settings Agent/Notifications/Retention | Repeated informational cards and an unnecessary Notifications→Security detour | Medium | Compact status lists and disclosure; configuration forms/permissions retained | Three widths, Security fixture suite, no saves |
| Monitoring foundations | Generic disabled panel lacked module context | Medium | Reusable icon/title/state panel with feature-specific explanation; error, denied, disabled, loading and empty results remain distinct | 15 isolated monitoring browser groups |
| Agent table / email form | Header crowding; native fieldset border inconsistent with existing form styling | Low | Header wrapping; scoped Settings fieldset border/padding correction | Inspected final screenshots and affected layout checks |
| Text through Quick Connect | Windows query reports remote session and disabled font smoothing; raw Chrome PNG text also shows rough edges | Acceptance blocker | No Windows/font-smoothing changes; no speculative CSS rendering hacks | Read-only Windows query, CSS/zoom/DPR diagnostics; physical-display comparison still required |

The baseline mouse-navigation check already had **no heading outline**, while
keyboard navigation correctly showed a solid outline. The orange rectangle is
therefore not evidence of an accidental heading border in all cases. The saved
pointer guard makes the intended distinction explicit; keyboard focus was not
removed to make screenshots appear borderless.

Preserved: original branding, Login/MFA, account/security rules, six API-backed
Dashboard metrics, department/employee workflows, assignment/history, contextual
revocation/replacement confirmation, role-scoped navigation, monitoring gates,
real PDF/CSV downloads, retention semantics and existing session behavior.

## B. Implemented improvements

### Typography, focus and design consistency

- Kept the installed system-font stack; no new font or dependency was introduced.
- Standardized workspace table text and secondary text using existing label and
  caption tokens; headings have an explicit comfortable line height.
- Retained orange keyboard focus on headings and controls. Pointer focus on a
  noninteractive route heading does not gain an orange rectangle. No global
  `outline: none` rule was added; skip links/control focus remain intact.
- Added shared `.nav-action` styling and styled navigation anchors inside action
  groups. These remain anchors with real destinations rather than fake buttons.
- Applied controls to Device Inventory navigation, contextual Security/removal
  navigation, replacement enrollment, stored-activity navigation and Audit links.
  Device/employee record links remain recognizable links.
- No arbitrary scaling, blur/filter, text-shadow, antialiasing override or Windows
  setting was used to claim sharper text.

### Agent Management and Dashboard/Devices

- Enrolled-agent inventory uses available width instead of the 820px form cap.
- Windows Agent Releases and Enrollment & Credentials are separate grouped cards;
  they stack at narrower widths. Deployment limitations appear once in an
  expandable page-level section, replacing duplicated explanations.
- Existing enrollment token handling, expiration, copy/dismiss and confirmation
  handlers are unchanged. An unpublished Windows build remains unavailable.
- Device Security stays in the existing drawer; replacement enrollment retains
  selected-device context. No endpoint operation was added.
- Dashboard keeps six actual metrics, connectivity and truthful activity status,
  plus **up to five devices** with direct drawer access. Full search, filters,
  categories and pagination belong to Devices. A clear full-inventory link and
  displayed-count explanation avoid implying that five records are the total.
- The preview reuses the existing bounded directory API and table/detail workflow;
  it does not invent data or hide required columns from the operational Devices
  table. Tables scroll internally where necessary.

### Settings and monitoring states

- Agent Settings retains its useful deployment link and compact configuration/
  capability explanation without three repeated cards.
- Notifications keeps the existing EmailTransportForm and shows safe source,
  configured-state and persisted test status in a compact list. Removed the
  unrelated Security detour; no secrets were displayed or test emails sent.
- Data & Retention shows the saved duration, the existing Privacy section link
  and a compact disclosure for unsupported lifecycle controls. Saving a value
  still does **not** activate automatic deletion.
- Security's current method, protected-account restriction, replacement/switch
  actions and rollout-disabled Passkey explanation are preserved.
- Monitoring's reusable availability panel carries the correct module icon and
  specific context: manual attendance provenance; stored activity; private audited
  screenshots; consent-only Live View; normalized usage; masked USB; unverified
  productivity coverage. Disabled features do not look like empty collected data.
- Permission denial, loading, migration/API errors and enabled-but-empty records
  retain separate branches. Check availability remains a read operation. No
  sample activity/chart was added to fill space.

## C. Exact modified files

1. `apps/web/src/App.tsx` — pointer/keyboard modality for route-heading focus only.
2. `apps/web/src/enterprise.css` — typography, navigation controls, Agent layout,
   Settings summaries, fieldset/header corrections and availability states.
3. `apps/web/src/components/AdministrationPage.tsx` — Agent section composition.
4. `apps/web/src/components/AgentInventory.tsx` — full-width inventory panel,
   navigation control and consolidated limitations.
5. `apps/web/src/components/Dashboard.tsx` — stored-activity navigation styling.
6. `apps/web/src/components/DeviceCredentialActions.tsx` — replacement navigation styling.
7. `apps/web/src/components/Devices.tsx` — Dashboard preview mode; full Devices unchanged.
8. `apps/web/src/components/MonitoringPage.tsx` — truthful shared availability presentation.
9. `apps/web/src/components/Settings.tsx` — compact information architecture and navigation.
10. `apps/web/src/components/ui.tsx` — reusable AvailabilityState presentation component.
11. `apps/web/tests/monitoring.test.mjs` — exercise the real shared presentation dependency.
12. `apps/web/tests/settings.test.mjs` — verify deployment notice in its consolidated location.
13. `apps/web/tests/verify_batch1.py` — baseline/final Chrome checks and existing-suite orchestration.
14. `apps/web/BATCH_1_ENTERPRISE_UI_UX_RESULTS.md` — this report.

`apps/web/dist/batch1/baseline.json` records pre-batch hashes. A subsequent comparison
confirmed that all changed source files are under `apps/web/`, with no removed
baseline files. Backend, migrations, Agent source and existing docs included in
that comparison are unchanged. Generated builds, logs and screenshots are local
ignored artifacts, separate from the source list above.

## D. Executed verification

Final evidence: `apps/web/dist/batch1/`. Final production test build:
`apps/web/dist/batch1-build/`. No live database write was used. Functional writes
were confined to existing disposable in-memory backend fixtures or synthetic
browser API handlers; monitoring browser tests forwarded no API requests.

| Check | Confirmed result | Evidence |
| --- | --- | --- |
| Full frontend regression | **128 passed**, 0 failed/skipped | `frontend.txt` |
| TypeScript | Passed (`tsc --noEmit`, also part of build) | `sub-bc-typecheck.txt`, `build.txt` |
| ESLint | Passed | `lint.txt` |
| Prettier TS/TSX/CSS/MJS | Passed | `prettier.txt` |
| Production build | Passed | `build.txt` |
| Python verifier lint/format | Ruff passed | Verifier check command |
| Actual-API isolated Chrome | **15 groups**, **20 routes × 3 widths**, zero runtime errors | `routes/results.json` |
| Monitoring synthetic Chrome | **15 groups**, seven modules at three widths plus dark theme, zero unmocked requests/runtime errors | `monitoring/results.json` |
| Settings Security | **11 checks**, 4 captures | `security/results.json` |
| Login/MFA routing | **8 groups** | `routing/results.json` |
| Genuine PDF/CSV export | **8 groups** | `pdf/results.json` |
| Original-logo/Login/MFA/Sidebar | **17 captures/checks** | `branding/results.json` |
| Font/keyboard/reduced motion | **6 checks**, DPR 1 and 1.25 at 100% zoom | `quality/results.json` |
| Mouse vs keyboard focus | Focus remains on route heading; mouse outline none, keyboard outline solid; next Tab control ring visible | `routes/focus.json` |
| Read-only Windows rendering | Remote session true; smoothing query succeeded and returned false; API-reported system DPI 96 | `windows-rendering.json` |

The 20 routes verified: Dashboard, Live View, Departments, Employees, Devices,
Activity, Screenshots, Apps & URLs, USB Events, Attendance, Productivity, Alerts,
Policies, Reports, Users, Roles & Permissions, Agent Management, Settings,
Audit Log and Account Security. Additional Settings Agent/Notifications/Retention
layouts were captured at each width.

Functional browser coverage includes department/employee editing (one PATCH),
device assignment/reassignment/unassignment and reload persistence, hostname/
local-IP/employee-ID lookup, header search at all widths, four-section drawer,
confirmation cancel, fixture-only revocation, scoped UI, genuine PDF/CSV filters,
MFA expiry errors, protected and optional MFA states, collapsed/expanded Sidebar,
mobile navigation, keyboard focus and internal table scrolling. No real password,
TOTP, recovery code, enrollment token or production record was used.

Verification was incremental: Sub-batch A completed seven baseline-comparable
workflow groups/all-route captures before later layout edits. Intermediate test
failures were not discarded: the Agent limitation assertion was moved to verify
the new consolidated location (including its safety wording); a whitespace-only
source assertion was corrected; the monitoring browser suite found a duplicated
page heading during loading. That UI defect was fixed with “Checking availability”
and the affected monitoring suite reran successfully. The final loading-title-only
change was followed by frontend/build/lint/format and monitoring tests; unrelated
previously successful branding/export checks were not needlessly repeated.

### Screenshots and before/after evidence

All paths below are relative to `apps/web/dist/batch1/`:

- Before Agent: `before/routes/layout-agent-management-1366.png`
- After Agent: `routes/layout-agent-management-1366.png`
- After Agent laptop/mobile: `routes/layout-agent-management-1024.png`,
  `routes/layout-agent-management-390.png`
- Dashboard: `routes/dashboard-1366.png`, `routes/dashboard-1024.png`,
  `routes/dashboard-390.png`
- Settings: `routes/layout-settings-{agent,notifications,retention}-{1366,1024,390}.png`
- Monitoring disabled: `routes/layout-activity-390.png`; all seven routes under
  `routes/`, with enabled/empty/error fixture evidence under `monitoring/`
- Contextual security: `routes/context-security-{1366,1024,390}.png`
- Keyboard/mouse heading comparison: `before/routes/focus-{mouse,keyboard}.png`
  and `routes/focus-{mouse,keyboard}.png`
- All registry routes: `routes/{route}-{1366,1024,390}.png`
- Login/MFA/Sidebar: `branding/`; exact names in `branding/results.json`
- DPR rendering: `quality/login-{1366,1024,390}-dpr-{1,1.25}.png`

Real screenshots of Agent, Notifications, Activity mobile and contextual layout
were opened and inspected. Screenshots include clearly isolated fixture records;
they are not evidence that endpoint monitoring is operating. Full-page captures
can show a fixed Sidebar only at its viewport height; this is capture behavior,
not missing navigation content.

## E. Remaining issues and readiness

**Fixed and verified:** excessive Agent width constraint, duplicated Dashboard
filters, weak contextual navigation presentation, repeated Settings cards, small
secondary table labels, tight heading spacing, Agent header crowding, native
email-fieldset framing and duplicated monitoring loading heading.

**Implemented, awaiting visual acceptance:** overall enterprise composition,
five-device Dashboard preview, typography sizes, compact Settings and module
availability panels. Keyboard heading outlines intentionally remain visible.

**Remote-session-dependent:** text is not claimed fully sharp. Computed styles
show loaded system fonts, opacity 1, no heading transform/filter, and test zoom 1.
Raw PNGs still show rough Windows glyph edges. The read-only Windows API reports
font smoothing off and a remote session; Quick Connect scaling/compression may
add artifacts. The reported DPI value is not proof of the physical monitor's
scaling. A same-size physical-display vs Quick Connect comparison is still needed.
No font files, Windows settings, browser zoom settings or antialiasing hacks were
changed to conceal this limitation.

**Backend-dependent:** no new API capability is introduced. The previous task's
local-IP lookup backend change still requires its normal backend process restart
if not already performed; this batch used the current source in isolated servers
and did not restart the running backend. Automatic data deletion/legal holds and
scheduled export lifecycle remain unavailable.

**Agent-dependent / not implemented:** live collection, streaming, remote control,
tamper codes, protected uninstall, remote service management and verified release
deployment are not supplied by this UI batch. Unpublished releases stay disabled.

**Security rollout-dependent:** Passkey deployment prerequisites/approval remain
unchanged. TOTP and policy protections were not weakened; no live Passkey rollout
or migration occurred.

## F. Deliberately preserved boundaries

No backend code, database schema/record, credentials, MFA enforcement, security
policy, monitoring gate, Windows setting or Windows Agent was modified. No Agent
was started, installed or deployed. No test email was sent to a real recipient.
No additional frontend library was installed. No commit, push, reset, clean,
restore or checkout was performed. Existing uncommitted work remains intact.

## G. Browser acceptance checklist

1. Open the existing frontend, press Ctrl+0 and Ctrl+Shift+R, then sign in normally.
   Review Login/MFA and the unchanged original logo; share no credentials.
2. Use mouse navigation through Employees/Departments/Agent Management. Then use
   Tab/Enter: normal headings should be borderless, while keyboard focus stays
   visible. Tab should continue into page controls.
3. Dashboard should show six genuine counts and a short device preview. “View all
   devices” opens the full search/filter workspace. Open a hostname/IP and inspect
   the drawer. Cancel destructive confirmations during visual review.
4. Agent Management should use full width, with release/enrollment sections and
   one limitations disclosure. Do not generate tokens or install an agent merely
   to validate presentation.
5. Review Settings → Agent, Notifications, Data & Retention and Security. Existing
   forms and safety explanations should remain usable; do not save settings for
   a visual check.
6. Visit the monitoring pages: disabled/unsupported states must remain truthful.
   Check 1366, 1024 and 390px; tables may scroll internally, but the page should not.
7. Compare raw screenshots at 100% with Quick Connect and, when available, the
   physical Windows display. Report remaining roughness without changing Windows
   settings automatically.

Stop here for user acceptance. Do not start Batch 2 automatically.
