# Phase 2H: Windows native qualification lab handoff

21 November 2026. **STOP AT APPROVAL GATE. No native Agent acceptance test has
executed.** This is a lab kit, not an installer or authority to operate this host.
No approved disposable machine currently exists.

## Current host decision

Read-only inventory identifies Dell OptiPlex 3060 / i5-8400T, six logical CPUs,
Windows 11 Pro build 26300, about 7.83 GiB usable RAM and 2.44 GiB free at inspection.
C: has about 157.3 GiB free. Ethernet is up at 100 Mbps on the operational
172.16.48.0/21 network; Wi-Fi is disconnected. That network is excluded from the
proposed lab. Nothing was probed on it.

HypervisorPresent is true; firmware virtualization, VM-monitor extensions and SLAT
report false. This is **not proof of usable host or nested virtualization**.
SMBIOS identifies Dell hardware but cannot conclusively distinguish physical host
from a guest with exposed/passed-through metadata. The hypervisor/platform owner
must resolve that question; no BIOS/feature/hypervisor change is authorized here.

Win32_OptionalFeature reports VirtualMachinePlatform enabled (1); Hyper-V role,
management, hypervisor and services disabled (2). WSL feature reports disabled
despite WslService running; do not repair this discrepancy automatically. Get-VM,
Get-VMSwitch, VBoxManage and vmrun were absent. Standard VMware/VirtualBox paths
were absent. vmcompute is stopped. The Hyper-V inventory namespace was unavailable
or denied; this is **unknown inventory**, not proof of zero guests. No independently
approved remote machine inventory was supplied. No VM disk or Agent state search
was performed.

This host is **not approved or presently qualified** for the lab. Its observed free
RAM is below a 4 GiB guest allocation before host/backend overhead. Free disk alone
does not establish snapshot capacity. Do not install a hypervisor or start existing
services to change the verdict.

## One concrete target specification — proposed, not approved

Choose an independent host or an existing managed hypervisor with spare capacity:

| Item             | Required lab allocation / ownership                                                                                                                                                      |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Guest            | One new Windows 11 Pro/Enterprise x64 guest, supported licensed image/build; independently recorded VM UUID and fresh generalized Windows identity                                       |
| Guest resources  | 4 vCPU, 8 GiB RAM, 100 GiB OS disk plus snapshot reserve; Gen 2/UEFI, Secure Boot and vTPM 2.0                                                                                           |
| Hypervisor host  | Prefer 32 GiB RAM, modern supported VT-x/EPT or AMD-V/NPT CPU with firmware virtualization, SSD with at least 250 GiB free for this lab and recovery; operator validates actual capacity |
| Alternative      | Approved spare Windows 11 physical test PC with full offline reimage/backup recovery; different identity and no employee credentials; simulated reboot recovery alone is insufficient    |
| Owner            | Named lab owner, hypervisor administrator, backend owner and security approver; none supplied yet                                                                                        |
| Recovery         | Hypervisor snapshot/backup ID and tested restore method before Agent placement/enrollment; no snapshot of the enrolled workstation                                                       |
| Windows operator | New lab-local administrator; record SID and SHA-256 of lowercase MachineGuid; neither is the Agent UID                                                                                   |
| Network          | Private guest-only virtual switch or equivalently enforced isolated VLAN; example 192.168.247.0/24, subject to conflict review; no bridge/default/NAT route to operational networks      |
| Backend          | Separate synthetic Linux API/PostgreSQL target on that isolated network, example HTTPS 192.168.247.10:443; no host-published PostgreSQL port                                             |

A separate Hyper-V host with the role already approved is feasible after resource
and identity review. An existing supported VMware/vSphere or VirtualBox host is an
alternative if its owner proves snapshot, vTPM/Secure Boot and networking support.
None was discovered here. Do not disable Hyper-V/VBS to make another platform run.
If this is a nested Windows guest, the outer hypervisor owner must explicitly
support/expose nested virtualization and allocate enough resources, or choose a
different host. No such support is established. Windows 10 would require a separately
reviewed supported servicing/licensing/security baseline; this plan selects Windows 11.

