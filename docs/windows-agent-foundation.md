# Windows Agent foundation (Batch 3A/3B)

This is a lab foundation, not a validated Windows release. No endpoint activity,
screenshots, application usage, URLs, or employee identity are collected.

```text
Super Admin → short-lived enrollment authorization → Windows Agent
     Agent → HTTPS enrollment → stable device UUID + device credential
     Agent → authenticated heartbeat → Device + heartbeat history
     Devices UI ← department-scoped API ← live persisted device records
```

## Contract and security

- The Agent uses the existing one-time enrollment API. It retains its generated
  `device_uid` locally, while the server issues a stable `device_id` and device
  credential. An enrolled restart does not create a device. A lost credential
  needs a Super Admin-issued replacement authorization bound to the existing
  device. Revocation preserves the device and assignment history.
- HTTPS certificate and hostname verification are mandatory. Authenticated
  requests reject every redirect, including same-origin redirects. Plain HTTP
  requires an explicit development flag and an exact loopback hostname; that
  choice is persisted for the local lab service. Do not use the loopback option
  for an endpoint reachable from another machine.
- Heartbeats include hostname, OS and version, architecture, Agent version,
  local IPv4/IPv6 addresses, inventory status, and safe diagnostic codes. The
  server records the observed source IP separately. A heartbeat means contact,
  not necessarily healthy operation. Historical heartbeats without explicit
  health metadata are reported as `unknown`.
- Connectivity is derived from server receipt times; it is distinct from
  Agent health. No offline activity queue is needed for this heartbeat-only
  protocol. Transient failures use bounded exponential backoff with jitter.
  A rejected credential is not retried until a different credential is present.
- The existing department-scope rules continue to govern assigned devices.
  Unassigned device inventory and credential management are restricted to
  Super Admins. Employee assignment remains a separate action.
- No database migration is required: the existing device, enrollment, and
  heartbeat fields hold this contract. The primary database was not modified
  for this batch.

## Windows lab procedure (pending real Windows validation)

Use an authorized disposable Windows 11 VM, a development API with test data,
and a certificate trusted by that VM. Build the executable and MSI on Windows
using `apps/agent/packaging/windows/README.md`. Do not bundle enrollment
tokens, credentials, certificates' private keys, or application `.env` files.

1. Install the MSI as an administrator and verify the automatic
   `LingaaSys360Agent` service is installed under LocalService. Before
   enrollment, verify that the ProgramData Agent **state directory and all
   files** permit only SYSTEM, Administrators, and LocalService. Restrictive
   ACLs and the machine-scope DPAPI credential must be validated on Windows;
   this repository's Linux tests cannot establish that protection.
2. In Agent Management, create a short-lived enrollment authorization for
   the lab device. On the Windows VM, run the installed executable with
   `--server-url https://<lab-api>/api/v1 enroll`; supply the token through its
   hidden prompt. Avoid the `--token` command-line argument because process
   listings can reveal it. Do not paste it into logs or scripts.
3. Start the service. In Devices → Unassigned, confirm exactly one device ID,
   hostname, local addresses, server-observed address, OS/Agent versions,
   last contact, connectivity, and explicit health/diagnostics. Do not assign
   it to a real employee during lab verification.
4. Restart the service and VM. Disconnect/reconnect the network, change the
   VM's DHCP address, and test a VPN/second adapter if available. Confirm one
   stable device ID, updated address inventory, and bounded reconnect traffic.
   Revoke the credential and confirm the server rejects further heartbeats.
   For recovery, issue a replacement authorization bound to the device ID;
   enroll again on that same VM and confirm history/assignments are retained.
5. Use the normal Windows Apps uninstall (or `msiexec /x` with the MSI product
   identity) to stop and remove the service. Review and remove lab state only
   after recording the device ID and confirming recovery is unnecessary.

The MSI, service account, ACLs, DPAPI interoperability, automatic startup,
uninstall, and reboot/network transitions remain **blocked** until this
procedure is executed on a real Windows 11 lab host. Do not distribute the
installer as production-ready before those checks pass and it is signed.
