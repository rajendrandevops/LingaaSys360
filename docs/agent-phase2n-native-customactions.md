# Phase 2N: native MSI authorization source

23 November 2026. **Partial source implementation. Native CustomAction DLL/MSI
candidate NOT BUILT; production activation disabled.** No approved C++/Windows SDK
toolchain was found in PATH/checked standard locations or supplied by the operator.
No tools were installed. No approved disposable Windows/PostgreSQL target exists.

## Native entry points and trust boundary

`packaging/windows/native` contains a C++17 x64 DLL project and four `.def` exports:
PrepareManagedLifecycle, BeginManagedLifecycle, RecordManagedRecovery and
RecordManagedOutcome. They use the Windows Installer API, not a managed DLL shim.
Compilation is unverified; source/static tests cannot substitute for it.

Preparation resolves actual component action states, requires rollback enabled,
generates a random transaction nonce and populates all deferred action properties.
Only public product/nonce/kind context is passed: no token, credential, URL, key,
filesystem path or user-supplied approval. Unsupported component states fail closed.
Repair/removal/mixed-feature scopes are distinct. Upgrade/old-product correlation
is not inferred from caller MSI properties and remains blocked pending real evidence.

Begin checks scheduled execution, bounded CustomActionData and a fixed local pipe.
Native policy is source-disabled with empty publisher/image pins and zero server
public key; it refuses before pipe contact. Source implements kernel server PID,
held process/image, SYSTEM peer, protected owner/DACL/reparse, Authenticode signer
and image hash checks. A begin ACK cannot authorize mutation: the native CNG
verifier requires a fresh nonce/product/scope-bound P-256 server permit.
Positive publisher/revocation, ancestor lifetime, dependency closure, exact running
image/transaction and real cross-account IPC are still unqualified.

The fixed 276-byte permit ABI contains public operation/claim/machine/device IDs,
UID hash, package hash, policy revision, validity and a raw P-256 signature. The
independently trusted broker must additionally attest the actual MSI transaction,
package lease and target identity. Cryptographic verification is not native truth.
The real attestor, signing/bootstrap provisioning and registered listener are missing.

Rollback/commit observations are best effort. Failure to reach the broker must not
interrupt Windows Installer's own rollback or create final Setup success. A consumed
begin remains reserved/recovery-required until independently reconciled. No automatic
destructive retry, credential clearing or reenrollment is implemented.

## Durable authority and broker integration

`msi_authority.py` reuses Phase 2M claim, session/MFA/policy/device validation and
outcomes. It repeats those checks at actual permit issuance even if an earlier
preflight claim exists. A unique operation/nonce row commits with audit before any
permit bytes are returned. Reissuing a permit, including after a lost reply, is denied.
Failure/recovery/commit observations reuse idempotent outcomes; completion stays
pending. No final success transition or client boolean grants installation authority.

Append-only `installer_msi_permits` is described by draft `a2n2026112301`, following
unchanged `a2m2026112301`. Neither migration was applied. Gate/attestor/signer are
trusted dependencies, not authority conferred by Python interface conformance.
The default gate refuses before database/signer access. No endpoint is mounted.

`MsiAuthorizationChannel.cs` supplies a separate typed native channel handler,
kernel client PID, SYSTEM/session/image checks and existing protected image/journal
helpers. It is not registered with unsigned validation or Wizard IPC. The production
gate remains false. Protected pipe construction, worker transport, real attestor and
authority composition remain missing; the interface alone does not qualify them.
The source compiles in the existing broker library, not as an MSI CustomAction.

## Candidate build and sequence status

`build_native_msi_candidate.py` requires an explicitly approved offline tool manifest:
cl.exe/hash, VC root, Windows SDK root/version, WiX/hash. It writes only a new TEMP
build directory, compiles native sources, checks AMD64/DLL/four exports, freezes an
isolated copy of existing authoring, merges the gate fragment and verifies compiled
action types/order/privacy and embedded DLL hash. It never runs MSI, signs or publishes.
Use the script's `--help`; do not supply credentials. No valid tool manifest exists
here, so this build path did NOT execute. Its build/PE inspection is unqualified until
a real native artifact can be compiled and linked.

