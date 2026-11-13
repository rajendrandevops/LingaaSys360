# Windows packaging foundation

This directory documents the Batch 3 packaging strategy. It does not contain a built MSI or executable.
The [lab validation and enrollment procedure](../../../../docs/windows-agent-foundation.md)
must be completed before the installer is considered deployable. In particular,
verify the state directory and credential-file ACLs on Windows; Linux tests
cannot validate Windows ACL or DPAPI behavior.

## Executable build

Build on a Windows build host after installing the agent package and PyInstaller:

```powershell
pyinstaller apps/agent/pyinstaller.spec --clean --noconfirm
```

The build configuration excludes repository secrets, `.env`, `local-certs/`, test data, enrollment tokens, and device credentials. Do not build from a directory containing live secrets.

## Installer strategy

The preferred future artifact is a signed `LingaaSys360Agent-0.1.0-x64.msi` built on Windows. The MSI must:

- require administrator elevation
- install binaries under `%ProgramFiles%\LingaaSys360\Agent\`
- create `%ProgramData%\LingaaSys360\Agent\state\`
- create `%ProgramData%\LingaaSys360\Agent\logs\`
- install `LingaaSys360Agent` as an automatic-start Windows Service
- preserve state on normal repair
- support administrator-controlled uninstall/service removal

No MSI was built or tested in this Linux development environment.

## WiX installer source

`LingaaSys360Agent.wxs` is the initial WiX Toolset source for a future MSI. It installs binaries under `%ProgramFiles%\LingaaSys360\Agent\`, creates ProgramData state/log directories, installs the `LingaaSys360Agent` service, and does not embed enrollment tokens, device credentials, employee identity, or server secrets.

Example future Windows build command after producing the EXE:

```powershell
wix build apps/agent/packaging/windows/LingaaSys360Agent.wxs -arch x64 -d AgentVersion=0.1.0 -d AgentExePath=apps/agent/dist/windows/LingaaSys360Agent-0.1.0-x64.exe -o apps/agent/dist/windows/LingaaSys360Agent-0.1.0-x64.msi
```

Do not claim MSI validation until this command is run on a Windows build host and the installer is tested.

## V1 lab install, upgrade and removal

See [V1 readiness and evidence](../../../../docs/windows-agent-v1-readiness.md).
The current EXE was built/smoke-tested on Windows, but no MSI was built or tested
in this recovery session. It remains an unsigned lab artifact. Do not distribute
it as a production installer or publish it automatically.

After MSI compilation/signing and approval to change a dedicated Windows VM:

```powershell
msiexec /i LingaaSys360Agent-0.1.0-x64.msi
```

Use visible installer UI, review publisher/hash and approve elevation. The
documented Program Files executable is the only supported direct service-install
source; a user-profile Python virtual environment is not a service deployment.
The MSI creates restricted ProgramData state/log folders before service startup.
Before enrollment the service waits for authorized administrator enrollment.
Enroll through the hidden prompt with a portal-issued one-time authorization;
the service never collects an enrollment token interactively.

Use `service status`, `service start`, `service stop`, and `service restart`
from the installed executable. Direct `service remove` is deliberately blocked.
For the supported endpoint-authorized service removal, run the installed
executable from an elevated, visible terminal:

```powershell
& "$env:ProgramFiles\LingaaSys360\Agent\LingaaSys360Agent.exe" uninstall
```

Confirm the displayed device ID, then enter the short-lived code issued for that
endpoint in Employee 360 at the hidden prompt. The Agent redeems it online using
the endpoint's DPAPI credential before stopping/removing its service and clearing
local enrollment state. A rejected code leaves the service, state, and credential
intact. Do not pass the code on the command line.

**Current installer limitation:** Windows Apps & Features and direct
`msiexec /x` still use WiX's standard uninstall path and do not require the
endpoint authorization code. A local Windows administrator can also remove the
service through OS administration tools. Therefore this workflow is not tamper
protection. An installer/bootstrapper change is required before claiming that
all uninstall paths enforce authorization. Do not bypass this limitation by
claiming MSI enforcement.

Do not silently repair an unsafe ACL: inspect and obtain installer repair approval.

For upgrades, verify the new signature/hash, retain protected state and document
the current device ID, then install the approved newer MSI with the same
UpgradeCode. Verify LocalService identity, ACLs, DPAPI and stable device ID before
declaring success. The current version stays 0.1.0 until a reviewed release bump.
Rollback is a separately reviewed operation; do not bypass downgrade protection.

After the authorized Agent Service removal above, remove the MSI package through
Windows Apps or visible `msiexec /x <installed-package.msi>`. Direct MSI removal
without the CLI step remains possible and is not authorization-enforced.
State/log components intentionally remain
for administrator-approved recovery; they do not execute or establish persistence.
Purge retained credentials/state only after explicit approval and device recovery
decisions. No MSI installation, upgrade or uninstall result is claimed yet.
