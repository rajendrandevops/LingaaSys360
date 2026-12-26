"""Engine-free Compose and release preflight. Never prints resolved configuration."""

import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "backend"))
from origin_policy import validate_ip_certificate, validate_origin


def validate(config: dict, release: bool = False) -> list[str]:
    services = config["services"]
    if set(services) != {"db", "backend", "frontend", "proxy", "maintenance"}:
        raise ValueError("Unexpected service set")
    if not services["db"]["image"].startswith("postgres:18."):
        raise ValueError("This volume/migration layout requires PostgreSQL18")
    database = services["db"]
    if database["environment"].get(
        "POSTGRES_HOST_AUTH_METHOD"
    ) != "scram-sha-256" or "password_encryption=scram-sha-256" not in database.get(
        "command", []
    ):
        raise ValueError("Database host authentication/password storage must use SCRAM")
    database_volumes = database.get("volumes", [])
    if (
        len(database_volumes) != 1
        or database_volumes[0].get("type") != "volume"
        or database_volumes[0].get("source") != "postgres_data"
        or database_volumes[0].get("target") != "/var/lib/postgresql"
        or config["volumes"]["postgres_data"].get("external")
    ):
        raise ValueError("Database must use its private PostgreSQL18 named volume")
    for name, service in services.items():
        image = service.get("image", "")
        if not re.fullmatch(r"[^\s@]+:[^\s@:]+@sha256:[0-9a-f]{64}", image):
            raise ValueError(f"{name}: require a version and immutable manifest digest")
        if ":latest@" in image or (release and image.endswith("0" * 64)):
            raise ValueError(
                f"{name}: replace example/unversioned images before release"
            )
        if (
            service.get("build")
            or service.get("privileged")
            or service.get("network_mode")
        ):
            raise ValueError(
                f"{name}: source builds/privileged/host networking are forbidden"
            )
        if name != "proxy" and service.get("ports"):
            raise ValueError(f"{name}: internal service must not publish a host port")
        for key, value in service.get("environment", {}).items():
            if (
                re.search(
                    r"(?:PASSWORD|SECRET_ENCRYPTION_KEY|DATABASE_URL|TOKEN)$", key
                )
                and not key.endswith("_FILE")
                and value
            ):
                raise ValueError(f"{name}: secret values must be file-sourced")
        if name != "db" and (
            not service.get("read_only")
            or service.get("user") != "10001:10001"
            or "ALL" not in service.get("cap_drop", [])
        ):
            raise ValueError(f"{name}: missing non-root/read-only/capability boundary")
    for name in ("backend", "frontend", "proxy", "maintenance"):
        size = "64m" if name in {"backend", "maintenance"} else "32m"
        if services[name].get("tmpfs") != [
            f"/tmp:rw,noexec,nosuid,size={size},mode=1777"
        ]:
            raise ValueError(
                f"{name}: require one bounded /tmp mount, never split options"
            )
    published = {(int(p["published"]), p["target"]) for p in services["proxy"]["ports"]}
    if published != {(80, 8080), (443, 8443)}:
        raise ValueError("Only HTTPS and HTTP redirect ports may be published")
    backend = services["backend"]
    env = backend["environment"]
    origin = env["DEPLOY_APP_ORIGIN"]
    parsed = urlsplit(origin)
    staging_ip = validate_origin(env)
    if parsed.netloc != parsed.hostname:
        raise ValueError("Use a canonical HTTPS origin on port443")
    maintenance = services["maintenance"]["environment"]
    for key in (
        "DEPLOYMENT_MODE",
        "DEPLOY_STAGING_HTTPS_IP",
        "DEPLOY_APP_ORIGIN",
        "LINGAASYS_ENVIRONMENT",
        "LINGAASYS_ALLOWED_ORIGINS",
        "LINGAASYS_WEBAUTHN_ENABLED",
        "LINGAASYS_WEBAUTHN_RP_ID",
        "LINGAASYS_WEBAUTHN_ORIGIN",
    ):
        if maintenance.get(key) != env.get(key):
            raise ValueError("Maintenance and runtime origin policies must agree")
    if staging_ip:
        for name in ("backend", "maintenance"):
            certificates = [
                s for s in services[name]["secrets"] if s["source"] == "tls_certificate"
            ]
            if len(certificates) != 1 or certificates[0].get(
                "target", "tls_certificate"
            ) not in {"tls_certificate", "/run/secrets/tls_certificate"}:
                raise ValueError(
                    "Staging requires the same public TLS certificate as the proxy"
                )
        if release:
            validate_ip_certificate(
                config["secrets"]["tls_certificate"]["file"], staging_ip
            )
    if services["proxy"]["environment"]["APP_HOST"] != parsed.hostname:
        raise ValueError("TLS proxy hostname and application origin differ")
    if env["DEPLOY_APPROVED_REVISION"] != "e6b4a92f7c31":
        raise ValueError("Unqualified schema revision")
    if release and str(env["LINGAASYS_WEBAUTHN_ENABLED"]).lower() != "false":
        raise ValueError("WebAuthn activation needs a separately qualified release")
    for network in ("data", "api", "web"):
        if not config["networks"][network].get("internal"):
            raise ValueError(f"{network}: must be internal")
    expected_networks = {
        "db": {"data"},
        "backend": {"api", "data", "smtp_egress"},
        "frontend": {"web"},
        "proxy": {"edge", "web", "api"},
        "maintenance": {"data"},
    }
    for name, networks in expected_networks.items():
        if set(services[name]["networks"]) != networks:
            raise ValueError(f"{name}: network boundary differs from reviewed topology")
    if any(n.get("external") for n in config["networks"].values()):
        raise ValueError("Shared external networks are not permitted")
    binds = backend.get("volumes", [])
    if (
        len(binds) != 1
        or binds[0].get("type") != "bind"
        or binds[0].get("target") != "/srv/agent-artifacts"
        or not binds[0].get("read_only")
        or binds[0].get("bind", {}).get("create_host_path") is not False
    ):
        raise ValueError("Only the existing read-only agent-artifact mount is accepted")
    if any(
        services[name].get("volumes") for name in ("frontend", "proxy", "maintenance")
    ):
        raise ValueError("Application code/socket/host database mounts are forbidden")
    proxy_ip = services["proxy"]["networks"]["api"]["ipv4_address"]
    subnet = config["networks"]["api"]["ipam"]["config"][0]["subnet"]
    backend_ip = services["backend"]["networks"]["api"].get("ipv4_address")
    network = ipaddress.IPv4Network(subnet)
    addresses = [ipaddress.IPv4Address(value) for value in (proxy_ip, backend_ip)]
    if (
        len(set(addresses)) != 2
        or any(address not in network for address in addresses)
        or any(
            address
            in {
                network.network_address,
                network.broadcast_address,
                network.network_address + 1,
            }
            for address in addresses
        )
    ):
        raise ValueError("API/proxy require distinct usable reserved IPv4 addresses")
    if (
        ipaddress.ip_address(proxy_ip) not in ipaddress.ip_network(subnet)
        or env["DEPLOY_FORWARDED_PROXY_IP"] != proxy_ip
    ):
        raise ValueError("Trusted reverse proxy IP and isolated API network differ")
    if services["maintenance"].get("profiles") != ["maintenance"] or services[
        "maintenance"
    ]["command"] != ["help"]:
        raise ValueError("Maintenance must require explicit operator invocation")
    if (
        backend["command"] != ["serve"]
        or backend.get("depends_on", {}).get("db", {}).get("condition")
        != "service_healthy"
    ):
        raise ValueError("Unexpected API startup/dependency command")
    runtime_secrets = {s["source"] for s in backend["secrets"]}
    if runtime_secrets != {
        "db_runtime_password",
        "app_encryption_key",
        "smtp_password",
        "smtp_ca_bundle",
    } | ({"tls_certificate"} if staging_ip else set()):
        raise ValueError("Runtime secret scope changed")
    if release:
        if parsed.hostname == "localhost" or parsed.hostname.endswith(
            (".example.com", ".example.org", ".example.net", ".invalid")
        ):
            raise ValueError("Replace the placeholder hostname before release")
        for name, secret in config["secrets"].items():
            path = Path(secret["file"])
            if (
                not path.is_absolute()
                or not path.is_file()
                or path.stat().st_size == 0
                and name != "smtp_password"
            ):
                raise ValueError(f"{name}: protected host file is missing/empty")
            if (
                os.name == "posix"
                and name not in {"smtp_ca_bundle", "tls_certificate"}
                and path.stat().st_mode & 0o077
            ):
                raise ValueError(f"{name}: group/other permissions must be removed")
        for service in services.values():
            if "registry.example.com" in service["image"]:
                raise ValueError("Example registry is not a release")
        for volume in backend["volumes"]:
            if volume.get("type") == "bind" and not Path(volume["source"]).is_dir():
                raise ValueError("Protected agent-artifact directory is missing")
    return [
        "versioned digest references",
        "same-origin HTTPS",
        "no internal host ports",
        "scoped file secrets",
        "non-root application images",
        "manual migrations",
        "isolated data/API networks",
        "exact proxy trust IP",
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=HERE / ".env.example")
    parser.add_argument("--release", action="store_true")
    parser.add_argument(
        "--staging-ip",
        action="store_true",
        help="Explicitly include compose.staging-ip.yaml",
    )
    args = parser.parse_args()
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--profile",
            "maintenance",
            "--env-file",
            str(HERE / "base-images.env"),
            "--env-file",
            str(args.env_file.resolve()),
            "-f",
            str(HERE / "compose.yaml"),
            *(["-f", str(HERE / "compose.staging-ip.yaml")] if args.staging_ip else []),
            "config",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            "Compose rendering failed; inspect non-secret file paths/CLI configuration"
        )
    checks = validate(json.loads(result.stdout), args.release)
    print(
        json.dumps(
            {
                "checks": checks,
                "mode": "release-config" if args.release else "example-config",
                "engine_tested": False,
                "deployment_authorized": False,
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        print("Packaging preflight failed; no deployment was attempted")
        raise SystemExit(2) from None
