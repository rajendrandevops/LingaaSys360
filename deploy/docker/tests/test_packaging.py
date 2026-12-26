"""Packaging refusal/secret handling tests. No sockets, DB or container operations."""

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


entry = module("container_entry", HERE / "backend/entrypoint.py")
migration = module("container_migration", HERE / "backend/migrate.py")
checker = module("compose_checker", HERE / "check.py")


def environment():
    return {
        "DEPLOY_APP_ORIGIN": "https://staging.example.com",
        "LINGAASYS_WEBAUTHN_ORIGIN": "https://staging.example.com",
        "LINGAASYS_WEBAUTHN_RP_ID": "staging.example.com",
        "LINGAASYS_ALLOWED_ORIGINS": '["https://staging.example.com"]',
        "LINGAASYS_ENVIRONMENT": "production",
        "DEPLOY_DB_USER": "ls360_runtime",
        "DEPLOY_DB_NAME": "lingaasys360",
        "DEPLOY_DB_PASSWORD_FILE": "/run/secrets/db_runtime_password",
        "DEPLOY_APPROVED_REVISION": "e6b4a92f7c31",
        "DEPLOY_FORWARDED_PROXY_IP": "172.29.236.2",
    }


def synthetic_secret(path, **_):
    return "" if path.endswith("smtp_password") else "SYNTHETIC-ONLY-" + "x" * 32


class ContainerConfiguration(unittest.TestCase):
    def prepare(self, env, mode="serve"):
        with patch.object(entry, "read_secret", side_effect=synthetic_secret):
            return entry.prepare_environment(env, mode)

    def test_runtime_secret_is_not_in_source_environment(self):
        source = environment()
        result = self.prepare(source)
        self.assertNotIn("LINGAASYS_DATABASE_URL", source)
        self.assertIn("@db:5432/lingaasys360", result["LINGAASYS_DATABASE_URL"])
        self.assertIn("ls360_runtime:", result["LINGAASYS_DATABASE_URL"])

    def test_password_url_encoding(self):
        with patch.object(entry, "read_secret", return_value="p:@/ ?#%" + "x" * 32):
            result = entry.prepare_environment(environment(), "serve")
        self.assertIn("p%3A%40%2F%20%3F%23%25", result["LINGAASYS_DATABASE_URL"])

    def test_inherited_database_url_is_denied(self):
        with self.assertRaises(entry.DeploymentError):
            self.prepare(
                environment()
                | {"LINGAASYS_DATABASE_URL": "postgresql://secret@production"}
            )

    def test_http_wildcard_origin_and_rp_mismatch_are_denied(self):
        cases = [
            {"DEPLOY_APP_ORIGIN": "http://staging.example.com"},
            {"LINGAASYS_ALLOWED_ORIGINS": '["*"]'},
            {"LINGAASYS_WEBAUTHN_RP_ID": "other.example.com"},
            {"DEPLOY_APP_ORIGIN": "https://staging.example.com/"},
            {"DEPLOY_APPROVED_REVISION": "f4a83b29d610"},
            {"LINGAASYS_ENVIRONMENT": "development"},
        ]
        for override in cases:
            with (
                self.subTest(override=tuple(override)),
                self.assertRaises(entry.DeploymentError),
            ):
                self.prepare(environment() | override)

    def test_runtime_cannot_use_migrator_or_bootstrap_role(self):
        for role in ("ls360_migrator", "ls360_bootstrap"):
            with self.subTest(role=role), self.assertRaises(entry.DeploymentError):
                self.prepare(environment() | {"DEPLOY_DB_USER": role})

    def test_maintenance_requires_migrator(self):
        with self.assertRaises(entry.DeploymentError):
            self.prepare(environment(), "migrate")
        value = self.prepare(
            environment() | {"DEPLOY_DB_USER": "ls360_migrator"}, "inspect"
        )
        self.assertIn("ls360_migrator:", value["LINGAASYS_DATABASE_URL"])

    def test_plaintext_smtp_and_missing_credentials_are_denied(self):
        source = environment() | {
            "LINGAASYS_SMTP_HOST": "mail.example.com",
            "LINGAASYS_SMTP_SECURITY_MODE": "none",
        }
        with self.assertRaises(entry.DeploymentError):
            self.prepare(source)
        with self.assertRaises(entry.DeploymentError):
            self.prepare(
                source
                | {
                    "LINGAASYS_SMTP_SECURITY_MODE": "starttls",
                    "LINGAASYS_SMTP_TLS_MODE": "system",
                }
            )

    def test_ca_validation_precedes_any_smtp_network(self):
        source = environment() | {
            "LINGAASYS_SMTP_HOST": "mail.example.com",
            "LINGAASYS_SMTP_USERNAME": "mailer@example.com",
            "LINGAASYS_SMTP_FROM_EMAIL": "mailer@example.com",
            "LINGAASYS_SMTP_SECURITY_MODE": "starttls",
            "LINGAASYS_SMTP_TLS_MODE": "system",
            "SSL_CERT_FILE": "/synthetic-ca.pem",
        }
        with (
            patch.object(entry, "read_secret", return_value="SYNTHETIC-" + "x" * 32),
            patch.object(entry.ssl, "create_default_context") as context,
        ):
            entry.prepare_environment(source, "serve")
        context.assert_called_once_with(cafile="/synthetic-ca.pem")

    def test_private_errors_do_not_leak_values(self):
        source = os.environ.copy()
        source["LINGAASYS_DATABASE_URL"] = "SYNTHETIC-CANARY-DO-NOT-PRINT"
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(HERE / "backend/entrypoint.py"), "serve"],
            env=source,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("SYNTHETIC-CANARY", result.stdout + result.stderr)


