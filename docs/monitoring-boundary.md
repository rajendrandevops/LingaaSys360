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
