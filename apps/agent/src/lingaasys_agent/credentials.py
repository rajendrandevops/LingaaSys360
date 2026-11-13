from __future__ import annotations

import base64
import ctypes
import os
import platform
from abc import ABC, abstractmethod
from ctypes import wintypes
from pathlib import Path


class CredentialStore(ABC):
    @abstractmethod
    def save_device_credential(self, credential: str) -> None: ...

    @abstractmethod
    def load_device_credential(self) -> str | None: ...

    def clear_device_credential(self) -> None:
        raise NotImplementedError("Credential removal is not supported by this store")


class FileCredentialStore(CredentialStore):
    """Development/test fallback store. Use Windows DPAPI on Windows hosts."""

    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.path = state_dir / "device.credential"

    def save_device_credential(self, credential: str) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(credential, encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.path)

    def load_device_credential(self) -> str | None:
        if not self.path.exists():
            return None
        return self.path.read_text(encoding="utf-8")

    def clear_device_credential(self) -> None:
        self.path.unlink(missing_ok=True)


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


class WindowsDpapiCredentialStore(CredentialStore):
    # Machine scope lets an administrator enroll the device and LocalService
    # use the credential later. Restrictive ProgramData ACLs remain mandatory.
    MACHINE_SCOPE = 0x4
    UI_FORBIDDEN = 0x1

    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.path = state_dir / "device.credential.dpapi"

    def _blob_from_bytes(self, data: bytes) -> DATA_BLOB:
        buffer = ctypes.create_string_buffer(data)
        return DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))

    def _protect(self, value: str) -> bytes:
        data = value.encode("utf-8")
        in_blob = self._blob_from_bytes(data)
        out_blob = DATA_BLOB()
        if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            self.MACHINE_SCOPE | self.UI_FORBIDDEN,
            ctypes.byref(out_blob),
        ):
            raise OSError("Windows DPAPI credential protection failed")
        try:
            protected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return base64.b64encode(protected)
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)

    def _unprotect(self, value: bytes) -> str:
        data = base64.b64decode(value, validate=True)
        in_blob = self._blob_from_bytes(data)
        out_blob = DATA_BLOB()
        if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob), None, None, None, None, self.UI_FORBIDDEN, ctypes.byref(out_blob)
        ):
            raise OSError("Windows DPAPI credential reveal failed")
        try:
            plain = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return plain.decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)

    def save_device_credential(self, credential: str) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(self._protect(credential))
        tmp.replace(self.path)

    def load_device_credential(self) -> str | None:
        if not self.path.exists():
            return None
        with self.path.open("rb") as source:
            protected = source.read(16_385)
        if len(protected) > 16_384:
            raise ValueError("Device credential file exceeds its resource limit")
        return self._unprotect(protected)

    def clear_device_credential(self) -> None:
        self.path.unlink(missing_ok=True)


def default_credential_store(state_dir: Path) -> CredentialStore:
    if platform.system().lower() == "windows":
        return WindowsDpapiCredentialStore(state_dir)
    return FileCredentialStore(state_dir)
