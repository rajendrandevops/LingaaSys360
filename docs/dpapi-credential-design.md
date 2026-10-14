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

Default Windows ACLs on `%ProgramData%`:

- `SYSTEM`: Full Control
- `Administrators`: Full Control
- `LocalService`: Read (inherited)
- `Users`: Read (inherited, but file created with restrictive permissions)

**Recommendation**: Explicitly set ACLs during installation:

```powershell
icacls "C:\ProgramData\LingaaSys360\Agent\state\device.credential.dpapi" /inheritance:r
icacls "C:\ProgramData\LingaaSys360\Agent\state\device.credential.dpapi" /grant "SYSTEM:(OI)(CI)F"
icacls "C:\ProgramData\LingaaSys360\Agent\state\device.credential.dpapi" /grant "Administrators:(OI)(CI)F"
icacls "C:\ProgramData\LingaaSys360\Agent\state\device.credential.dpapi" /grant "LocalService:(OI)(CI)R"
```

## Alternatives Considered

| Alternative                                | Pros                                              | Cons                                                           | Decision                                     |
| ------------------------------------------ | ------------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------- |
| **User-scope DPAPI** (`MACHINE_SCOPE = 0`) | Better isolation; only enrolling user can decrypt | `LocalService` cannot decrypt without loading user profile     | Rejected: service must run unattended        |
| **Windows Credential Manager**             | Designed for service credentials                  | Requires interactive logon to create; complex for LocalService | Rejected: not suitable for automated service |
| **Custom encryption with key in TPM**      | Hardware-bound, non-exportable                    | Complex deployment; TPM not guaranteed on all devices          | Deferred: future enhancement                 |
| **Per-service SID isolation**              | Each service gets unique SID                      | Requires SCM configuration; not portable across OS versions    | Deferred: future enhancement                 |
| **Certificate-based auth (mTLS)**          | No shared secrets; revocable                      | Requires PKI infrastructure; cert enrollment complexity        | Deferred: Batch 3B                           |

## Credential Lifecycle

1. **Enrollment**: Administrator runs `lingaasys360-agent enroll --token <token>` (interactive, elevated).
   - Agent generates `device_uid`, sends enrollment request with token.
   - Server returns per-device `agent_credential` (cryptographically random).
   - Agent stores credential via `WindowsDpapiCredentialStore.save_device_credential()` → DPAPI machine-scope blob.

2. **Service Startup**: Windows Service (`LocalService`) starts.
   - Loads state from `%ProgramData%\LingaaSys360\Agent\state\state.json`.
   - Calls `WindowsDpapiCredentialStore.load_device_credential()` → DPAPI unprotect.
   - Uses credential for heartbeat `Authorization: LingaaSys360-Agent <credential>`.

3. **Credential Rotation**: Administrator triggers replacement enrollment.
   - Server issues new enrollment token with `replacement_device_id`.
   - Agent consumes token, receives new credential.
   - Old credential revoked on server; new credential stored via DPAPI.

4. **Credential Revocation**: Administrator revokes credential via API.
   - Server clears `agent_credential_hash` on device record.
   - Next heartbeat fails with 401; agent stops (requires re-enrollment).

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