The isolated candidate copy schedules major-upgrade removal after InstallExecute;
compiled sequence validation must still prove it lies inside the gate. The existing
LAB authoring/payload remains unchanged, manual LocalService registration and no MSI
start. New fragment authoring adds MsiHiddenProperties as well as HideTarget.

| Path | Current status |
| --- | --- |
| Fresh installation | Native source and durable permit contract; uncompiled/unexecuted |
| Interactive/silent standard uninstall | Intended execute boundary only; NOT SECURED |
| Repair/reinstall/mixed feature removal | Native classification/refusal source; native paths unverified |
| Major upgrade/old-product removal | No qualified identity/legacy transition; blocked |
| New cached candidate | No candidate built or execution evidence |
| Existing cached legacy MSI | Cannot be retrofitted; remains unsupported |
| Service/files/directories/registry cleanup | Expanded sequence checks; no installed proof |
| Rollback/partial failure | Durable observation source; recovery/native rollback unqualified |
| Administrative extraction/other MSI entry paths | Not certified or claimed as managed-install authority |

If an MSI path cannot establish exact transaction/package authority, deny it. The
alternative release strategy requires signed, hash-bound enterprise distribution,
protected broker-only lifecycle and approved application/deployment-control policy;
these are not enabled here and cannot retrofit cached legacy packages or provide
absolute protection against local/offline administrators.

## Qualification and recovery

First supply approved offline MSVC x64/Windows SDK tooling (or a separately reviewed
supported native toolchain) with paths/versions/hashes. Then compile and inspect the
actual DLL/MSI. Signing, protected deployment and real native/PG qualification remain
separate gates. No workstation installation is authorized by compilation.

The resumed offline inventory found .NET SDK 10.0.404, WiX 4.0.4 and framework C#
compilers, but no usable native compiler/SDK or DTF wrapper/packager in inspected
installed and cached locations. The WiX archives contain Dtf.Resources only; that
assembly is not a CustomAction wrapper. No tool installation/download is authorized.

For the existing C++ project, the concrete qualification baseline to provide is
Visual Studio 2022 Build Tools 17.14, MSVC v143 14.44 x64, and Windows SDK
10.0.26100.0 with headers, x64 import libraries and UCRT. This names a review/build
target, not a claim it is the only theoretically compatible version or is qualified.
The build now names missing compiler/linker, C++/SDK headers and static/import
libraries before output creation. Approval/hash pins remain independently required.

The managed alternative needs matching WiX 4.0.4 DTF components:
WixToolset.Dtf.MakeSfxCA.exe, x64 SfxCA.dll and WixToolset.Dtf.WindowsInstaller.dll,
plus the reviewed CLR/configuration/dependency closure. None was located. A bare C#
DLL is not substituted. Native AOT also lacks the installed SDK's matching 10.0.15
ILCompiler/native runtime packs and still requires the Windows native linker/SDK.
No publish/restore was attempted to acquire them. See the official
[DTF packaging instructions](https://docs.firegiant.com/wix/tools/dtf/) and
[Native AOT prerequisites](https://learn.microsoft.com/en-us/dotnet/core/deploying/native-aot/).

The separate guarded PostgreSQL suite now includes native permit contention and
append-only checks. No PG instance was approved/contacted: trigger behavior, locking,
rollback, crash durability and schema ancestry remain NOT VERIFIED. Memory tests
and offline DDL rendering establish source contracts only.

Do not ship a blocking installer until the Phase 2M independently authorized enterprise
recovery procedure/tool is qualified. On outage retain claim/journal/package evidence,
stop new mutations and escalate to named enterprise security/endpoint owners for a
device/package/time-bound recovery decision. No reusable bypass password, MSI-property
unlock, TLS exception or automatic identity reset is supplied. Snapshot restoration
does not restore consumed server authorization.

API semantics follow Microsoft's [DLL CustomAction contract](https://learn.microsoft.com/en-us/windows/win32/msi/dynamic-link-libraries),
[deferred context restrictions](https://learn.microsoft.com/en-us/windows/desktop/msi/obtaining-context-information-for-deferred-execution-custom-actions)
and [logging protection requirements](https://learn.microsoft.com/en-us/windows/win32/msi/custom-action-security).
**Agent V1 operational readiness: NO. Stop after Phase 2N.**
