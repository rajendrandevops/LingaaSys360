# Phase 2D: installer build source and blocked release

This phase supplies a build-only driver and reproducible source kit. **No Setup
EXE or MSI has been produced.** The installed/enrolled workstation and staging
are untouched. A Python service EXE is not an MSI, an EXE bootstrapper or a secure
enrollment wizard.

## Verified prerequisites

Python 3.12.10, PyInstaller 6.22.3, pywin32 312, psutil 7.2.2 and pytest 8.4.2 are
available. WiX, dotnet/.NET SDK, signtool, candle/light and msbuild were absent
from PATH. The checked standard .NET, SDK and WiX paths were also absent. This is
a bounded local check, not a claim that remote/nonstandard tools cannot exist.
Legacy .NET Framework 4 csc.exe and MSBuild.exe do exist under the Windows
Framework64 directory. They were not invoked and do not supply the missing WiX
CLI or modern .NET SDK. No dependencies, SDKs, certificates or signing identities
were installed or read.

Minimum compilation prerequisite: an independently approved Windows builder with
an exact qualified WiX 4.x.y CLI and its matching .NET runtime/SDK. The driver
requires their explicit paths, binary SHA-256 pins and exact versions; it never
installs tools or restores extensions/packages. Review the full tool dependency
closure too: hashing a shim alone does not qualify all managed DLLs it loads.
Windows SDK signing/verification utilities and an approved signing provider remain
separate production prerequisites. The current source has no native broker or
bootstrapper project for them to compile.

## What the new build driver does

`apps/agent/scripts/build_installer_candidate.py`:

- `--inspect` reads current WiX authoring and discovers tool paths without running
  tools, opening an MSI, accessing device state or starting a service.
- `--build-lab-msi` requires explicit `--acknowledge-unsafe-lab-only`, all input
  checksums and reviewed tool versions. It refuses existing/repository/system
  output locations. It copies only the pinned Agent payload and reviewed authoring
  into a new external directory; original sources/binaries remain unchanged.
- The copied package has **LingaaSys∞ Agent LAB ONLY** metadata and a deterministic
  lab UpgradeCode separate from the original prototype family. Service name and
  install paths remain the existing contract, so this is **not** safe side-by-side
  with an installed Agent. Build only; do not install it on this enrolled VM.
- It invokes `wix build` with fixed architecture, payload, version, intermediate
  and output paths. It never invokes msiexec, installs/removes/starts services,
  enrolls a device, signs, publishes, changes a manifest or contacts an API.
- If compilation succeeds on a future approved builder, it opens the resulting
  MSI **read-only** using Python 3.12 msilib and checks property identity, file-table
  size/count and automatic noninteractive LocalService registration. It records
  metadata, MSI checksum/size, command and blockers. This is not payload extraction,
  Authenticode, service installation or native lifecycle qualification.
- The only possible successful receipt is a **LAB MSI**, with production readiness
  false, signing not performed, Authenticode not checked and native testing false.
  No Setup.exe is generated. Partial outputs/logs are retained after failure.

The lab output is not a distributable production installer. Its MSI standard
removal still bypasses CLI authorization. The driver does not claim that an
acknowledgement flag makes removal secure. It cannot publish into the repository's
artifact store; production release remains blocked even if lab compilation passes.

## Deterministic build instructions — not executed here

The commands below require a separately reviewed toolchain manifest at an approved
builder. Assign paths/versions/checksums from that manifest; do not invent hashes
or run package installation commands to make this pass. Use a new output directory
every time. Exact inputs and commands are pinned; MSI GUID/timestamp/compression
behavior still needs real compiler qualification before claiming byte-identical
MSI reproducibility. The source ZIP itself is deterministically assembled.

Read-only inspection, supported now:

```powershell
& .\.venv\Scripts\python.exe -B apps/agent/scripts/build_installer_candidate.py --inspect
```

On the approved builder only, after reviewing the unsafe-lab limitations:

