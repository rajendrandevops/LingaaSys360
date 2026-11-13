"""Real removal sequencing with synthetic state and fake transport/service only."""

import pytest
from lingaasys_agent.transport import TransportError
from lingaasys_agent.uninstall import complete_authorized_removal
from test_authorized_uninstall import GrantTransport, enrolled_endpoint


def test_offline_removal_never_stops_service_or_clears_identity(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    stops = []

    class Offline:
        def post_json(self, *args, **kwargs):
            raise TransportError("Synthetic offline failure")

    with pytest.raises(TransportError, match="offline"):
        complete_authorized_removal(
            authorization_code="synthetic-one-use-authorization",
            state_store=state,
            credential_store=credentials,
            transport=Offline(),
            remove_service=lambda: stops.append(True),
        )
    assert stops == [] and state.load().enrolled
    assert credentials.load_device_credential() is not None


def test_lost_credential_refuses_before_network_or_service(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    credentials.clear_device_credential()
    transport, stops = GrantTransport(), []
    with pytest.raises(TransportError, match="credential is unavailable"):
        complete_authorized_removal(
            authorization_code="synthetic-one-use-authorization",
            state_store=state,
            credential_store=credentials,
            transport=transport,
            remove_service=lambda: stops.append(True),
        )
    assert transport.calls == [] and stops == [] and state.load().enrolled


def test_partial_local_cleanup_is_not_reported_as_success(tmp_path, monkeypatch):
    state, credentials = enrolled_endpoint(tmp_path)
    events = []

    def fail_clear():
        raise OSError("Synthetic credential cleanup failed")

    monkeypatch.setattr(credentials, "clear_device_credential", fail_clear)
    with pytest.raises(OSError, match="cleanup failed"):
        complete_authorized_removal(
            authorization_code="synthetic-one-use-authorization",
            state_store=state,
            credential_store=credentials,
            transport=GrantTransport(),
            remove_service=lambda: events.append("mock service removed"),
        )
    assert events == ["mock service removed"]
    assert state.load().enrolled and credentials.load_device_credential()
    # No recovery protocol or server completion receipt is implied by an error.
