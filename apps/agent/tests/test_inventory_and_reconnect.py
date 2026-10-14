from __future__ import annotations

import socket
import sys
from types import SimpleNamespace

import pytest
from lingaasys_agent.backoff import retry_delay
from lingaasys_agent.metadata import collect_metadata, local_ip_inventory
from lingaasys_agent.transport import AuthenticationRejected
from test_windows_service_foundation import RuntimeTransport, enrolled_runtime


def test_inventory_handles_multiple_adapters_ipv6_and_duplicate_addresses(monkeypatch):
    adapters = {
        "wifi": [
            SimpleNamespace(family=socket.AF_INET, address="192.0.2.10"),
            SimpleNamespace(family=socket.AF_INET6, address="2001:db8::1%12"),
        ],
        "vpn": [
            SimpleNamespace(family=socket.AF_INET, address="192.0.2.10"),
            SimpleNamespace(family=socket.AF_INET, address="127.0.0.1"),
            SimpleNamespace(family=socket.AF_INET6, address="::"),
        ],
    }
    monkeypatch.setitem(
        sys.modules, "psutil", SimpleNamespace(net_if_addrs=lambda: adapters)
    )
    addresses, status = local_ip_inventory()
    assert addresses == ["192.0.2.10", "2001:db8::1"]
    assert status == "current"


def test_inventory_failure_is_explicit_and_does_not_invent_health(monkeypatch):
    def unavailable():
        raise OSError("adapter lookup failed")

    monkeypatch.setitem(
        sys.modules, "psutil", SimpleNamespace(net_if_addrs=unavailable)
    )
    metadata = collect_metadata(device_uid="device-1", agent_version="test")
    assert metadata["local_ip_addresses"] == []
    assert metadata["inventory_status"] == "error"
    assert metadata["service_status"] == "unknown"
    assert metadata["diagnostic_codes"] == ["inventory_unavailable"]


def test_service_status_is_explicit_only_for_service_heartbeat(tmp_path):
    class CapturingTransport(RuntimeTransport):
        payload = None

        def post_json(self, path, payload, *, credential=None):
            self.payload = payload
            return super().post_json(path, payload, credential=credential)

    transport = CapturingTransport()
    runtime, _sleeps, _messages, _store, _credentials = enrolled_runtime(
        tmp_path, transport
    )
    assert runtime.run_once() is True
    assert transport.payload["service_status"] == "running"


def test_retry_delay_is_bounded_with_jitter():
    assert retry_delay(10, 60, lambda: 0) == 8
    assert retry_delay(10, 60, lambda: 1) == pytest.approx(12)
    assert retry_delay(100, 60, lambda: 1) == 60


def test_rejected_credential_waits_until_rotated(tmp_path):
    transport = RuntimeTransport(failures=[AuthenticationRejected("rejected")])
    runtime, _sleeps, messages, _store, credentials = enrolled_runtime(
        tmp_path, transport
    )
    assert runtime.run_once() is False
    assert runtime.run_once() is False
    assert transport.calls == 1
    assert (
        messages.count("Agent credential rejected; administrator attention required")
        == 1
    )
    credentials.save_device_credential("rotated-device-secret")
    assert runtime.run_once() is True
    assert transport.calls == 2