The 8 GiB/4 vCPU/100 GiB allocation is engineering headroom, not Microsoft's minimum.
[Windows 11 VM requirements](https://learn.microsoft.com/en-us/windows/whats-new/windows-11-requirements)
and [Hyper-V hardware requirements](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/host-hardware-requirements)
must be checked on the chosen host. See also
[optional-feature state meanings](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-optionalfeature).

## Synthetic backend requirements

The backend owner must provision a **new** instance/cluster identity, dedicated disk
or volume, unique database and roles, random separate credentials and encryption
key, synthetic administrator/recent-MFA account, API origin and TLS certificate.
Secrets stay in the approved lab secret mechanism; none belongs in the manifest,
argv, shell history, environment handoff, source, evidence or this report. Obtain
grants through the existing hidden Agent prompt. No shared enrollment credential
or Employee ID is required for general Unassigned enrollment.

PostgreSQL must be reachable only by the lab API on its private network. Record
system_identifier, volume/disk IDs, owner, selected exact PG version/image digest,
database name, migration source ancestry and backup/recovery reference in the
backend-owner inventory. Do not point the kit at host port 5432, staging, another
existing cluster or a production subnet. Qualify the required existing e6/f4 schema
contract in this disposable instance; no automatic migration or stamping command
is included. Do not widen WebAuthn guards or enable monitoring collectors.

Use the reviewed API source/lockfiles in a separately provisioned clean runtime.
The current shared Agent build environment is not a remediated API deployment.
Prove HTTPS SAN/expiry/issuing-chain trust under the actual LocalService context;
browser trust alone is insufficient. No HTTP/TLS exception, proxy redirect or
certificate bypass is permitted. The example address is a reservation proposal,
not a reachable/approved endpoint. No lab backend was created in Phase 2H.

## Implemented scripts and safe planning now

- `apps/agent/scripts/native_lab.py`: bounded, strict offline JSON planner,
  target/approval gate and evidence consistency checker. No network or process/
  service/VM API, credentials or Agent state access. Duplicate keys, unknown fields,
  non-finite numbers, wrong target/operator, expired/over-24-hour approvals,
  protected networks/host and changed manifest bytes are refused.
- `apps/agent/packaging/windows/lab/lab-manifest.example.json`: **unapproved** example.
  It excludes the current workstation fingerprint and its operational /21 subnet.
  Change the proposed lab/instance IDs for an actual attempt. Preserve exclusions.
- `Collect-AgentLabEvidence.ps1`: defaults to offline plan. Explicit read-only
  collection is gated on the future guest's actual MachineGuid hash, hostname and
  operator SID before any Agent service/ACL query. Only a new named TEMP child is
  writable; no overwrite or cleanup operation. A hash binds the validated manifest
  bytes to the collector's captured manifest snapshot.

Safe current-host commands, **plan only**:

```powershell
$python = '.\.venv\Scripts\python.exe'
$validator = '.\apps\agent\scripts\native_lab.py'
$manifest = '.\apps\agent\packaging\windows\lab\lab-manifest.example.json'
& $python -B $validator plan --manifest $manifest
```

Expected: ten NOT_RUN stages, nonempty blockers, operations_executed false and
production_ready false. Exit 0 means a valid plan, **not** approval or qualification.
The collector's default mode produces that same offline plan.

After separate target/backend/execution-policy approval, copy the reviewed scripts
and non-secret manifest to the **guest**. Preapprove an existing Python >=3.12 only
for offline checking; the Agent EXE itself does not need Python installed. Pin the
Python/script inputs under the lab's normal trust procedure. Never bypass execution
policy or disable endpoint protection for an unsigned candidate.

Guest-only read-only collection, **NOT RUN here**:

```powershell
$out = Join-Path $env:TEMP ('LingaaSysLabEvidence-' + [guid]::NewGuid().ToString('N'))
& .\Collect-AgentLabEvidence.ps1 -Manifest .\approved-lab.json `
  -Python 'C:\ApprovedLab\Python312\python.exe' `
  -Validator .\native_lab.py -CollectReadOnly -OutputDirectory $out
$LASTEXITCODE
```

Expected exit 0 and LAB_READ_ONLY_COLLECTION_WRITTEN only when target/pins/read
access are correct. Exit 2 is a fixed refusal; stop and review, do not repair/reset
automatically. Refused attempts may leave only their owned TEMP context metadata.
The collector needs already provisioned binary/state/log directories; it does not
create them. It reads descriptor metadata, service registration/PID, OS boot time,
binary hash and Authenticode status. It **never reads state.json, DPAPI files or
logs** and never calls the backend. Raw service command lines and exceptions are
not saved. DPAPI/heartbeat/inventory fields remain NOT_VERIFIED, even if SCM runs.

Manifests and collected JSON are editable operator records, not signed authority,
trusted IPC, complete ACL access evaluation or native proof. The gate prevents
accidental target mixups; it is not a security boundary against administrators.
Binary handle lifetime/TOCTOU and positive signing are not qualified by this kit.

Phase 2H ran 39 new offline tests plus 28 existing installer-readiness tests:
**67 passed**, zero isolation violations. Python plan mode executed and returned
ten NOT_RUN stages. PowerShell parsing/static command checks passed. This host's
effective Restricted execution policy refused even the default plan-only .ps1
invocation; no bypass or policy change was attempted. Collector runtime behavior
on a guest remains NOT VERIFIED and requires its own approved script execution
policy/signature. Do not treat syntax checks as native collector qualification.

## Native acceptance sequence — all NOT RUN

No step below is authorized on the enrolled development machine. Approve **each
mutating category**, execute only on the matched disposable target and collect a
new receipt at every boundary. Stop on the first mismatch/nonzero result. Record
lab ID, UTC time, collector ID, artifact SHA, server device UUID/UID and independent
backend evidence for each result. Hostname/IP is not device authorization.

| Step                    | Controlled guest action after approval                                                                                                                                                                                     | Required result / evidence                                                                                                                                                                                                                                                  |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1 Installation          | Verify new guest/snapshot, absence of pre-existing Agent service/state, artifact hash and approved unsigned-lab exception or signed replacement; provision protected binary/state/log paths through reviewed lab procedure | Exact approved hash/placement, no pre-existing enrollment; record this as **diagnostic EXE placement + CLI service registration**, not MSI/Setup qualification                                                                                                              |
| 2 Registration          | Explicit `& $agent service install`; nonzero may mean partial registration, never auto-remove/retry                                                                                                                        | Query-only receipt: LingaaSys360Agent, own process/noninteractive, exact binary, automatic start, LocalService. Read back recovery with `sc.exe qfailure LingaaSys360Agent` and `sc.exe qfailureflag LingaaSys360Agent`: 60/120/300 sec, reset 3600, non-crash flag enabled |
| 3 LocalService/ACL      | Inspect effective binary/state/log descriptors under approved guest; state/log SDDL must retain SYSTEM/Admin full and LocalService modify, no untrusted writer/reparse path                                                | Actual directory rights/owners and effective account access, not just presence of a SID. No automatic ACL repair. See required SDDL below                                                                                                                                   |
| 4 DPAPI                 | Enroll only new guest via hidden prompt; verify one console heartbeat, then end console loop and explicitly start service                                                                                                  | LocalService reaches protected startup readiness without decrypt/ACL diagnostics. Console decryption alone does not prove cross-account access; never copy/display encrypted blob or plaintext                                                                              |
| 5 Heartbeat             | Observe service PID/account and fresh backend-authenticated heartbeat while no console instance runs                                                                                                                       | Existing same Device.id/device_uid updated; receipt timestamp advances; trusted HTTPS remains enabled. SCM running and log text alone cannot pass this stage                                                                                                                |
| 6 Unassigned            | Authorized synthetic administrator checks lab Inventory and assignment history                                                                                                                                             | One device with the recorded identity, Unassigned/no employee; no duplicate created. Save sanitized metadata only, never bearer headers or grants                                                                                                                           |
| 7 Restart               | Explicit `& $agent service restart` on the guest                                                                                                                                                                           | Orderly stop/start, one PID/loop, same identity and fresh backend receipt; no enrollment reuse or state reset                                                                                                                                                               |
| 8 Reboot                | Reboot only the identified guest using its hypervisor console under separate approval; collector is not an automatic startup task                                                                                          | New guest boot timestamp, automatic LocalService startup, one process, same device and fresh authenticated heartbeat without a terminal                                                                                                                                     |
| 9 Outage/recovery       | Hypervisor owner disconnects only that guest's recorded lab NIC; later restores it. Do not alter host adapter, global firewall or backend/PG                                                                               | Retries show bounded backoff, stop remains responsive, then same-identity fresh backend heartbeat resumes; no duplicate/grant reuse. Record guest NIC ID, outage UTC bounds and restoration                                                                                 |
| 10 Duplicate prevention | While the lab service owns its state, `& $agent run --once`                                                                                                                                                                | Nonzero AGENT_ALREADY_RUNNING; service remains healthy; no second loop or extra identity. Correlate receipts before/after rather than counting legitimate periodic heartbeats as duplicates                                                                                 |

After approved placement, `$agent` is the exact manifest path. For a new synthetic
identity only, the enrollment command is:

```powershell
& $agent --server-url 'https://192.168.247.10/api/v1' enroll
$LASTEXITCODE
```

Use the actual approved manifest URL if it differs; do not silently repair prefixes.
Enter the grant at the masked prompt; never use --token, variables, environment,
MSI properties or transcripts. On timeout/invalid response, stop for server-side
synthetic grant/device review. Preserve local state; do not blindly retry.

Protected state/log directory policy retained by the source:

```text
D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;LS)
```

The lab owner must approve provisioning with these rights and trusted binary
placement before running install. No provisioning/ACL mutation helper was added
to this read-only kit. A fresh path must be attested; do not adapt the procedure
to fix the development workstation. Existing Phase 2A source/service commands are
reused, not replaced. No msiexec, MSI removal, native crash kill or recovery-policy
mutation test is part of this approval scope. Actual MSI/Setup and signed receipt
qualification remain separate blockers.

## Expected evidence and review

Keep each collector directory unchanged, with a checksum manifest, operator scope
and a sanitized backend metadata receipt. Record the ten stage results as PASS,
FAIL, BLOCKED or NOT_VERIFIED. The offline evidence contract requires ordered ten
records with matching lab/device/artifact IDs, collection IDs and UTC times inside
the approval window. Each includes stage, status, observed_utc, device_id,
device_uid, artifact_sha256 and collection_id; the envelope includes schema=1,
lab_id, context (hostname/machine_fingerprint/operator_sid), artifact_sha256,
device_id, device_uid, records and synthetic (true for fabricated harness tests,
false only for an actual reviewed lab run). No tokens, file blobs or raw logs.

```powershell
& $python -B $validator check-evidence --manifest .\approved-lab.json `
  --evidence .\sanitized-stage-records.json
```

Even ten PASS strings only produce a consistency result. The validator always
returns installation_succeeded=false, production_ready=false and
NOT_ATTESTED_BY_OFFLINE_VALIDATOR. Human review must examine original native and
independent backend evidence. This kit neither fabricates a qualified broker nor
supplies the still-missing signed installation-proof channel.
The current checker requires the original approval window still to be valid at
check time; archival review outside it is manual. An expired approval never
authorizes another collection. Preserve the original evidence regardless.

## Snapshot, failure and cleanup boundaries

Before enrollment, record a clean guest snapshot and a matching synthetic backend
baseline. Disable shared clipboard/folders, operational credential forwarding and
automatic bridges. A snapshot may later contain **lab** secrets; restrict it as
lab credential material and never export employee identity into it.

On failure, preserve the guest disk/snapshot/evidence and stop. Do not uninstall,
clear state, regenerate UID, revoke unrelated devices or run a database cleanup.
The backend owner must reconcile consumed grants/device records with snapshot
restoration. Restoring a guest does not roll back server grant consumption. Restore
only the recorded guest/virtual disks and, if separately approved, the matching
**disposable** backend snapshot. Never restore/delete an existing host volume or
staging data. If the backend is retained, keep its lab audit/device history and
obtain a fresh reviewed recovery plan before another enrollment attempt.

Guest disposal/reimage is privileged lab recovery, not proof of secure managed
uninstall. Do not use Apps & Features/sc delete/file deletion as an uninstall test.
Removal authorization and durable MSI enforcement remain unqualified.

## Operator approval checklist — all pending

- Named owner, target/VM UUID, actual hostname/MachineGuid hash/operator SID, fresh
  Windows identity, OS license/build and reviewed resource allocation.
- Clean snapshot/recovery ID, tested restore owner, exclusive guest disks and
  backend storage IDs, retention/disposal and server-state reconciliation plan.
- Private network conflict review, no route to operational /21/staging/host DB,
  no guest shared credentials/folders, and exact guest-NIC outage/reconnect scope.
- Isolated API/PG identity/system ID/schema contract, synthetic accounts/MFA,
  reviewed TLS CA/SAN/service-account trust and secret-management procedure.
- Artifact hash, protected placement/ACL provisioning review, execution-policy
  decision for the unsigned diagnostic, and pinned collector/Python/validator inputs.
- Separate approvals for install/start/restart, reboot and guest NIC outage;
  time-bounded collection approval (at most 24 hours), authorized evidence readers.
- Agreement that Setup/MSI enforcement, signing, durable uninstall and production
  release remain blocked. No collectors or production deployment are included.

Current result: **lab kit prepared; target/backend/operation approvals missing**.
No native acceptance or PostgreSQL transaction result is claimed. Stop here.
