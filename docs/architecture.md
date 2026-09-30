# Local hardening architecture

```mermaid
flowchart LR
    W[React + TypeScript] -->|local HTTP /api/v1| A[FastAPI]
    A --> G[Auth state machine + RBAC + audit]
    G --> D[(PostgreSQL)]
    A --> S[Encrypted settings / SMTP boundary]
    E[Future transparent endpoint agent] -. deferred authenticated telemetry .-> A
    U[Later corporate user] -. HTTPS via internal DNS and reverse proxy .-> W
```

Implemented local domains include bootstrap/authentication, pending password and
2FA challenges, sessions, permissions and default roles, administrative users,
departments, device enrollment/assignment contracts, productivity taxonomy and
rules, department-scoped policies, organization branding, SMTP configuration,
privacy/security settings, audit logs, search, and honest monitoring summary
contracts.

Alembic owns all schema evolution. Branding assets are validated PNG/JPEG/WEBP
files stored server-side in the organization profile, capped at 2 MB, and
available to the public sign-in shell without browser persistence. Security
secrets use application-layer encryption and are never returned after saving.

The normalized future usage contract separates application/domain identities
from observations. It records classification source and version and accepts
optional normalized context metadata without authorizing content inspection.

## Later deployment boundary

```text
corporate user -> HTTPS -> internal DNS / reverse proxy
               -> LingaaSys360 Web/API -> isolated PostgreSQL
```

A later deployment phase must decide internal DNS, TLS certificates, reverse
proxy, firewall rules, PostgreSQL network isolation, backups, log rotation,
secret management, service accounts, systemd/container strategy, monitoring,
and rollback. No LAN exposure or production deployment is part of this phase.
