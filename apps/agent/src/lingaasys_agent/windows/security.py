"""Fail-closed ACL checks for machine-scope DPAPI service state."""

from pathlib import Path

# SYSTEM/Administrators full control, LocalService modify; no Users/Everyone.
STATE_SDDL = "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;LS)"


def verify_service_directory(path: Path) -> None:
    import win32security

    for ancestor in (path, *path.parents):
        if ancestor.exists() and ancestor.is_junction():
            raise RuntimeError("Agent service directory must not traverse a junction.")
        if ancestor.is_symlink():
            raise RuntimeError(
                "Agent service directory must not traverse a symbolic link."
            )
    descriptor = win32security.GetNamedSecurityInfo(
        str(path),
        win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION,
    )
    acl = descriptor.GetSecurityDescriptorDacl()
    if acl is None or not acl.GetAceCount():
        raise RuntimeError(
            "Agent service directory ACL is missing; repair through the authorized installer."
        )
    allowed = {"S-1-5-18", "S-1-5-32-544", "S-1-5-19"}
    rights = {}
    for index in range(acl.GetAceCount()):
        ace = acl.GetAce(index)
        if (
            ace[0][0] != win32security.ACCESS_ALLOWED_ACE_TYPE
            or win32security.ConvertSidToStringSid(ace[2]) not in allowed
        ):
            raise RuntimeError(
                "Agent service directory ACL is unsafe; repair through the authorized installer."
            )
        # Inherit-only ACEs apply to descendants, not this file/directory.
        # They cannot establish the effective rights required for startup.
        if ace[0][1] & win32security.INHERIT_ONLY_ACE:
            continue
        sid = win32security.ConvertSidToStringSid(ace[2])
        rights[sid] = rights.get(sid, 0) | ace[1]
    for sid, required in (
        ("S-1-5-18", 0x1F01FF),
        ("S-1-5-32-544", 0x1F01FF),
        ("S-1-5-19", 0x1301BF),
    ):
        if rights.get(sid, 0) & required != required:
            raise RuntimeError(
                "Agent service ACL lacks required account rights; repair through the authorized installer."
            )
