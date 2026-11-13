# Windows DPAPI Credential Store Design

## Overview

The LingaaSys360 Agent uses Windows DPAPI (Data Protection API) for credential protection on Windows hosts. This document describes the design, security implications, and deployment considerations.

## Machine Scope (`MACHINE_SCOPE = 0x4`)

**File:** `apps/agent/src/lingaasys_agent/credentials.py:47-50`

```python
class WindowsDpapiCredentialStore(CredentialStore):
    # Machine scope lets an administrator enroll the device and LocalService
    # use the credential later. Restrictive ProgramData ACLs remain mandatory.
    MACHINE_SCOPE = 0x4
```

### Rationale

1. **Administrator enrollment**: The device is enrolled by an administrator (interactive user), but the Windows service runs as `NT AUTHORITY\LocalService`.
2. **Service access**: The `LocalService` account must be able to decrypt the credential at service startup without interactive logon.
3. **Machine scope (`CRYPTPROTECT_LOCAL_MACHINE`)** allows any process running on the machine with appropriate file ACLs to decrypt the blob.

### Security Implications

| Risk                                  | Description                                                                                                            | Mitigation                                                                                                                               |
| ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| **Any local admin can decrypt**       | Machine-scoped DPAPI blobs can be decrypted by any process running with administrative privileges on the same machine. | Restrictive ACLs on `C:\ProgramData\LingaaSys360\Agent\state\device.credential.dpapi` (default: Administrators + SYSTEM + LocalService). |
| **Credential theft via local access** | An attacker with local admin access can extract the credential.                                                        | This is inherent to machine-scope DPAPI. Physical/local admin access = full compromise.                                                  |
| **No user isolation**                 | Unlike user-scope DPAPI, machine scope doesn't isolate between users.                                                  | By design: service runs as LocalService, enrollment by admin.                                                                            |

### File ACLs (Default)

The credential file is stored at: `%ProgramData%\LingaaSys360\Agent\state\device.credential.dpapi`

Do not assume safe permissions are inherited from ProgramData, and do not rely
on Python `chmod` for Windows ACL protection. The V1 WiX source creates protected
state/log folders granting SYSTEM and Administrators full control and LocalService
modify (`0x1301bf`) rights. Users/Everyone receive no access. Modify permits
atomic file replacement and log rotation but does not permit DACL/owner changes.
Service startup checks the directories and existing state/credential files,
refusing unknown principals or missing rights. See `windows-agent-v1-readiness.md`.
These declarations still require real MSI and cross-account Windows VM testing.
Any local account that obtains a machine-scope blob can potentially decrypt it;
the file ACL is therefore a required part of the security boundary.

## Alternatives Considered

| Alternative                                | Pros                                              | Cons                                                           | Decision                                     |
| ------------------------------------------ | ------------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------- |
| **User-scope DPAPI** (`MACHINE_SCOPE = 0`) | Better isolation; only enrolling user can decrypt | `LocalService` cannot decrypt without loading user profile     | Rejected: service must run unattended        |
| **Windows Credential Manager**             | Designed for service credentials                  | Requires interactive logon to create; complex for LocalService | Rejected: not suitable for automated service |
| **Custom encryption with key in TPM**      | Hardware-bound, non-exportable                    | Complex deployment; TPM not guaranteed on all devices          | Deferred: future enhancement                 |
| **Per-service SID isolation**              | Each service gets unique SID                      | Requires SCM configuration; not portable across OS versions    | Deferred: future enhancement                 |
| **Certificate-based auth (mTLS)**          | No shared secrets; revocable                      | Requires PKI infrastructure; cert enrollment complexity        | Deferred: Batch 3B                           |

## Credential Lifecycle

1. **Enrollment**: Administrator runs `lingaasys360-agent --server-url https://<authorized-lab-api>/api/v1 enroll` and supplies the authorization in the hidden prompt. Do not put tokens on the command line.
   - Agent generates `device_uid`, sends enrollment request with token.
   - Server returns per-device `agent_credential` (cryptographically random).
   - Agent stores credential via `WindowsDpapiCredentialStore.save_device_credential()` → DPAPI machine-scope blob.

2. **Service Startup**: Windows Service (`LocalService`) starts.
   - Loads state from `%ProgramData%\LingaaSys360\Agent\state\state.json`.
   - Calls `WindowsDpapiCredentialStore.load_device_credential()` → DPAPI unprotect.
   - Uses credential for heartbeat `Authorization: LingaaSys360-Agent <credential>`.

3. **Credential Rotation**: The backend supports administrator-authorized replacement enrollment.
   - Server issues new enrollment token with `replacement_device_id`.
   - Agent consumes token, receives new credential.
   - Old credential revoked on server; new credential stored via DPAPI.
   - The current foreground client's already-enrolled guard does not yet expose
     a deliberate replacement workflow. This remains a V1 blocker; do not delete
     state/credentials or reset device identity to work around it.

4. **Credential Revocation**: Administrator revokes credential via API.
   - Server clears `agent_credential_hash` on device record.
   - Next heartbeat fails with 401. Foreground retries stop; service mode retains
     identity and waits until a different credential is provided through an
     explicitly authorized recovery workflow.

DPAPI calls use `CRYPTPROTECT_UI_FORBIDDEN`, preventing interactive prompts in
service context. Corrupt/undecryptable files produce fixed diagnostics and bounded
waits; there is no plaintext fallback. Copying the blob to another computer is
not a supported recovery operation. Same-account native round trips have passed;
LocalService interoperability still requires VM evidence.

## Deployment Checklist

- [ ] Verify `%ProgramData%\LingaaSys360\Agent\state\` ACLs after installation
- [ ] Confirm `LocalService` can read the credential file
- [ ] Test service startup after reboot (credential loads correctly)
- [ ] Test credential rotation workflow
- [ ] Document incident response for credential compromise

## Future Improvements

1. **Explicit ACL configuration in installer** (WiX) - ensure `LocalService` read, `Users` no access
2. **Per-service SID** - configure service with `SERVICE_SID_TYPE_UNRESTRICTED` for additional isolation
3. **TPM-backed key** - use `CryptProtectData` with `CRYPTPROTECT_AUDIT` and TPM key attestation
4. **mTLS migration** - move to certificate-based device identity with short-lived certs
