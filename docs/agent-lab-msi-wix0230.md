# WIX0230 correction and first LAB MSI

14 November 2026. A real **unsigned LAB MSI** compiled with WiX 4.0.4 and
.NET SDK 10.0.404. It was inspected and its embedded Agent extracted/hashed without
installation. **Production release remains blocked.** No service, enrolled state,
credential, staging or database was operated.

## Confirmed cause and correction

The original and generated WiX authoring contained these directory-only components:

| Component             | Resources / KeyPath                                                                       | Committed stable GUID                  |
| --------------------- | ----------------------------------------------------------------------------------------- | -------------------------------------- |
| `AgentStateDirectory` | ProgramData `LingaaSys360\Agent\state`, CreateFolder + `AgentStateAcl`; directory KeyPath | `D064D98A-ADB9-5BA3-9B93-03A26520078F` |
| `AgentLogDirectory`   | ProgramData `LingaaSys360\Agent\logs`, CreateFolder + `AgentLogAcl`; directory KeyPath    | `E7EF9AE7-760C-55C9-A4F4-46AD288574A4` |

They previously used `Guid="*"`. WiX cannot generate component GUIDs from directory
KeyPaths, producing WIX0230 at generated lines 23 and 30. They now have explicit
GUIDs and component `KeyPath="yes"`. `Permanent="yes"`, directory names and both
SDDL strings are unchanged. No registry marker or dummy file was introduced.

The GUIDs are fixed UUIDv5 values derived from namespace URL and the identities
`urn:lingaasys360:agent:windows:x64:ProgramData/LingaaSys360/Agent/state` and the
corresponding `/logs`. They are committed identities, not regenerated per build,
version or candidate. Keep them stable while these resources/platform remain the
same; changes require component-lifecycle review.

`AgentExecutable` retains `Guid="*"` because its explicit KeyPath is the existing
`LingaaSys360AgentExe` File. The build driver's inspection now rejects automatic
directory/ODBC GUIDs, duplicate/nil explicit GUIDs and conflicting KeyPaths before
compilation. Regression tests pin directory identities/resources and reject either
component regressing to `*`.

## Actual artifact

```text
C:\Users\Admin\AppData\Local\Temp\LingaaSys-Installer-Lab-WIX0230-a8bc794cd44e439daa3be8b5f6cb94ad\LingaaSysAgent-0.1.0-phase2d.wixfix.1-LAB-UNSIGNED-x64.msi
```

- Size: **8,581,120 bytes**
- SHA-256: `1fd817512d0c231cd27818f147cdbeb6afc9570c900efb3f1cc778e46241058d`
- Authenticode: **NotSigned**
- Actual format: **MSI**, not a Setup EXE or enrollment wizard.
- Product: `LingaaSys∞ Agent LAB ONLY`, version `0.1.0`, x64.
- LAB UpgradeCode: `{6AE44EFA-E435-57E1-A122-A4AE93E922DB}`.

The original prototype UpgradeCode in repository authoring remains unchanged.
The existing driver still derives a separate LAB family from candidate/source
identity. Changing the source digest naturally changes that LAB identity; it does
not convert this package into a production family or qualify an upgrade path.
The service name and install locations remain unchanged, so this is not safe
side-by-side with the enrolled Agent. **Do not install it on this workstation.**

The input and extracted Agent are both 8,792,911 bytes and SHA-256
`661c05ee870f03c8594502ca54e215236888402d9430861f5d5bb77b4bb04131`.
Neither input EXE nor the prior failed build folder was modified.

## Read-only verification

The existing Phase 2D driver returned exit 0. The compiler log contains no errors.
Python 3.12 msilib opened the MSI read-only. Verified:

- Three component rows; directory GUIDs match above, directory KeyPaths are empty
  in the MSI Component table (directory semantics), Attributes 272 retain x64 and
  permanence. The executable remains a file KeyPath with Attributes 256.
- CreateFolder and Directory rows retain the original resources/paths.
- MsiLockPermissionsEx has two rows referring to the correct CreateFolder keys
  and the exact original SYSTEM/Administrators/LocalService SDDL.
- File table contains only AgentPayload.exe with the expected size; Media embeds
  its cabinet. WiX extraction produced the exact input Agent hash.
- ServiceInstall remains automatic, noninteractive own-process LocalService under
  `LingaaSys360Agent`; ServiceControl remains the original standard lifecycle.
- Package/product/LAB family and architecture metadata match the build request.
  Inspection/extraction did not change the MSI hash.

WiX 4 decompilation returned WIX1059 warnings about MsiLockPermissionsEx. This is
a [known decompiler defect](https://github.com/wixtoolset/issues/issues/9096), not
proof that the compiled table is invalid. Direct table reads independently verify
`Table=CreateFolder`, the correct LockObject references and preserved SDDL. The
decompiled XML omits that permission information and must not replace the original
authoring. Effective installed ACLs remain untested.

The build receipt correctly says the driver did not perform payload extraction.
The separate structural-verification evidence records the later extraction/hash
check. No installation or native service success is inferred from either.

## Rebuild inputs and safety

Use the existing Phase 2D driver and explicit LAB acknowledgement. Current
authoring SHA-256 is
`e8db7e6159a18bbb7e82bd19b6b747e0822c15dfa3cd7837a2d09dc091c9bcfd`;
the historical Phase 2D source pin predates this fix and will intentionally fail.
Use exact installed WiX 4.0.4 and SDK 10.0.404 paths/pins recorded in the task's
`build-request.json`, the unchanged input Agent hash above and a fresh external
output directory. Do not reuse or overwrite either build folder. No dependency
installation, signing, enrollment, publication or installation is part of a rebuild.

## Remaining production blockers

This MSI has no secure enrollment wizard/broker and does not integrate CLI recovery
configuration into its service installation. Its normal MSI removal still bypasses
the CLI's device-bound approval. Signing, supported-Windows qualification,
LocalService DPAPI/ACL/TLS/reboot proof, managed uninstall attempt/outcome persistence,
trusted broker/IPC, execute-sequence authorization and native repair/upgrade/rollback
remain blocked. The production readiness flag is unchanged and false; no package
was published. Compilation, table checks and payload equality do not prove
installation, enrollment, authenticated service heartbeat or uninstall security.

References: [WiX Component semantics](https://docs.firegiant.com/wix/schema/wxs/component/),
[Microsoft MsiLockPermissionsEx contract](https://learn.microsoft.com/en-us/windows/win32/msi/msilockpermissionsex-table).
