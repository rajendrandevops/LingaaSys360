# Dashboard module development 01

## Scope and preservation

Work started on `main`, HEAD `2e63a3ba5f1982331e70466ad3692e353ac772bc`,
with 99 modified tracked files and 143 untracked status entries (some directories
collapsed). Existing changes were retained. The Dashboard and its existing
initial-render test harness were backed up before modification. Five new paths
were recorded as absent before creation.

External evidence directory:
`C:\Users\Admin\AppData\Local\Temp\LingaaSys360-Dashboard01-20261110_165253`.
Backups preserve repository-relative paths under `originals/`.

| Existing file                           | Original and verified backup SHA-256                               |
| --------------------------------------- | ------------------------------------------------------------------ |
| `apps/web/src/components/Dashboard.tsx` | `ec8a5e82464382f12e565aba006a71435db6da1e00cecc327dc31fe2521d07d5` |
| `apps/web/tests/settings.test.mjs`      | `00fbb68a521e3df8ff68ef6b3ed1d31b428bda0eacf3b6f7e194b43bde69e67d` |

## Confirmed defects and changes

- A later shared CSS rule hid all connectivity subcounts. Dashboard-only CSS now
  exposes assigned/unassigned, stale and never-connected counts.
- Every poll replaced successful content with a loading panel. Background refresh
  retains current cards with an explicit refreshing status, schedules the next
  poll after completion, and avoids hidden-page requests. Errors remove counts
  and offer Retry; a pending request cannot create an overlapping poll.
- The offline legend used orange while the bar used the offline token. Both now
  use the same token. Percentages use the server's managed-device denominator.
- Date validation did not explain the server's 366-day limit. Inline validation
  now rejects oversized/reversed ranges and the unsupported maximum end date.
  Existing UTC query parameters and alert/usage-only filter scope are preserved.
- Missing fields could display as `Restricted`. A pure validator now rejects
  incomplete, invalid or inconsistent responses instead of presenting successful
  KPI data. `Restricted` remains limited to existing navigation restrictions.
- Inherited mobile heading centering and cramped date inputs caused inconsistent
  alignment and cropped date placeholders at narrow widths. Dashboard-only
  breakpoints align the heading and stack date controls at 420 pixels or less.
- Scoped typography uses the existing system-font, label and caption tokens,
  standard weights, normal KPI letter spacing and tabular numbers. Cards use
  consistent padding, responsive columns and wrapping for large counts.
- Shared hover transforms and panel entrance animations can move text through
  fractional positions during animation. They are disabled only within the
  Dashboard. No persistent text scaling or fractional transform was found on the
  Dashboard itself. This does not establish a cause for physical-display blur:
  browser zoom, Windows display scaling, ClearType and RDP remain distinct factors.

No shared shell, breadcrumb, sidebar or branding changes were necessary. Existing
navigation and permission checks remain in place. There are no Dashboard tables
or employee/department-name rows; long-name table scenarios do not apply here.

## API and widget definitions

The Dashboard calls only the existing authenticated `/monitoring/summary` API.
Its backend implementation was inspected, not executed against a database.
Dashboard application code imports no mock data. Browser fixtures are test-only.

| Widget                          | Existing persisted-data contract                                                                                                                                                                                        |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Managed devices                 | All inventory devices returned within the server's authorized department scope.                                                                                                                                         |
| Assigned / unassigned           | Presence / absence of a current assignment (`unassigned_at IS NULL`); not inferred from connectivity. Department scoping may exclude unassigned devices.                                                                |
| Online                          | Server-maintained last-seen time within the configured online window, including the server's permitted future-clock tolerance.                                                                                          |
| Offline                         | The complement of online, including stale and never-connected devices. Stale and never-connected are subsets, not extra devices.                                                                                        |
| Unknown connectivity            | No separate summary field; explicitly described as not separately reported. No invented zero or residual count.                                                                                                         |
| Employees / departments         | Scoped persisted record counts, with no active-only filter. Existing restricted display behavior remains.                                                                                                               |
| Open alerts                     | Persisted open alert records, scoped by event-time department and optional UTC occurrence dates. Zero means no matching stored open alerts, not functioning endpoint alert collection.                                  |
| Agent health / latest heartbeat | Device endpoints contain these details, but the summary does not aggregate them. The UI explicitly states this limitation and does not fetch the device directory to manufacture aggregates.                            |
| Summary update                  | Server summary-generation timestamp, shown in local time with a timezone label; explicitly not a device heartbeat.                                                                                                      |
| Activity / productivity         | No live activity or productivity KPI. Stored usage observations may be counted, but do not establish live collection. The server reports `agent_collection: not_implemented`; the UI retains a clear unavailable state. |

No backend contract or schema change was needed or made. Verifying live PostgreSQL
contents, endpoint monitoring, agent health aggregation and a future productivity
definition requires separate work and approval.

## Validation and visual evidence

Final frontend suite: **177 passed, 0 failed**, including **30 new Dashboard
contract/date cases**. Typecheck, ESLint and targeted formatting checks passed.
The existing settings test harness now loads the real pure Dashboard helper;
its authentication and settings tests are otherwise unchanged.

Commands from the repository root:

```powershell
npm.cmd run test:ui
npm.cmd run typecheck
npm.cmd run lint
node node_modules/prettier/bin/prettier.cjs --check apps/web/src/components/Dashboard.tsx apps/web/src/components/dashboard.css apps/web/src/lib/dashboard-summary.ts apps/web/tests/dashboard.test.mjs apps/web/tests/settings.test.mjs docs/dashboard-module-results.md
.\.venv\Scripts\python.exe -B -m ruff check --no-cache apps/web/tests/verify_dashboard_browser.py
.\.venv\Scripts\python.exe -B -m ruff format --no-cache --check apps/web/tests/verify_dashboard_browser.py
git diff --check
.\.venv\Scripts\python.exe -B apps/web/tests/verify_dashboard_browser.py --base-url http://127.0.0.1:5187 --output C:\Users\Admin\AppData\Local\Temp\LingaaSys360-Dashboard01-20261110_165253\browser
```

The browser command uses a separately started Vite server on loopback port 5187.
Its harness renders the actual Dashboard with the existing shared CSS and an
ephemeral browser profile. All API requests are fulfilled locally; unexpected
requests are blocked. No API, database, real users or production system is used.

Chrome 157 on Windows (`Win32`), 100% zoom and device scale factor 1 passed seven
scenario groups: initial loading/counts; slow nonoverlapping refresh; hidden-page
poll suppression; desktop/narrow layouts and dark theme; UTC date filters;
failure/malformed/empty states; restricted navigation, large counts and keyboard
date-control navigation. No browser exceptions or unexpected requests occurred.
Screenshots and `results.json` are in the external `browser/` directory, including
desktop light, 768/390/320-pixel layouts, 390-pixel dark, loading, error, empty and
large-count states. Captures were visually inspected.

The authenticated application shell, physical Windows display scaling, RDP,
screen-reader operation and real PostgreSQL integration were not visually or
end-to-end qualified. No claim is made for those checks. No database, security,
agent, packaging or service behavior was changed; no commit or push was made.
