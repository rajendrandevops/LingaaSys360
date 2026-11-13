"""Offline recovery evidence contract: no files, config, DB or commands are accessed.

Callers supply migration source text and observations. The reviewed chain is a
policy pin, never an observation of a restored database. This validator cannot
authenticate supplied evidence or qualify a real-data recovery procedure.
"""

import ast
import re
from collections.abc import Mapping

REVIEWED_CHAIN = (
    "d1192f926481",
    "7c4f8d9a21b3",
    "a831e2d64f09",
    "b62c1f0e947a",
    "f1c4d9e7a201",
    "3e71c9d2a6b4",
    "c82b4e916fa0",
    "e53a7f4b2c19",
    "9a4e2c7d1b60",
    "4b7e91a0c2d3",
    "c7f31a9b2e60",
    "e6b4a92f7c31",
)
SCOPE = "synthetic_windows_fixture"
CHECKS = (
    "fixture_identity_verified",
    "fingerprints_match",
    "encrypted_media_matches",
    "decrypted_media_matches",
    "restored_constraint_rejected",
    "source_unchanged",
)
EVIDENCE_FIELDS = frozenset(
    (
        *CHECKS,
        "scope",
        "source_revisions",
        "restored_revisions",
        "source_after_revisions",
        "dump_exit_code",
        "restore_exit_code",
        "archive_sha256",
        "archive_size",
    )
)


class RecoveryContractError(ValueError):
    """Fixed diagnostics must never include connection details or evidence values."""


def parse_migration_graph(sources):
    """Read literal metadata from source strings without executing any migration."""
    if not isinstance(sources, (tuple, list)) or not sources:
        raise RecoveryContractError("Migration source evidence is missing")
    graph = {}
    for source in sources:
        try:
            if not isinstance(source, str):
                raise TypeError()
            tree = ast.parse(source)
            metadata = {}
            for node in tree.body:
                targets = (
                    node.targets
                    if isinstance(node, ast.Assign)
                    else [node.target]
                    if isinstance(node, ast.AnnAssign)
                    else []
                )
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in {
                        "revision",
                        "down_revision",
                        "branch_labels",
                        "depends_on",
                    }:
                        if target.id in metadata or len(targets) != 1:
                            raise ValueError()
                        metadata[target.id] = ast.literal_eval(node.value)
            if not {"revision", "down_revision"}.issubset(metadata):
                raise ValueError()
            if (
                metadata.get("branch_labels") is not None
                or metadata.get("depends_on") is not None
            ):
                raise ValueError()
            revision = metadata["revision"]
            if not isinstance(revision, str) or revision in graph:
                raise ValueError()
            graph[revision] = metadata["down_revision"]
        except (SyntaxError, ValueError, TypeError, RecursionError):
            raise RecoveryContractError(
                "Migration metadata is missing, ambiguous or unsupported"
            ) from None
    validate_repository_graph(graph)
    return graph


def validate_repository_graph(graph):
    """Reject branching, missing links, unknown heads or drift from reviewed ancestry."""
    expected = {
        revision: REVIEWED_CHAIN[index - 1] if index else None
        for index, revision in enumerate(REVIEWED_CHAIN)
    }
    if not isinstance(graph, Mapping) or dict(graph) != expected:
        raise RecoveryContractError("Repository migration graph requires review")
    return REVIEWED_CHAIN[-1]


def validate_observed_revision(graph, revisions):
    reviewed_head = validate_repository_graph(graph)
    if (
        not isinstance(revisions, (tuple, list))
        or len(revisions) != 1
        or type(revisions[0]) is not str
        or revisions[0] != reviewed_head
    ):
        raise RecoveryContractError(
            "Observed schema revision is missing, multiple or unsupported"
        )
    return revisions[0]


def validate_recovery_evidence(graph, evidence):
    """Validate complete caller observations; return contract metadata, not native success.

    Native tool completion, content/media/constraint comparisons and unchanged
    source observations are mandatory. Matching revision strings alone cannot
    satisfy this contract. Unit-test supplied observations remain simulated.
    """
    validate_repository_graph(graph)
    if not isinstance(evidence, Mapping) or set(evidence) != EVIDENCE_FIELDS:
        raise RecoveryContractError(
            "Recovery verification evidence is incomplete or unsupported"
        )
    if evidence["scope"] != SCOPE:
        raise RecoveryContractError(
            "Only synthetic Windows fixture evidence is supported"
        )
    source = validate_observed_revision(graph, evidence["source_revisions"])
    restored = validate_observed_revision(graph, evidence["restored_revisions"])
    after = validate_observed_revision(graph, evidence["source_after_revisions"])
    if source != restored or source != after:
        raise RecoveryContractError("Observed recovery revisions differ")
    for name in ("dump_exit_code", "restore_exit_code"):
        if type(evidence[name]) is not int or evidence[name] != 0:
            raise RecoveryContractError(
                "Native fixture tool completion is unverified or failed"
            )
    if any(evidence[name] is not True for name in CHECKS):
        raise RecoveryContractError(
            "Recovery content, integrity or isolation checks are unverified or failed"
        )
    if (
        type(evidence["archive_size"]) is not int
        or evidence["archive_size"] <= 0
        or not isinstance(evidence["archive_sha256"], str)
        or re.fullmatch(r"[0-9a-f]{64}", evidence["archive_sha256"]) is None
    ):
        raise RecoveryContractError("Archive integrity evidence is missing or invalid")
    return {
        "verification_scope": SCOPE,
        "revision_contract": "validated",
        "reviewed_repository_head": validate_repository_graph(graph),
        "schema_revision": source,
        "source_schema_revision": source,
        "restored_schema_revision": restored,
        "source_after_schema_revision": after,
        "archive_sha256": evidence["archive_sha256"],
        "archive_size": evidence["archive_size"],
        "production_recovery_qualified": False,
    }
