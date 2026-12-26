"""Container origin policy; staging IP access never enables WebAuthn."""

import ipaddress
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

DISABLED_RP_ID = "webauthn-disabled.invalid"
PRIVATE_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def validate_origin(env: dict[str, str]) -> str | None:
    origin = env.get("DEPLOY_APP_ORIGIN", "")
    parsed = urlsplit(origin)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.port not in (None, 443)
        or env.get("LINGAASYS_WEBAUTHN_ORIGIN") != origin
        or json.loads(env.get("LINGAASYS_ALLOWED_ORIGINS", "[]")) != [origin]
        or env.get("LINGAASYS_ENVIRONMENT") != "production"
    ):
        raise ValueError(
            "Production security settings and exact HTTPS origin are required"
        )
    mode = env.get("DEPLOYMENT_MODE", "production")
    if mode == "staging-ip":
        approved = env.get("DEPLOY_STAGING_HTTPS_IP", "")
        address = ipaddress.IPv4Address(approved)
        if (
            not any(address in network for network in PRIVATE_NETWORKS)
            or str(address) != approved
            or origin != f"https://{approved}"
            or env.get("LINGAASYS_WEBAUTHN_ENABLED", "").lower() != "false"
            or env.get("LINGAASYS_WEBAUTHN_RP_ID") != DISABLED_RP_ID
        ):
            raise ValueError(
                "Staging requires the exact private HTTPS IP and disabled WebAuthn"
            )
        return approved
    if mode != "production" or env.get("DEPLOY_STAGING_HTTPS_IP"):
        raise ValueError("Unknown deployment mode or staging settings in production")
    if parsed.hostname != env.get("LINGAASYS_WEBAUTHN_RP_ID"):
        raise ValueError("HTTPS hostname and WebAuthn RP ID must agree")
    try:
        ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return None
    raise ValueError("Production requires a DNS hostname, never an IP RP ID")


def validate_ip_certificate(path: str | Path, address: str) -> None:
    # Public leaf certificate only. No private key or trust store is read here.
    from cryptography import x509
    from cryptography.x509.oid import ExtendedKeyUsageOID

    certificate = x509.load_pem_x509_certificate(Path(path).read_bytes())
    now = datetime.now(UTC)
    if not certificate.not_valid_before_utc <= now < certificate.not_valid_after_utc:
        raise ValueError("Staging TLS certificate is not currently valid")
    try:
        sans = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value.get_values_for_type(x509.IPAddress)
    except x509.ExtensionNotFound as exc:
        raise ValueError("Staging TLS certificate requires an IP SAN") from exc
    if ipaddress.IPv4Address(address) not in sans:
        raise ValueError("Staging TLS certificate IP SAN does not match")
    try:
        constraints = certificate.extensions.get_extension_for_class(
            x509.BasicConstraints
        ).value
    except x509.ExtensionNotFound:
        pass
    else:
        if constraints.ca:
            raise ValueError("Use a server leaf certificate, not a CA certificate")
    try:
        usage = certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        ).value
    except x509.ExtensionNotFound:
        pass
    else:
        if ExtendedKeyUsageOID.SERVER_AUTH not in usage:
            raise ValueError(
                "Staging TLS certificate is not valid for server authentication"
            )
