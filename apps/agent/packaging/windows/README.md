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
wix build apps/agent/packaging/windows/LingaaSys360Agent.wxs -d AgentExePath=apps/agent/dist/windows/LingaaSys360Agent-0.1.0-x64.exe -o apps/agent/dist/windows/LingaaSys360Agent-0.1.0-x64.msi
```

Do not claim MSI validation until this command is run on a Windows build host and the installer is tested.