```powershell
# $tools comes from the independently approved, non-secret toolchain manifest.
$tools = Get-Content -Raw -LiteralPath 'C:\ApprovedBuild\toolchain.json' | ConvertFrom-Json
$python = 'C:\ApprovedBuild\Python312\python.exe'
$agent = 'C:\ApprovedBuild\inputs\LingaaSys360Agent-0.1.0-service-2a.1-x64.exe'
$out = Join-Path $env:TEMP 'LingaaSys-Installer-Lab-phase2d.1-FRESH'

& $python -B apps/agent/scripts/build_installer_candidate.py `
  --build-lab-msi --acknowledge-unsafe-lab-only `
  --agent-exe $agent `
  --agent-sha256 '661c05ee870f03c8594502ca54e215236888402d9430861f5d5bb77b4bb04131' `
  --authoring-sha256 '345063fdcdbf3f7c14e9dfd9f173cbf59b23ba8332d197b31c2b730e505300ca' `
  --wix $tools.wix.path --wix-sha256 $tools.wix.sha256 --wix-version $tools.wix.version `
  --dotnet $tools.dotnet.path --dotnet-sha256 $tools.dotnet.sha256 --dotnet-sdk $tools.dotnet.sdk `
  --version '0.1.0' --candidate-id 'phase2d.1' --output $out

# Nonzero means stop/review logs and any partial output. Do not install it.
$LASTEXITCODE
```

Expected output, **only if a real future build and metadata checks pass**:
`LingaaSysAgent-0.1.0-phase2d.1-LAB-UNSIGNED-x64.msi`, checksum sidecar,
`lab-build-receipt.json`, local compiler logs, frozen payload/source and intermediate
files. Those files do not exist as Phase 2D deliverables here.

After actual compilation, independently read Authenticode status with the approved
SDK/Windows verifier, hash/extract and compare the embedded payload without an
administrative MSI installation, inspect tables/sequence and retain ICE results.
Do not use `msiexec /a` as a supposedly read-only extraction. A file-table size
match is not an extracted-payload hash. Signing must follow its own approved
certificate/provider procedure; no secret/key location or signing command is
embedded in this tool. Never publish the unsigned lab artifact.

## Secure Setup and normal managed removal remain blocked

The existing authoring has an MSI Package and standard ServiceInstall/ServiceControl,
but no wizard/broker or EXE bundle. It cannot securely take enrollment input, verify
an authenticated service heartbeat and report success. The future Setup must use
the original approved LingaaSys∞ artwork, administrator elevation, truthful privacy
and capability disclosure, exact HTTPS API target and existing DPAPI/UID contract.
General enrollment must not require Employee ID and should produce Unassigned.
Enrollment input must use masked UI plus authenticated protected broker IPC; not
argv, environment, MSI properties, transforms or logs. Do not create a fake GUI
that merely launches a token-bearing CLI. Service running alone is not success.

Existing CLI removal already requires root/recent MFA, short-lived device-bound
one-use grants, server expiry/replay/revocation checks and audit. Offline/rejected
authorization prevents that managed path. It does not gate Apps & Features or
standard/silent MSI removal. The present adapter remains not-ready.

Real enforcement still needs qualified persistent attempt/outcome records,
current issuer/session/policy validation, atomic one-use redemption/start,
authenticated idempotent completion, durable journal, signing/trusted IPC and
authorized partial recovery. The trusted execute sequence must gate destructive
service/file actions in interactive/silent removal, component changes, repair,
upgrade and rollback. Cached MSI and old-product removal must be qualified too.
No UI checkbox or caller MSI property supplies authority. Do not claim protection
against local administrators or offline OS removal. No such persistence, migration
or broker implementation is substituted with a mock-ready provider here.

## Native acceptance and release gate

Use a separately approved fresh Windows guest/snapshot and synthetic lab account,
not the sole enrolled VM or its exported credential. Follow the controlled Phase 2A
native procedure after signed package/toolchain review. Qualify package contents,
ACLs, LocalService DPAPI/trust, start/stop/restart/reboot/crash recovery, one loop,
backend-confirmed heartbeat/identity and Unassigned status; then qualify removal,
offline/replay/expiry, repair, upgrade, rollback and partial failure. No native
installation, upgrade, removal or reboot is authorized by these build commands.

Production distribution remains **BLOCKED** until those results, secure wizard/
broker and MSI gates, supported-Windows matrix, signatures and release approval
exist. Keep portal artifacts draft/empty and preserve existing device state and
staging. Do not enable collectors or begin another security/infrastructure phase.

References: [WiX build command](https://docs.firegiant.com/wix/tools/wixexe/),
[Python 3.12 MSI read-only API](https://docs.python.org/3.12/library/msilib.html).
