# Phase 5: bounded Department and Device directories

15 November 2026. Source and isolated qualification; no deployment or operational
data access. Preserve the external Phase 5 report alongside its verified backups.

Departments no longer calls the full authorized department/employee/device
hydrator on mount. The index requests one department-directory page. A selected
department uses the existing UUID detail endpoint; only the active Employees or
Devices tab fetches related records. Employee cards use server pages of 12, and
department devices use server pages of 20. Header counts come from server totals,
never the current page length. Directory search is debounced, owner-cancelled and
late responses are ignored. Page bounds are corrected after a dataset shrinks.

Devices no longer fetches the full employee and department lists at startup.
Department and employee filter choices load on interaction. Assignment choices
load when the dialog opens and a department is selected. Search/pagination uses
the existing directory endpoints, with 20 records per page and a separately
verified selected-record pin when needed. Choice data belongs to the mounted
component; it is not a global authorization cache. Both components initialize
without operational employee/device cache contents, and paginated department
results are not written back as if they were a complete shared dataset.

No new endpoint or schema is introduced. The existing employee directory gains
an optional validated `assignment=all|assigned|unassigned` filter and optional
`include_devices=true` card summary. A current assignment must match the employee's
current department. Summary requests additionally require existing `devices:view`
permission, using the same permission dependency. All existing department scope
checks remain. Without the option, the response remains unchanged. Category text
is now included in directory search to retain the selected Department's former
category-search behavior; Employee ID, EC/name and existing device search remain.
The client supports an optional page size and cancellation for these existing
reads. No mutation or authentication transport is changed.

The assignment workflow still requires an explicitly selected existing employee
UUID, matching active department/employee, review and confirmation. Typing a new
lookup clears the prior selection/confirmation. The unchanged server rejects
duplicates/conflicts and owns audit/history. Successful assignment refreshes the
device directory and Unassigned counts; department detail/counts are freshly read
when revisited. Newly created authorized departments are searched from the API,
not an old full-list snapshot. Hostname/IP are search facts, not authority.
Employee category is not organizational level; L1/L2/L3/Manager/HR level mapping
still has no qualified persisted contract and is not inferred here.

The external report contains matched cold-load measurements for 10,000 synthetic
employees/devices, total API calls versus directory calls, exact JSON byte sizes
and controlled timing observations. These are intercepted fixtures, not production
network or PostgreSQL performance. Separate browser tests use actual production
React and real FastAPI handlers with an isolated memory SQLite database containing
1,000 employees/devices and 120 departments, both themes and all five widths.
They exercise pagination, scope/search filters, stale-response rejection, newly
created department lookup and confirmed assignment/count refresh. Existing API
tests cover authorization, conflict and audit/history without operational data.

Remaining limits: related employee device-ID/hostname arrays, per-row relationship
loads and department count queries still exist on bounded server pages. Offset
pagination is retained. Very large histories/deep pages need separate PostgreSQL
query/index qualification; no production timing or concurrency certification is
claimed. Global employee-directory administration and unrelated legacy consumers
of full-list endpoints are outside these two workspaces. The existing 30-second
device polling policy is retained, and heartbeat status remains a stored snapshot.

No shared dependency replacement, Agent/installer work, migration, staging access,
service restart, monitoring activation, commit, push or deployment is included.
Stop after Phase 5; do not begin Phase 6 automatically.
