# Phase 4: search and navigation keyboard behavior

15 November 2026. Source and isolated browser qualification only; no deployment.

GlobalSearch previously called `blur()` on Escape, moving keyboard focus to BODY.
Escape now dismisses suggestions, preserves the query and keeps or restores focus
to that search input. The native search field's default Escape clearing is prevented;
the explicit Clear search button clears the query and restores input focus.

Arrow Down/Up moves focus through the actual result anchors and wraps at either
end while suggestions are open. Enter in the input opens the first available
result; Enter on an anchor and Tab retain native browser behavior. Modified keys
and IME composition are not intercepted. Results remain ordinary links in a
labelled region, with status announcements for loading and no matches; no custom
combobox selection or new destination protocol was introduced.

Selecting a result now restores input focus before removing its anchor. This also
fixes focus falling to BODY when the selected hash already matches the current
page and no route change occurs. Different routes retain their existing page-focus
behavior. Hash changes still dismiss search and clear its query. Pending directory
results retain the existing cancellation and permission checks.

No route helper, sidebar, employee tab, card markup, loading component, scroll
policy, theme, animation, permission predicate, API or dependency contract changed.
Dashboard KPI and Department employee cards remain native full-card anchors with
their existing destinations. Employee, department and device identities continue
to come from authorized directory responses, never display names or IP guesses.

New unit regressions cover Escape, Arrow navigation/wrapping, Enter, native Tab,
same-route result activation and IME/modified keys. The new browser matrix uses
actual production React assets with intercepted synthetic APIs at 320, 390, 768,
1024 and 1440 pixels in both themes. It exercises keyboard focus/clear/Tab exit,
consecutive searches, employee and assigned/unassigned device destinations, whole
cards, sidebar/mobile navigation, Reports, Settings, My Account and hash history.
Reduced-motion card behavior is checked at 390 pixels, and a restricted synthetic
user makes no unauthorized search-directory requests. Existing tab, people and
App-shell suites provide additional regression coverage.

These tests are not deployed API/authorization, real-network performance, physical
mobile keyboard, screen-reader speech or cross-browser certification. Search still
uses its existing debounce and bounded directory pages; it is not a full-text
search backend. Escape preserves the query deliberately; type again or refocus to
open suggestions. Existing application scroll behavior is retained rather than
introducing per-history-entry scroll restoration in this phase.

The external Sunday Phase 4 report records before/after results, exact checks,
verified backup, source hashes and recovery boundaries. No production configuration,
database, Agent, installer or staging operation is included. Stop after Phase 4.
