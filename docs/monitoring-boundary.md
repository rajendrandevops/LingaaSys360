# Monitoring and device-data boundary

The web console does not invent telemetry. Device, department, assignment,
policy, settings, and identity records come from PostgreSQL-backed APIs.
Activity, application/domain usage, screenshots, USB events, attendance, Live
View, and agent health retain honest empty states until authorized collection
exists.

The future boundary is:

```text
managed device
  -> explicitly installed LingaaSys360 Agent
  -> authenticated ingestion contract
  -> normalized identities and usage observations
  -> department/organization classification policy
  -> permission-aware aggregates and audited access
```

The database now separates application identity, executable identity, domain
identity, employee, device, department, timestamps, duration, classification,
rule source, reason, and version. Optional `context_metadata` is the future
boundary for lawful normalized signals. For example, `youtube.com` can later
carry a training/education category supplied by an authorized agent rather
than treating every video as identical. The boundary does not authorize page
content, messages, form data, credentials, keystrokes, webcam/microphone
capture, or covert collection.

Classification resolves a department explicit rule first, then an organization
default, then neutral. It describes categorized work time and must not be
presented as an objective score of a person.

Policy records support organization and real PostgreSQL department scopes.
Their current enforcement status is always `configuration_only`. Blocking,
screenshots, USB collection, application/domain telemetry, Live View, and
retention deletion remain deferred until a reviewed agent and processing layer
exist.

## Super-Admin-only surfaces

USB Events is a sensitive security feature. Current product policy grants it to
the root Super Admin account only. The `usb_events:view` and `usb_events:export`
catalog keys are retained for future policy evolution, but they are deliberately
_not_ sufficient to reach the surface.

- Frontend: `canViewPage('usb-events', user)` returns `user.is_super_admin ===
true` only (`apps/web/src/App.tsx`). Because the sidebar is already filtered
  through `canViewPage()`, the item is removed, and a manually entered
  `#/usb-events` route lands on the existing "Access restricted" guard. The
  account is identified by the root-account flag, never by username, display
  name, email, or a role-name string.
- Backend contract: no USB Events endpoint exists yet. When one is added it must
  depend on `require_super_admin`
  (`apps/api/app/domains/auth/dependencies.py`) rather than on
  `require_permissions("usb_events:view")`, so an ordinary role holding the USB
  keys is still denied with `403 super_admin_required`. Frontend hiding alone is
  not sufficient; the server remains authoritative.
- Regression cover: `apps/api/tests/test_super_admin_only_surfaces.py`.
