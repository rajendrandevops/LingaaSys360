"""Classify actual MSI component actions; NEVER returns execution authority.

The trusted execute-sequence host must query MSI itself, not accept caller
properties such as REMOVE/REINSTALL/UPGRADINGPRODUCTCODE as authorization.
Cached legacy packages still have no custom action. This is not that gate.
"""

from dataclasses import dataclass
from enum import IntEnum


class InstallState(IntEnum):
    UNKNOWN = -1
    ABSENT = 2
    LOCAL = 3
    SOURCE = 4
    DEFAULT = 5


@dataclass(frozen=True)
class ComponentAction:
    installed: InstallState
    action: InstallState

    def __post_init__(self):
        if (
            type(self.installed) is not InstallState
            or type(self.action) is not InstallState
        ):
            raise ValueError("SETUP_COMPONENT_STATE_REJECTED")


@dataclass(frozen=True)
class LifecycleDecision:
    required_contract: str
    execution_allowed: bool = False


def classify_lifecycle(components, *, rollback=False, upgrade=False, repair=False):
    if any(type(flag) is not bool for flag in (rollback, upgrade, repair)):
        raise ValueError("SETUP_LIFECYCLE_CONTEXT_REJECTED")
    if not isinstance(components, tuple) or not 0 < len(components) <= 10000:
        return LifecycleDecision("unknown_fail_closed")
    if any(type(c) is not ComponentAction for c in components):
        return LifecycleDecision("unknown_fail_closed")
    if any(InstallState.UNKNOWN in (c.installed, c.action) for c in components):
        return LifecycleDecision("unknown_fail_closed")
    if rollback:
        return LifecycleDecision("durable_compensation")
    if upgrade:
        return LifecycleDecision("authenticated_upgrade_and_old_product_removal")
    if any(
        c.installed in (InstallState.LOCAL, InstallState.SOURCE)
        and c.action is InstallState.ABSENT
        for c in components
    ):
        return LifecycleDecision("fresh_device_bound_removal")
    if repair or any(
        c.installed in (InstallState.LOCAL, InstallState.SOURCE)
        and c.action in (InstallState.LOCAL, InstallState.SOURCE, InstallState.DEFAULT)
        for c in components
    ):
        return LifecycleDecision("authorized_repair_or_reinstall")
    return LifecycleDecision("trusted_fresh_install")
