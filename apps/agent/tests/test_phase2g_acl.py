"""Actual Windows ACL descriptors with a fake filesystem descriptor lookup."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows ACL parser")


@pytest.mark.parametrize("principal", ["SY", "BA", "LS"])
def test_inherit_only_permissions_do_not_satisfy_current_object_rights(
    tmp_path, monkeypatch, principal
):
    import win32security
    from lingaasys_agent.windows.security import verify_service_directory

    entries = []
    for sid, rights in (("SY", "FA"), ("BA", "FA"), ("LS", "0x1301bf")):
        flags = "OICIIO" if sid == principal else "OICI"
        entries.append(f"(A;{flags};{rights};;;{sid})")
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "D:P" + "".join(entries), 1
    )
    monkeypatch.setattr(win32security, "GetNamedSecurityInfo", lambda *args: descriptor)
    with pytest.raises(RuntimeError, match="required account rights"):
        verify_service_directory(tmp_path)
