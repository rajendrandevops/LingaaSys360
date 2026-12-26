"""Offline Phase 2H planning and evidence checks. Never executes Agent operations.

Operator manifests are safety records, not server authorization or signed trust.
No credential/state reads, network, service control, elevation or VM operations.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

STAGES = (
    "installation",
    "registration",
    "localservice_acl",
    "dpapi",
    "heartbeat",
    "unassigned",
    "restart",
    "reboot",
    "network_recovery",
    "duplicate_prevention",
)
HASH = re.compile(r"[0-9a-f]{64}")
SID = re.compile(r"S-1-5-21-(?:[0-9]+-){3}[0-9]+")
PROGRAM = (
    r"C:\Program Files\LingaaSys360\Agent\LingaaSys360Agent-0.1.0-service-2g.1-x64.exe"
)


class LabRefused(ValueError):
    """Fixed local diagnostic only; never echoes operator data."""


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        raise LabRefused("LAB_ARGUMENTS_INVALID")


def keys(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected.split()):
        raise LabRefused("LAB_SCHEMA_INVALID")


def text(value, limit=180):
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and not any(ord(c) < 32 for c in value)
    )


def utc(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
            raise ValueError
        return parsed
    except (ValueError, TypeError, AttributeError):
        raise LabRefused("LAB_TIME_INVALID") from None


def load(path, expected_sha256=None):
    # Bound inputs before parsing; reject duplicate JSON keys and non-finite values.
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise LabRefused("LAB_SCHEMA_INVALID")
            result[k] = v
        return result

    try:
        with Path(path).open("rb") as source:
            raw = source.read(131073)
        if len(raw) > 131072:
            raise LabRefused("LAB_INPUT_TOO_LARGE")
        if (
            expected_sha256 is not None
            and hashlib.sha256(raw).hexdigest() != expected_sha256
        ):
            raise LabRefused("LAB_INPUT_CHANGED")
        return json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(
                LabRefused("LAB_SCHEMA_INVALID")
            ),
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise LabRefused("LAB_INPUT_UNAVAILABLE") from None


def validate_manifest(m):
    keys(
        m,
        "schema lab_id owner approval target protected_hosts protected_networks artifact backend",
    )
    if type(m["schema"]) is not int or m["schema"] != 1:
        raise LabRefused("LAB_SCHEMA_INVALID")
    try:
        UUID(m["lab_id"])
    except (ValueError, TypeError, AttributeError):
        raise LabRefused("LAB_SCHEMA_INVALID") from None
    if not text(m["owner"]):
        raise LabRefused("LAB_SCHEMA_INVALID")
    keys(m["approval"], "approved reference issued_utc expires_utc")
    a = m["approval"]
    if type(a["approved"]) is not bool or not all(
        isinstance(a[k], str) for k in ("reference", "issued_utc", "expires_utc")
    ):
        raise LabRefused("LAB_SCHEMA_INVALID")
    keys(
        m["target"],
        "hostname machine_fingerprint operator_sid vm_or_machine_id recovery_id",
    )
    if not all(text(v) for v in m["target"].values()):
        raise LabRefused("LAB_SCHEMA_INVALID")
    if not HASH.fullmatch(m["target"]["machine_fingerprint"]) or not SID.fullmatch(
        m["target"]["operator_sid"]
    ):
        raise LabRefused("LAB_SCHEMA_INVALID")
    if (
        not isinstance(m["protected_hosts"], list)
        or not 1 <= len(m["protected_hosts"]) <= 32
        or not all(
            isinstance(v, str) and HASH.fullmatch(v) for v in m["protected_hosts"]
        )
        or not isinstance(m["protected_networks"], list)
        or not 1 <= len(m["protected_networks"]) <= 32
    ):
        raise LabRefused("LAB_SCHEMA_INVALID")
    keys(m["artifact"], "path sha256 unsigned_lab_exception_reference")
    if (
        m["artifact"]["path"] != PROGRAM
        or not isinstance(m["artifact"]["sha256"], str)
        or not HASH.fullmatch(m["artifact"]["sha256"])
        or not isinstance(m["artifact"]["unsigned_lab_exception_reference"], str)
    ):
        raise LabRefused("LAB_ARTIFACT_INVALID")
    keys(
        m["backend"],
        "api_base_url network_cidr instance_id postgres_system_identifier synthetic_only isolation_approved tls_qualified",
    )
    b = m["backend"]
    if not text(b["api_base_url"], 250) or "\\" in b["api_base_url"]:
        raise LabRefused("LAB_BACKEND_ISOLATION_INVALID")
    if not all(
        type(b[k]) is bool
        for k in ("synthetic_only", "isolation_approved", "tls_qualified")
    ):
        raise LabRefused("LAB_SCHEMA_INVALID")
    try:
        UUID(b["instance_id"])
        net = ipaddress.ip_network(b["network_cidr"], strict=True)
        reserved = [
            ipaddress.ip_network(v, strict=True) for v in m["protected_networks"]
        ]
        rfc1918 = [
            ipaddress.ip_network(v)
            for v in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ]
        if (
            net.version != 4
            or net.prefixlen < 24
            or not any(net.subnet_of(v) for v in rfc1918)
        ):
            raise ValueError
        if any(net.overlaps(v) for v in reserved):
            raise ValueError
        u = urlsplit(b["api_base_url"])
        ip = ipaddress.ip_address(u.hostname)
        if (
            u.scheme != "https"
            or u.username is not None
            or u.password is not None
            or u.query
            or u.fragment
            or u.path != "/api/v1"
            or u.port not in (None, 443)
            or ip not in net
            or ip in (net.network_address, net.broadcast_address)
        ):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise LabRefused("LAB_BACKEND_ISOLATION_INVALID") from None
    if not isinstance(b["postgres_system_identifier"], str) or not re.fullmatch(
        r"[0-9]{1,20}", b["postgres_system_identifier"]
    ):
        raise LabRefused("LAB_SCHEMA_INVALID")
    return m


def blockers(m, now=None):
    validate_manifest(m)
    now = now or datetime.now(UTC)
    a, t, b = m["approval"], m["target"], m["backend"]
    missing = []
    if (
        not a["approved"]
        or not text(a["reference"])
        or m["owner"].startswith("REPLACE")
    ):
        missing.append("LAB_OPERATOR_APPROVAL_REQUIRED")
    try:
        issued, expires = utc(a["issued_utc"]), utc(a["expires_utc"])
        if not issued <= now < expires or not timedelta(
            0
        ) < expires - issued <= timedelta(hours=24):
            missing.append("LAB_APPROVAL_EXPIRED_OR_INVALID")
    except LabRefused:
        missing.append("LAB_APPROVAL_EXPIRED_OR_INVALID")
    if (
        t["machine_fingerprint"] in m["protected_hosts"]
        or t["machine_fingerprint"] == "0" * 64
    ):
        missing.append("LAB_TARGET_NOT_DISPOSABLE")
    if any(v.startswith("REPLACE") for v in t.values()):
        missing.append("LAB_TARGET_RECOVERY_REQUIRED")
    if (
        not b["synthetic_only"]
        or not b["isolation_approved"]
        or not b["tls_qualified"]
        or int(b["postgres_system_identifier"]) == 0
    ):
        missing.append("LAB_BACKEND_QUALIFICATION_REQUIRED")
    if not text(m["artifact"]["unsigned_lab_exception_reference"]):
        missing.append("LAB_EXECUTION_POLICY_REQUIRED")
    return missing


def authorize_collection(m, context, now=None):
    """Safety gate for read-only collection only; no installation authority."""
    missing = blockers(m, now)
    if missing:
        raise LabRefused(missing[0])
    keys(context, "hostname machine_fingerprint operator_sid")
    if not all(text(v) for v in context.values()):
        raise LabRefused("LAB_TARGET_MISMATCH")
    if context["machine_fingerprint"] in m["protected_hosts"]:
        raise LabRefused("LAB_PROTECTED_HOST_REFUSED")
    if any(
        context[k].casefold() != m["target"][k].casefold()
        for k in ("hostname", "machine_fingerprint", "operator_sid")
    ):
        raise LabRefused("LAB_TARGET_MISMATCH")


def plan(m, now=None):
    return {
        "schema": 1,
        "lab_id": validate_manifest(m)["lab_id"],
        "blockers": blockers(m, now),
        "operations_executed": False,
        "production_ready": False,
        "stages": [{"stage": s, "status": "NOT_RUN"} for s in STAGES],
        "note": "Manual lab tests need separate approval; this plan grants no authority.",
    }


def validate_evidence(m, e, now=None):
    """Offline consistency checks. Operator records are not signed native proof."""
    keys(
        e,
        "schema lab_id context artifact_sha256 device_id device_uid records synthetic",
    )
    authorize_collection(m, e["context"], now)
    if (
        type(e["schema"]) is not int
        or e["schema"] != 1
        or type(e["synthetic"]) is not bool
        or e["lab_id"] != m["lab_id"]
    ):
        raise LabRefused("LAB_EVIDENCE_INVALID")
    if e["artifact_sha256"] != m["artifact"]["sha256"] or not text(
        e["device_uid"], 120
    ):
        raise LabRefused("LAB_EVIDENCE_IDENTITY_INVALID")
    try:
        UUID(e["device_id"])
    except (ValueError, AttributeError, TypeError):
        raise LabRefused("LAB_EVIDENCE_IDENTITY_INVALID") from None
    if not isinstance(e["records"], list) or len(e["records"]) != len(STAGES):
        raise LabRefused("LAB_EVIDENCE_INCOMPLETE")
    seen, previous = set(), None
    for item in e["records"]:
        keys(
            item,
            "stage status observed_utc device_id device_uid artifact_sha256 collection_id",
        )
        stage = item["stage"]
        if (
            stage not in STAGES
            or stage in seen
            or item["status"] not in ("PASS", "FAIL", "BLOCKED", "NOT_VERIFIED")
        ):
            raise LabRefused("LAB_EVIDENCE_INVALID")
        if stage != STAGES[len(seen)]:
            raise LabRefused("LAB_EVIDENCE_ORDER_INVALID")
        seen.add(stage)
        observed = utc(item["observed_utc"])
        if (
            previous
            and observed < previous
            or observed > (now or datetime.now(UTC))
            or not utc(m["approval"]["issued_utc"])
            <= observed
            < utc(m["approval"]["expires_utc"])
        ):
            raise LabRefused("LAB_EVIDENCE_TIME_INVALID")
        previous = observed
        if any(item[k] != e[k] for k in ("device_id", "device_uid", "artifact_sha256")):
            raise LabRefused("LAB_EVIDENCE_IDENTITY_INVALID")
        if not text(item["collection_id"], 100):
            raise LabRefused("LAB_EVIDENCE_INVALID")
    return {
        "consistent": True,
        "all_operator_records_pass": all(v["status"] == "PASS" for v in e["records"]),
        "synthetic": e["synthetic"],
        "native_qualification": "NOT_ATTESTED_BY_OFFLINE_VALIDATOR",
        "installation_succeeded": False,
        "production_ready": False,
    }


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument(
        "action", choices=("plan", "authorize-collection", "check-evidence")
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--context", type=Path)
    parser.add_argument("--evidence", type=Path)
    try:
        args = parser.parse_args(argv)
        m = load(args.manifest, args.manifest_sha256)
        if args.action == "plan":
            result = plan(m)
        elif args.action == "authorize-collection":
            authorize_collection(m, load(args.context))
            result = {
                "read_only_collection_permitted": True,
                "installation_authorized": False,
            }
        else:
            result = validate_evidence(m, load(args.evidence))
        print(json.dumps(result, indent=2))
        return 0
    except (LabRefused, TypeError):
        # Fixed diagnostics only: no manifest/URL/path/exception echo.
        print(json.dumps({"code": "LAB_CHECK_REFUSED", "production_ready": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
