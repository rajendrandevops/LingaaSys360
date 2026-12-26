"""Explicit private-IP HTTPS staging. Certificates below are ephemeral test data."""

import copy
import ipaddress
import json
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import test_packaging as legacy
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from test_packaging import checker, entry, environment

policy = __import__("origin_policy")


def staging_environment():
    return environment() | {
        "DEPLOYMENT_MODE": "staging-ip",
        "DEPLOY_STAGING_HTTPS_IP": "172.16.49.59",
        "DEPLOY_APP_ORIGIN": "https://172.16.49.59",
        "LINGAASYS_WEBAUTHN_ORIGIN": "https://172.16.49.59",
        "LINGAASYS_WEBAUTHN_RP_ID": policy.DISABLED_RP_ID,
        "LINGAASYS_WEBAUTHN_ENABLED": "false",
        "LINGAASYS_ALLOWED_ORIGINS": '["https://172.16.49.59"]',
    }


def certificate(
    *, san="ip", address="172.16.49.59", days=-1, end=1, ca=False, client=False
):
    key = ed25519.Ed25519PrivateKey.generate()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "172.16.49.59")])
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now + timedelta(days=days))
        .not_valid_after(now + timedelta(days=end))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage(
                [
                    ExtendedKeyUsageOID.CLIENT_AUTH
                    if client
                    else ExtendedKeyUsageOID.SERVER_AUTH
                ]
            ),
            critical=False,
        )
    )
    if san:
        value = (
            x509.IPAddress(ipaddress.ip_address(address))
            if san == "ip"
            else x509.DNSName(address)
        )
        builder = builder.add_extension(
            x509.SubjectAlternativeName([value]), critical=False
        )
    return builder.sign(key, algorithm=None).public_bytes(serialization.Encoding.PEM)


class StagingOrigin(unittest.TestCase):
    def test_exact_explicit_ip_https_acceptance(self):
        self.assertEqual(policy.validate_origin(staging_environment()), "172.16.49.59")

    def test_no_automatic_ip_fallback_in_production(self):
        env = staging_environment()
        del env["DEPLOYMENT_MODE"]
        with self.assertRaises(ValueError):
            policy.validate_origin(env)
        self.assertIsNone(policy.validate_origin(environment()))

    def test_reject_unsafe_modes_origins_rp_and_flags(self):
        overrides = [
            {"DEPLOYMENT_MODE": "development"},
            {"DEPLOY_STAGING_HTTPS_IP": ""},
            {"DEPLOY_STAGING_HTTPS_IP": "172.16.49.60"},
            {"DEPLOY_APP_ORIGIN": "http://172.16.49.59"},
            {"DEPLOY_APP_ORIGIN": "https://172.16.49.59:443"},
            {"DEPLOY_APP_ORIGIN": "https://172.16.49.59:8443"},
            {"DEPLOY_APP_ORIGIN": "https://172.16.49.59/"},
            {"DEPLOY_APP_ORIGIN": "https://user@172.16.49.59"},
            {"DEPLOY_APP_ORIGIN": "https://172.16.49.59?x=1"},
            {"DEPLOY_APP_ORIGIN": "https://172.16.49.59#x"},
            {"LINGAASYS_ALLOWED_ORIGINS": '["*"]'},
            {
                "LINGAASYS_ALLOWED_ORIGINS": '["https://172.16.49.59", "https://elsewhere.invalid"]'
            },
            {"LINGAASYS_WEBAUTHN_ORIGIN": "https://elsewhere.invalid"},
            {"LINGAASYS_WEBAUTHN_RP_ID": "172.16.49.59"},
            {"LINGAASYS_WEBAUTHN_RP_ID": "normal.example.com"},
            {"LINGAASYS_WEBAUTHN_ENABLED": "true"},
            {"LINGAASYS_WEBAUTHN_ENABLED": "1"},
            {"LINGAASYS_WEBAUTHN_ENABLED": ""},
            {"LINGAASYS_ENVIRONMENT": "staging"},
        ]
        for change in overrides:
            with self.subTest(change=change), self.assertRaises(ValueError):
                policy.validate_origin(staging_environment() | change)
        missing = staging_environment()
        del missing["LINGAASYS_WEBAUTHN_ENABLED"]
        with self.assertRaises(ValueError):
            policy.validate_origin(missing)

    def test_public_loopback_linklocal_ipv6_and_noncanonical_ip_are_denied(self):
        for address in (
            "8.8.8.8",
            "127.0.0.1",
            "169.254.1.2",
            "0.0.0.0",
            "224.0.0.1",
            "::1",
            "172.016.49.59",
        ):
            env = staging_environment() | {
                "DEPLOY_STAGING_HTTPS_IP": address,
                "DEPLOY_APP_ORIGIN": f"https://{address}",
                "LINGAASYS_WEBAUTHN_ORIGIN": f"https://{address}",
                "LINGAASYS_ALLOWED_ORIGINS": json.dumps([f"https://{address}"]),
            }
            with self.subTest(address=address), self.assertRaises(ValueError):
                policy.validate_origin(env)

    def test_production_dns_and_enabled_webauthn_policy_is_unchanged(self):
        self.assertIsNone(
            policy.validate_origin(
                environment() | {"LINGAASYS_WEBAUTHN_ENABLED": "true"}
            )
        )
        with self.assertRaises(ValueError):
            policy.validate_origin(
                environment() | {"DEPLOY_STAGING_HTTPS_IP": "172.16.49.59"}
            )

    def test_certificate_gate_precedes_any_secret_or_database_access(self):
        with (
            patch.object(
                entry,
                "validate_ip_certificate",
                side_effect=ValueError("invalid certificate"),
            ),
            patch.object(entry, "read_secret") as secret,
        ):
            with self.assertRaises(entry.DeploymentError):
                entry.prepare_environment(staging_environment(), "serve")
            secret.assert_not_called()

    def test_valid_certificate_gate_preserves_runtime_and_maintenance_security(self):
        for mode in ("serve", "inspect"):
            env = staging_environment()
            if mode == "inspect":
                env["DEPLOY_DB_USER"] = "ls360_migrator"
            with patch.object(entry, "validate_ip_certificate") as cert:
                result = legacy.ContainerConfiguration().prepare(env, mode)
            cert.assert_called_once_with("/run/secrets/tls_certificate", "172.16.49.59")
            self.assertEqual(
                result["LINGAASYS_ALLOWED_ORIGINS"], env["LINGAASYS_ALLOWED_ORIGINS"]
            )
            self.assertEqual(result["LINGAASYS_WEBAUTHN_ENABLED"], "false")
            self.assertEqual(result["LINGAASYS_ENVIRONMENT"], "production")


