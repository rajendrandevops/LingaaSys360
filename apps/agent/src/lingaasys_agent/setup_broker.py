"""Local validation broker; no install, SCM, state access or enrollment dispatch."""

import argparse
import ctypes
import json
import re
import struct
import sys

from .setup_enrollment import APPROVED_API, validate_authorization
from .setup_execution import PreparationSession, decode_frame

MAX_FRAME = 4096


def validate_request(request):
    allowed = {"protocol", "operation", "api_base", "authorization", "request_id"}
    if not isinstance(request, dict) or set(request) != allowed:
        raise ValueError("SETUP_PROTOCOL_REJECTED")
    if type(request["protocol"]) is not int or request["protocol"] != 1:
        raise ValueError("SETUP_PROTOCOL_REJECTED")
    if request["operation"] != "validate" or request["api_base"] != APPROVED_API:
        raise ValueError("SETUP_OPERATION_BLOCKED")
    if not isinstance(request["request_id"], str) or not re.fullmatch(
        r"[0-9a-f]{32}", request["request_id"]
    ):
        raise ValueError("SETUP_PROTOCOL_REJECTED")
    value = request["authorization"]
    if not validate_authorization(value) or not value.startswith("SYNTHETIC_"):
        raise ValueError("SETUP_PREVIEW_SYNTHETIC_ONLY")
    return {
        "protocol": 1,
        "code": "LAB_HANDOFF_VALIDATED",
        "request_id": request["request_id"],
        "installation_succeeded": False,
        "enrollment_performed": False,
    }


def run_client(pipe_name, parent_pid):
    import win32con
    import win32file
    import win32pipe

    if (
        not re.fullmatch(r"LingaaSys\.Setup\.[0-9a-f]{32}", pipe_name)
        or parent_pid <= 0
    ):
        raise ValueError("SETUP_PEER_REJECTED")
    win32pipe.WaitNamedPipe("\\\\.\\pipe\\" + pipe_name, 10000)
    handle = win32file.CreateFile(
        "\\\\.\\pipe\\" + pipe_name,
        win32con.GENERIC_READ | win32con.GENERIC_WRITE,
        0,
        None,
        win32con.OPEN_EXISTING,
        0,
        None,
    )
    try:
        # Server identity is checked before any credential bytes are read.
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        peer = ctypes.c_ulong()
        kernel.GetNamedPipeServerProcessId.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_ulong),
        ]
        kernel.GetNamedPipeServerProcessId.restype = ctypes.c_int
        if (
            not kernel.GetNamedPipeServerProcessId(int(handle), ctypes.byref(peer))
            or peer.value != parent_pid
        ):
            raise ValueError("SETUP_PEER_REJECTED")

        def read_exact(count):
            result = bytearray()
            while len(result) < count:
                _, chunk = win32file.ReadFile(handle, count - len(result))
                if not chunk:
                    raise ValueError("SETUP_FRAME_REJECTED")
                result.extend(chunk)
            return bytes(result)

        size = struct.unpack("<I", read_exact(4))[0]
        if not 0 < size <= MAX_FRAME:
            raise ValueError("SETUP_FRAME_REJECTED")
        raw = read_exact(size)
        request = decode_frame(raw)
        reply = (
            PreparationSession().dispatch(request)
            if request.get("protocol") == 2
            else validate_request(request)
        )
        del raw, request
        encoded = json.dumps(reply).encode("utf-8")
        win32file.WriteFile(handle, struct.pack("<I", len(encoded)) + encoded)
        # Exactly one request per process/channel; no replay or live operation.
    finally:
        handle.Close()


class BrokerParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("SETUP_ARGUMENTS_REJECTED")


def main():
    parser = BrokerParser(add_help=False)
    parser.add_argument("--pipe", required=True)
    parser.add_argument("--parent-pid", required=True, type=int)
    try:
        args = parser.parse_args()
        run_client(args.pipe, args.parent_pid)
        return 0
    except Exception:  # noqa: BLE001 -- no exception/request/token is allowed on stdout/stderr.
        sys.stderr.write("SETUP_BROKER_REQUEST_REFUSED\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
