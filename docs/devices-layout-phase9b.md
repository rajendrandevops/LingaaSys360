# Phase 9B: Devices visual correction

20 November 2026. This phase corrects the Devices presentation following the
acceptance override. Passing tests alone does not establish visual completion.
The external Phase 9B report contains actual before/after screenshots, inspected
viewports, hashes and the remaining review limits. No deployment occurred.

## Confirmed visual problems and corrections

The previous Devices page repeated its status choices as metric cards and tabs.
Its flex filters mixed one-control fields with two-control directory searches,
misaligning their baselines. Directory pagination expanded the filter area. Desktop
CSS forced a 1,280px table, while narrow-screen CSS hid IP/department columns.
Default rows exposed UUIDs, OS, Agent version, enrollment and reported-health data.

There is now one primary status group: All Devices, Unassigned, Assigned and Needs
Attention, with the same scoped counts. Connectivity remains the existing view
selector; its options retain Online/Offline/Stale/Never Connected counts. Existing
view semantics are unchanged; this does not add independent assignment/connectivity
query dimensions to the backend.

Search, connectivity, Department and Employee use one responsive grid: four
columns on wide screens, two on tablets, one on phones. The directory filters use
disclosures with their own search, selection and choice-page controls inside.
Opening one closes the other; Escape closes it and restores summary focus. Clicking
outside closes it. Selection retains the actual UUID and closes its picker.
Assignment-dialog selectors keep their original inline presentation and logic.

Default rows show hostname, IP, assigned employee, department, connectivity and last
heartbeat, plus the existing actions. Technical fields remain in the unchanged
details drawer. Desktop tables fit their container; narrower layouts present
labelled cards with every field and action visible. Device pagination remains
below the inventory and separate from directory-choice pagination.

## Related directories

After the Devices screenshot review, Departments and Employees showed the same
fixed-width directory problem on narrow screens. Their queries and actions are
unchanged. Labelled cards expose every directory fact and existing action on narrow
screens, with semantic row headers and cell labels. Wide directories fit their
container. Department totals use one compact three-column strip on phones rather
than three large stacked cards.

## Verification scope

Devices before and after captures use actual production React assets in Chrome,
at 390, 768, 1280 and 1440px in light/dark themes. Every request is intercepted;
records are synthetic. Native PNGs are not edited. Visual inspection is recorded
separately from assertions for filter alignment, visible fields, no horizontal
overflow, contained pagination, keyboard operation and technical details.

The real memory-API browser verifies assignment, conflicts, scoped counts,
pagination, stale-response rejection and employee UUID mapping. Existing long-name,
IPv6, drawer, error, assignment and read-only tests run through an external adapter
that opens the new pickers and includes their styles. Original tests remain intact.
Fewer legacy keyboard-scroll cases run because the table no longer overflows.

Full frontend units, TypeScript, ESLint, formatting, production build, navigation
and selected guarded API regressions are recorded in the report. No full backend
suite or new production qualification is implied by historical results.

## Remaining limitations

- Wide Reports export tables still require horizontal scrolling. They were
  inspected but not redesigned as part of these directory corrections.
- Other-module screenshots sample route states. Unavailable/denied monitoring
  views do not qualify data-rich collection layouts or implement collectors.
- This is synthetic Chrome evidence, not live TLS/data, screen-reader speech,
  other browser engines, physical mobile hardware or full WCAG certification.
- Long unbroken values can wrap and increase row/card height. No information is
  silently clipped, fabricated or removed from its details view.

No whole-application visual-completion claim is made. The requested Devices P0
fixes are implemented for the inspected layouts; the screenshots remain available
for user review.

## Files and preservation

Changed originals: Devices.tsx, DirectorySelect.tsx, Departments.tsx and
Employees.tsx. New files: device-inventory.css, directory-cards.css,
verify_devices_phase9b_browser.py and this document. All original files were backed
up and hash-verified before modification. Exact original/final hashes and absolute
backup paths are in the external report.

Backend logic, scoped queries, RBAC, assignment confirmation/history, search,
pagination, prior source changes, dependencies and approved artwork are preserved.
No Agent/installer work, credential access, database/schema change, staging
connection, service restart, publication, deployment or destructive Git action was
performed. Phase 10 is not started.