class SecretFiles(unittest.TestCase):
    def test_line_ending_removed_without_trimming_password_spaces(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "synthetic"
            path.write_bytes(b" leading and trailing \r\n")
            path.chmod(0o600)
            self.assertEqual(entry.read_secret(str(path)), " leading and trailing ")

    def test_multiline_empty_and_oversized_values_denied(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "synthetic"
            for value in (b"", b"first\nsecond", b"x" * 65537, b"nul\0value"):
                path.write_bytes(value)
                path.chmod(0o600)
                with (
                    self.subTest(size=len(value)),
                    self.assertRaises(entry.DeploymentError),
                ):
                    entry.read_secret(str(path))


class MigrationGates(unittest.TestCase):
    def test_only_explicit_empty_to_e6_is_supported(self):
        migration.validate_transition(None, "empty", migration.TARGET, True)
        for values in [
            (None, "empty", "head", True),
            (None, "empty", migration.TARGET, False),
            ("c7f31a9b2e60", "empty", migration.TARGET, True),
            ("e6b4a92f7c31", "e6b4a92f7c31", migration.TARGET, True),
        ]:
            with self.subTest(values=values), self.assertRaises(RuntimeError):
                migration.validate_transition(*values)

    def test_privileged_or_unknown_runtime_snapshots_are_denied(self):
        clean = dict.fromkeys(
            (
                "rolsuper",
                "rolinherit",
                "rolcreatedb",
                "rolcreaterole",
                "rolreplication",
                "rolbypassrls",
                "schema_create",
                "version_write",
                "migrator_member",
                "has_memberships",
            ),
            False,
        )
        clean["role"] = "ls360_runtime"
        migration.validate_runtime_permissions(clean)
        for key in clean:
            for bad in (None, True):
                with self.subTest(key=key, bad=bad), self.assertRaises(RuntimeError):
                    migration.validate_runtime_permissions(clean | {key: bad})


class ComposeBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(
            Path(os.environ["PACKAGING_CONFIG_JSON"]).read_text(encoding="utf-8-sig")
        )

    def test_example_is_structurally_valid_but_not_a_release(self):
        self.assertEqual(len(checker.validate(self.config)), 8)
        with self.assertRaises(ValueError):
            checker.validate(self.config, release=True)

    def test_database_and_api_port_leaks_denied(self):
        for service in ("db", "backend"):
            config = copy.deepcopy(self.config)
            config["services"][service]["ports"] = [
                {"published": "5432", "target": 5432}
            ]
            with self.subTest(service=service), self.assertRaises(ValueError):
                checker.validate(config)

    def test_plaintext_secret_env_denied(self):
        config = copy.deepcopy(self.config)
        config["services"]["backend"]["environment"]["LINGAASYS_SMTP_PASSWORD"] = (
            "SYNTHETIC"
        )
        with self.assertRaises(ValueError):
            checker.validate(config)

    def test_trust_auth_and_host_cluster_mount_are_denied(self):
        config = copy.deepcopy(self.config)
        config["services"]["db"]["environment"]["POSTGRES_HOST_AUTH_METHOD"] = "trust"
        with self.assertRaises(ValueError):
            checker.validate(config)
        config = copy.deepcopy(self.config)
        config["services"]["db"]["volumes"] = [
            {
                "type": "bind",
                "source": "/historical-cluster",
                "target": "/var/lib/postgresql",
            }
        ]
        with self.assertRaises(ValueError):
            checker.validate(config)

    def test_auto_migration_and_proxy_wildcard_trust_denied(self):
        for service, key, value in [
            ("backend", "command", ["migrate"]),
            ("maintenance", "command", ["migrate"]),
        ]:
            config = copy.deepcopy(self.config)
            config["services"][service][key] = value
            with self.assertRaises(ValueError):
                checker.validate(config)
        config = copy.deepcopy(self.config)
        config["services"]["backend"]["environment"]["DEPLOY_FORWARDED_PROXY_IP"] = "*"
        with self.assertRaises(ValueError):
            checker.validate(config)


if __name__ == "__main__":
    unittest.main()
