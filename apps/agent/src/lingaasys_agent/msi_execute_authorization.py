"""Execute-gate contract/static table verification, not a native MSI CA export.

The non-shipping WiX fragment requires a qualified DLL; no production authoring
or cached MSI is changed. A deferred host must verify these compiled sequences
and actual native component states, not infer authority from MSI UI properties.
"""

from .msi_lifecycle import classify_lifecycle

MUTATIONS = frozenset(
    {
        "ProcessComponents",
        "StopServices",
        "DeleteServices",
        "RemoveFiles",
        "InstallFiles",
        "InstallServices",
        "StartServices",
        "RemoveExistingProducts",
        "RemoveFolders",
        "CreateFolders",
        "WriteRegistryValues",
        "RemoveRegistryValues",
        "RemoveShortcuts",
        "CreateShortcuts",
        "RemoveIniValues",
        "WriteIniValues",
        "RemoveEnvironmentStrings",
        "WriteEnvironmentStrings",
        "RegisterProduct",
        "PublishProduct",
        "PublishFeatures",
        "UnpublishFeatures",
        "PublishComponents",
        "UnpublishComponents",
        "SelfRegModules",
        "SelfUnregModules",
        "RegisterTypeLibraries",
        "UnregisterTypeLibraries",
        "MsiPublishAssemblies",
        "MsiUnpublishAssemblies",
        "InstallODBC",
        "RemoveODBC",
        "MoveFiles",
        "DuplicateFiles",
        "RemoveDuplicateFiles",
        "PatchFiles",
        "InstallExecute",
        "InstallExecuteAgain",
    }
)
CONTRACT_KINDS = {
    "trusted_fresh_install": "install",
    "fresh_device_bound_removal": "remove",
    "authorized_repair_or_reinstall": "repair",
    "authenticated_upgrade_and_old_product_removal": "upgrade",
}


def validate_execute_sequence(rows, actions, *, targets=None):
    """Validate extracted MSI table data; NEVER a launch or server authority."""
    if not isinstance(rows, list) or not rows or len(rows) > 10000:
        raise ValueError("MSI_SEQUENCE_REJECTED")
    table = {}
    for name, condition, sequence in rows:
        if name in table or type(sequence) is not int:
            raise ValueError("MSI_SEQUENCE_REJECTED")
        table[name] = (condition, sequence)
    required = {
        "ManagedLifecyclePrepare": 1,
        "ManagedLifecycleBegin": 3073,
        "ManagedLifecycleRecovery": 3329,
        "ManagedLifecycleOutcome": 3585,
    }
    if targets is not None:
        entrypoints = {
            "ManagedLifecyclePrepare": "PrepareManagedLifecycle",
            "ManagedLifecycleBegin": "BeginManagedLifecycle",
            "ManagedLifecycleRecovery": "RecordManagedRecovery",
            "ManagedLifecycleOutcome": "RecordManagedOutcome",
        }
        if set(targets) != set(entrypoints) or any(
            targets[name] != ("QualifiedLifecycleCa", entry)
            for name, entry in entrypoints.items()
        ):
            raise ValueError("MSI_NATIVE_ENTRYPOINT_REJECTED")
    if any(name in table for name in ("DisableRollback", "ForceReboot")):
        raise ValueError("MSI_UNQUALIFIED_RECOVERY_PATH")
    # Type 1 DLL + no impersonation/deferred/rollback/commit bits. Additional
    # HideTarget bit is mandatory on deferred actions, no Continue/Async bits.
    for name, action_type in required.items():
        expected = action_type | (8192 if name != "ManagedLifecyclePrepare" else 0)
        if table.get(name, (None,))[0] != "1" or actions.get(name) != expected:
            raise ValueError("MSI_AUTHORIZATION_ACTION_REJECTED")
    n = lambda name: table[name][1]
    try:
        if (
            not n("ManagedLifecyclePrepare")
            < n("InstallInitialize")
            < n("ManagedLifecycleRecovery")
            < n("ManagedLifecycleBegin")
            < n("ManagedLifecycleOutcome")
            < n("InstallFinalize")
        ):
            raise ValueError("MSI_AUTHORIZATION_ORDER_REJECTED")
        if not any(name in table for name in MUTATIONS):
            raise ValueError("MSI_MUTATION_COVERAGE_UNKNOWN")
        if any(
            n(name) <= n("ManagedLifecycleBegin")
            or n(name) >= n("ManagedLifecycleOutcome")
            for name in MUTATIONS
            if name in table
        ):
            raise ValueError("MSI_MUTATION_OUTSIDE_AUTHORIZATION")
    except KeyError:
        raise ValueError("MSI_AUTHORIZATION_ORDER_REJECTED") from None
    return {"static_sequence_valid": True, "execution_allowed": False}


class ManagedExecutionBoundary:
    """Host-owned lifecycle binding, not exposed to Wizard/validation IPC."""

    def __init__(self, backend):
        self.backend = backend

    def before_mutation(
        self, components, *, rollback=False, upgrade=False, repair=False
    ):
        decision = classify_lifecycle(
            components, rollback=rollback, upgrade=upgrade, repair=repair
        )
        if CONTRACT_KINDS.get(decision.required_contract) != self.backend.binding.kind:
            raise RuntimeError("MSI_SCOPE_REJECTED")
        # No native adapter calls this yet. An acknowledgement may persist a
        # claim but is not a signed execution capability, so do not consume it.
        raise RuntimeError("MSI_QUALIFIED_EXECUTE_HOST_REQUIRED")