class StagingCertificate(unittest.TestCase):
    def check(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic-public-certificate.pem"
            path.write_bytes(data)
            policy.validate_ip_certificate(path, "172.16.49.59")

    def test_current_exact_ip_san_accepted(self):
        self.check(certificate())

    def test_missing_wrong_dns_only_expired_future_ca_and_client_certificates_denied(
        self,
    ):
        for params in (
            {"san": None},
            {"address": "172.16.49.60"},
            {"san": "dns"},
            {"days": -3, "end": -1},
            {"days": 1, "end": 2},
            {"ca": True},
            {"client": True},
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.check(certificate(**params))
        with self.assertRaises(ValueError):
            self.check(b"not a certificate")


class StagingCompose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(
            Path(os.environ["STAGING_PACKAGING_CONFIG_JSON"]).read_text(
                encoding="utf-8-sig"
            )
        )

    def test_explicit_overlay_preserves_eight_boundaries(self):
        self.assertEqual(len(checker.validate(self.config)), 8)

    def test_maintenance_mismatch_enabled_flag_missing_cert_and_host_mismatch_denied(
        self,
    ):
        for change in ("flag", "mode", "certificate", "host"):
            cfg = copy.deepcopy(self.config)
            if change == "flag":
                cfg["services"]["backend"]["environment"][
                    "LINGAASYS_WEBAUTHN_ENABLED"
                ] = "true"
            elif change == "mode":
                cfg["services"]["maintenance"]["environment"]["DEPLOYMENT_MODE"] = (
                    "production"
                )
            elif change == "certificate":
                cfg["services"]["backend"]["secrets"] = [
                    s
                    for s in cfg["services"]["backend"]["secrets"]
                    if s["source"] != "tls_certificate"
                ]
            else:
                cfg["services"]["proxy"]["environment"]["APP_HOST"] = "172.16.49.60"
            with self.subTest(change=change), self.assertRaises(ValueError):
                checker.validate(cfg)


if __name__ == "__main__":
    unittest.main()
