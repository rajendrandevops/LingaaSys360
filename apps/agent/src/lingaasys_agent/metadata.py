from __future__ import annotations

import platform
import socket
from ipaddress import ip_address


def local_ip_inventory() -> tuple[list[str], str]:
    """Enumerate current adapter addresses without collecting MACs or user data."""
    try:
        import psutil

        addresses: set[str] = set()
        for entries in psutil.net_if_addrs().values():
            for entry in entries:
                if entry.family not in {socket.AF_INET, socket.AF_INET6}:
                    continue
                try:
                    address = ip_address(entry.address.split("%", 1)[0])
                except ValueError:
                    continue
                if not (
                    address.is_loopback
                    or address.is_unspecified
                    or address.is_multicast
                ):
                    addresses.add(str(address))
        ordered = sorted(addresses)
        return ordered[:32], "partial" if len(ordered) > 32 else "current"
    except (ImportError, OSError):
        return [], "error"


def collect_metadata(
    *, device_uid: str, agent_version: str, service_status: str = "unknown"
) -> dict[str, object]:
    local_addresses, inventory_status = local_ip_inventory()
    return {
        "device_uid": device_uid,
        "hostname": socket.gethostname(),
        "operating_system": platform.platform(),
        "os_version": platform.version() or None,
        "architecture": platform.machine() or None,
        "agent_version": agent_version,
        "local_ip_addresses": local_addresses,
        "inventory_status": inventory_status,
        "service_status": service_status,
        "policy_sync_status": "not_supported",
        "queue_depth": 0,
        "diagnostic_codes": ["inventory_unavailable"]
        if inventory_status == "error"
        else [],
    }
