# LingaaSys360 Agent v0.1 Console Mode

This is the first development console agent for LingaaSys360 Phase 1. It supports device identity, one-time enrollment, secure local state abstraction, authenticated heartbeat, and reconnect/backoff behavior.

It does not implement Windows Service installation, screenshots, Live View, activity tracking, app/URL tracking, USB monitoring, tamper protection, auto-update, or policy enforcement.

## Local development commands

```bash
PYTHONPATH=apps/agent/src python -m lingaasys_agent --server-url http://127.0.0.1:8000/api/v1 enroll
PYTHONPATH=apps/agent/src python -m lingaasys_agent --server-url http://127.0.0.1:8000/api/v1 run
```

For automation only, `enroll --token ...` is available. Prefer interactive token entry because command-line arguments may be visible to other local processes.

## State location

Windows defaults to `%ProgramData%\LingaaSys360\Agent\`.

Non-Windows development defaults to `~/.local/state/lingaasys360-agent` and tests use temporary directories.

## Security notes

The agent never stores the enrollment token after successful enrollment. On Windows, the device credential store uses DPAPI behind an abstraction. Non-Windows development and tests use an explicit file-based test/development credential store.

Localhost HTTP is for local development only. Non-local server URLs must use HTTPS with normal certificate verification.

## Windows Service lifecycle foundation

Batch 3 adds Windows Service-capable structure while preserving the console workflow. Service commands are Windows-only and require administrative privileges where Windows requires them:

```powershell
lingaasys360-agent service install
lingaasys360-agent service start
lingaasys360-agent service status
lingaasys360-agent service stop
lingaasys360-agent service remove
```

The service name is `LingaaSys360Agent`, display name is `LingaaSys360 Agent`, and description is `LingaaSys360 endpoint management agent.`

The service does not enroll itself and does not prompt for an enrollment token. Enroll deliberately first, then install/start the service. If service mode starts before enrollment, it remains alive in a safe non-enrolled state and logs that administrator enrollment is required.

Windows layout:

- Binaries: `%ProgramFiles%\LingaaSys360\Agent\`
- State: `%ProgramData%\LingaaSys360\Agent\state\`
- Logs: `%ProgramData%\LingaaSys360\Agent\logs\`

Credential scope: the Windows store uses DPAPI behind `WindowsDpapiCredentialStore`. Enrollment and service execution must use a service-compatible security context. For Batch 3 the planned service identity is the built-in LocalService account where practical, with state ACLs restricted to Administrators and the service identity. This must be validated on a Windows test machine before real deployment.

Windows-specific behavior not validated on this Linux development host: DPAPI runtime, service install/start/stop, automatic startup, recovery policy, Windows ACLs, reboot persistence, EXE launch, and MSI install/uninstall.
