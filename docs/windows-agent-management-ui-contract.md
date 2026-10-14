# Windows Agent management UI contract (proposed)

This is a frontend readiness contract, not an implemented agent API. Existing
screens already show server-reported enrollment, assignment, connection, agent
health, version, heartbeat, and inventory fields. Agent artifacts and one-time
enrollment tokens use existing endpoints. Policies currently describe monitoring
scope; they do not enforce endpoint tamper protection.

The management actions below must stay unavailable until the backend and agent
both enforce them. The browser must never decide whether tamper protection may
be disabled or hold a reusable uninstall secret.

| Capability                | Required server contract                                                                                                                                                                                                                                                                                                                                         | UI behavior before implementation                                                                       |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Tamper protection         | Device-scoped policy plus reported effective state, policy revision, last sync, and failure reason. Server validates role and department scope. Agent enforces the effective policy.                                                                                                                                                                             | Show “planned”; do not imply enforcement from a configured policy alone.                                |
| Maintenance and uninstall | Create a device-specific request after step-up MFA. Server issues an opaque, short-lived, single-use authorization bound to device identity, action, requester, expiry, and request ID. Agent redeems it once over authenticated transport; server records consumption and rejects replay. Include a documented break-glass recovery path with equivalent audit. | No usable action or secret until the full path exists. Never display a reusable code.                   |
| Agent updates             | Signed release manifest, target version, staged rollout policy, device-reported installed version and update phase, failure reason, and timestamps. Server authorizes rollout changes.                                                                                                                                                                           | Show reported installed version only; do not claim an update was scheduled or completed.                |
| Agent audit history       | Paginated device-scoped events for enrollment, assignment, policy changes, maintenance requests, authorization redemption, update attempts, and failures. Include actor, source, timestamp, correlation ID, and outcome. Server applies RBAC and department scope.                                                                                               | Link to existing Audit Logs only where they contain actual events; otherwise mark this history planned. |

Before enabling any new control, test denial for unauthorized roles and other
departments, expiry and replay rejection, MFA enforcement, agent disconnect and
reconnect, and audit completeness. A failed request must display its real server
result without an optimistic success state.
