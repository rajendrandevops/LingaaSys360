"""Synthetic MSI API states, never UI properties or msiexec."""

import pytest
from lingaasys_agent.msi_lifecycle import (
    ComponentAction,
    classify_lifecycle,
)
from lingaasys_agent.msi_lifecycle import (
    InstallState as S,
)


@pytest.mark.parametrize(
    "source", ["apps_features", "interactive", "silent", "cached", "feature"]
)
def test_all_removal_origins_require_fresh_authority(source):
    result = classify_lifecycle((ComponentAction(S.LOCAL, S.ABSENT),))
    assert source
    assert result.required_contract == "fresh_device_bound_removal"
    assert not result.execution_allowed


@pytest.mark.parametrize(
    "flags,contract",
    [
        ({"rollback": True}, "durable_compensation"),
        ({"upgrade": True}, "authenticated_upgrade_and_old_product_removal"),
        ({"repair": True}, "authorized_repair_or_reinstall"),
        ({}, "authorized_repair_or_reinstall"),
    ],
)
def test_lifecycle_is_not_normal_install(flags, contract):
    result = classify_lifecycle((ComponentAction(S.LOCAL, S.LOCAL),), **flags)
    assert result.required_contract == contract
    assert not result.execution_allowed


def test_partial_component_removal_not_just_remove_all():
    result = classify_lifecycle(
        (ComponentAction(S.LOCAL, S.LOCAL), ComponentAction(S.SOURCE, S.ABSENT))
    )
    assert result.required_contract == "fresh_device_bound_removal"
    assert not result.execution_allowed


@pytest.mark.parametrize(
    "components",
    [(), None, ({"REMOVE": "ALL"},), (ComponentAction(S.UNKNOWN, S.DEFAULT),)],
)
def test_unknown_fails_closed(components):
    result = classify_lifecycle(components)
    assert result.required_contract == "unknown_fail_closed"
    assert not result.execution_allowed


def test_fresh_install_still_requires_trusted_host():
    result = classify_lifecycle((ComponentAction(S.ABSENT, S.LOCAL),))
    assert result.required_contract == "trusted_fresh_install"
    assert not result.execution_allowed


def test_property_strings_are_not_native_states():
    with pytest.raises(ValueError):
        ComponentAction("LOCAL", "ABSENT")
