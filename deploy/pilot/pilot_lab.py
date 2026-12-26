"""Offline pilot planning and explicitly gated fresh Ubuntu secret provisioning.

No SSH, Docker execution, database connection, migration, collector or signing
activation. The manifest is an operator safety record, not signed authorization.
"""

import argparse
import base64
import ipaddress
import json
import os
import re
import secrets
import socket
from pathlib import Path
from urllib.parse import urlsplit


class LabRefused(ValueError):
    pass


FIELDS = {
    "schema",
    "approved",
    "lab_id",
    "owner",
    "hostname",
    "recovery_id",
    "origin",
    "bind_ip",
    "api_network",
    "root",
    "ram_gib",
    "disk_gb",
    "endpoints",
    "days",
    "schema_target",
}
PROTECTED = ipaddress.ip_network("172.16.48.0/21")


def load(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise LabRefused("LAB_DUPLICATE_FIELD")
            result[key] = value
        return result

    raw = Path(path).read_bytes()
    if len(raw) > 8192:
        raise LabRefused("LAB_MANIFEST_TOO_LARGE")
    try:
        data = json.loads(raw, object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError):
        raise LabRefused("LAB_MANIFEST_INVALID") from None
    validate(data)
    return data


def validate(data, *, execution=False, actual_hostname=None):
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise LabRefused("LAB_FIELDS_REJECTED")
    if (
        type(data["schema"]) is not int
        or data["schema"] != 1
        or type(data["approved"]) is not bool
    ):
        raise LabRefused("LAB_SCHEMA_REJECTED")
    for key in (
        "lab_id",
        "owner",
        "hostname",
        "recovery_id",
        "origin",
        "root",
        "bind_ip",
        "api_network",
    ):
        if (
            not isinstance(data[key], str)
            or not 1 <= len(data[key]) <= 256
            or any(ord(c) < 32 for c in data[key])
        ):
            raise LabRefused("LAB_TEXT_REJECTED")
    if not re.fullmatch(r"[a-z][a-z0-9-]{5,31}", data["lab_id"]):
        raise LabRefused("LAB_ID_REJECTED")
    if data["root"] != "/srv/lingaasys360-pilot/" + data["lab_id"]:
        raise LabRefused("LAB_ROOT_REJECTED")
    try:
        bind = ipaddress.ip_address(data["bind_ip"])
        network = ipaddress.ip_network(data["api_network"])
        origin = urlsplit(data["origin"])
        valid_port = origin.port in (None, 443)
    except ValueError:
        raise LabRefused("LAB_ADDRESS_REJECTED") from None
    private = tuple(
        ipaddress.ip_network(x)
        for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    )
    if bind.version != 4 or not any(bind in x for x in private) or bind in PROTECTED:
        raise LabRefused("LAB_PROTECTED_ADDRESS")
    if (
        network.version != 4
        or not any(network.subnet_of(x) for x in private)
        or network.overlaps(PROTECTED)
        or bind in network
        or network.prefixlen != 24
    ):
        raise LabRefused("LAB_NETWORK_REJECTED")
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.path
        or origin.query
        or origin.fragment
        or not valid_port
    ):
        raise LabRefused("LAB_HTTPS_REQUIRED")
    if not re.fullmatch(r"[a-z0-9.-]+", origin.hostname) or "." not in origin.hostname:
        raise LabRefused("LAB_DNS_REQUIRED")
    try:
        ipaddress.ip_address(origin.hostname)
    except ValueError:
        pass
    else:
        raise LabRefused("LAB_DNS_REQUIRED")
    for key, minimum, maximum in (
        ("ram_gib", 16, 64),
        ("disk_gb", 250, 1000),
        ("endpoints", 1, 10),
        ("days", 1, 31),
    ):
        if type(data[key]) is not int or not minimum <= data[key] <= maximum:
            raise LabRefused("LAB_CAPACITY_REJECTED")
    if data["schema_target"] != "e6b4a92f7c31":
        raise LabRefused("LAB_SCHEMA_NOT_QUALIFIED")
    if execution and (
        not data["approved"]
        or data["owner"] == "NOT_APPROVED"
        or data["recovery_id"] == "NOT_APPROVED"
        or data["hostname"].casefold()
        != (actual_hostname or socket.gethostname()).casefold()
        or origin.hostname.endswith(".invalid")
    ):
        raise LabRefused("LAB_OPERATOR_APPROVAL_REQUIRED")
    return data


def capacity(
    *, endpoints=10, hours=8, interval_seconds=300, image_kib=120, retention_days=7
):
    for value in (endpoints, hours, interval_seconds, image_kib, retention_days):
        if type(value) is not int or value <= 0:
            raise LabRefused("LAB_ESTIMATE_REJECTED")
    if (
        endpoints > 10
        or hours > 24
        or not 60 <= interval_seconds <= 3600
        or image_kib > 1024
        or retention_days > 30
    ):
        raise LabRefused("LAB_ESTIMATE_REJECTED")
    daily = endpoints * ((hours * 3600 + interval_seconds - 1) // interval_seconds)
    return {
        "images_per_day_estimate": daily,
        "retained_gib_estimate": round(
            daily * image_kib * 1024 * retention_days / 2**30, 3
        ),
        "capture_enabled": False,
    }


def secret_material():
    """Fresh lab database/app values only; never print or persist here."""
    values = {
        key: secrets.token_urlsafe(48).encode()
        for key in (
            "postgres_admin_password",
            "db_runtime_password",
            "db_migrator_password",
            "qualification_password",
        )
    }
    values["app_encryption_key"] = base64.urlsafe_b64encode(secrets.token_bytes(32))
    values["smtp_password"] = b""  # Delivery remains disabled.
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    values["lab_receipt_private.pem"] = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    values["lab_receipt_public.pem"] = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return values


def provision(data):
    validate(data, execution=True)
    if os.name != "posix" or os.geteuid() != 0:
        raise LabRefused("LAB_FRESH_UBUNTU_ROOT_REQUIRED")
    root = Path(data["root"])
    # Provision only a fresh named lab child. No chmod/repair/reuse of old state.
    for parent in root.parents:
        if (
            not parent.is_dir()
            or parent.is_symlink()
            or parent.stat().st_uid != 0
            or parent.stat().st_mode & 0o022
        ):
            raise LabRefused("LAB_PARENT_NOT_PROTECTED")
    if root.exists() or root.is_symlink():
        raise LabRefused("LAB_FRESH_ROOT_REQUIRED")
    root.mkdir(mode=0o700)
    for name in (
        "secrets",
        "backups",
        "evidence",
        "agent-artifacts",
        "screenshots-reserved",
    ):
        (root / name).mkdir(mode=0o700)
    os.chown(root / "agent-artifacts", 10001, 10001)
    for name, value in secret_material().items():
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(root / "secrets" / name, flags, 0o600)
        with os.fdopen(fd, "wb") as target:
            # File-backed Compose secrets preserve host ownership. The reviewed
            # API image runs as 10001; Debian PostgreSQL image expects 999.
            # Verify that UID against the pinned lab image before approval.
            owner = (
                999
                if name in {"postgres_admin_password", "qualification_password"}
                else 10001
            )
            os.fchown(target.fileno(), owner, owner)
            target.write(value + b"\n")
            target.flush()
            os.fsync(target.fileno())
    # No CA/private signing key, enrollment grant or broker trust is invented.
    # External protected certificate/signing provisioning is a separate gate.
    return {
        "provisioned": True,
        "tls_provisioned": False,
        "signing_provisioned": False,
        "deployment_executed": False,
    }


def plan(data):
    validate(data)
    return {
        "project": "lingaasys360-pilot-" + data["lab_id"],
        "approved": data["approved"],
        "schema_target": data["schema_target"],
        "installer_postgresql_qualified": False,
        "screenshot_estimate": capacity(endpoints=data["endpoints"]),
        "deployment_executed": False,
        "native_qualification": "NOT_RUN",
        "production_ready": False,
    }


def disk_status(data):
    validate(data, execution=True)
    stats = os.statvfs(data["root"])
    total, available = stats.f_blocks * stats.f_frsize, stats.f_bavail * stats.f_frsize
    reserve = max(total // 4, 25 * 10**9)
    return {
        "total_bytes": total,
        "available_bytes": available,
        "reserve_bytes": reserve,
        "stop_optional_writes": available < reserve,
        "capture_enabled": False,
    }


def validate_env(data, path):
    """Cross-check the file Compose will actually consume; never shell-source it."""
    validate(data)
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, separator, value = line.partition("=")
        if not separator or name in values or not re.fullmatch(r"[A-Z_]+", name):
            raise LabRefused("LAB_ENV_REJECTED")
        values[name] = value
    network = ipaddress.ip_network(data["api_network"])
    expected = {
        "LAB_ID": data["lab_id"],
        "COMPOSE_PROJECT_NAME": "lingaasys360-pilot-" + data["lab_id"],
        "APP_HOST": urlsplit(data["origin"]).hostname,
        "APP_ORIGIN": data["origin"],
        "WEBAUTHN_RP_ID": urlsplit(data["origin"]).hostname,
        "WEBAUTHN_ENABLED": "false",
        "APPROVED_SCHEMA_REVISION": data["schema_target"],
        "POSTGRES_DB": "ls360_pilot_" + data["lab_id"].replace("-", "_"),
        "HTTPS_BIND_IP": data["bind_ip"],
        "API_NETWORK_CIDR": data["api_network"],
        "PROXY_API_IP": str(network[2]),
        "BACKEND_API_IP": str(network[3]),
        "SECRETS_DIR": data["root"] + "/secrets",
        "AGENT_ARTIFACTS_DIR": data["root"] + "/agent-artifacts",
        "SMTP_HOST": "",
        "SMTP_PORT": "587",
        "SMTP_USERNAME": "",
        "SMTP_FROM_EMAIL": "",
        "SMTP_FROM_NAME": "LingaaSys360 Pilot",
        "SMTP_SECURITY_MODE": "starttls",
    }
    images = {"API_IMAGE", "FRONTEND_IMAGE", "PROXY_IMAGE"}
    if set(values) != set(expected) | images or any(
        values[k] != v for k, v in expected.items()
    ):
        raise LabRefused("LAB_ENV_SCOPE_DRIFT")
    for name in images:
        match = re.fullmatch(r"[a-z0-9./:_-]+@sha256:([a-f0-9]{64})", values[name])
        if not match or len(set(match[1])) < 2:
            raise LabRefused("LAB_REVIEWED_IMAGE_REQUIRED")
    return {"environment_binding_valid": True, "deployment_executed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("plan", "provision-secrets", "check-host", "check-env", "disk"),
    )
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--env-file")
    args = parser.parse_args()
    try:
        data = load(args.manifest)
        if args.command == "check-host":
            validate(data, execution=True)
            result = {"host_binding_valid": True, "deployment_executed": False}
        elif args.command == "check-env":
            validate(data, execution=True)
            result = validate_env(data, args.env_file)
        elif args.command == "disk":
            result = disk_status(data)
        else:
            result = plan(data) if args.command == "plan" else provision(data)
        print(json.dumps(result, sort_keys=True))
    except (LabRefused, OSError, ValueError, TypeError):
        print('{"error":"PILOT_ACTION_REFUSED","deployment_executed":false}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
