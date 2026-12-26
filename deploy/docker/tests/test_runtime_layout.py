"""Engine-free regressions for confirmed mount/proxy/read-only startup defects."""

import copy
import json
import os
import unittest
from pathlib import Path

from test_packaging import checker

ROOT = Path(__file__).resolve().parents[3]


class ContainerRuntimeLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(
            Path(os.environ["PACKAGING_CONFIG_JSON"]).read_text(encoding="utf-8-sig")
        )

    def test_each_tmpfs_is_one_bounded_mount(self):
        for name in ("backend", "frontend", "proxy", "maintenance"):
            mounts = self.config["services"][name]["tmpfs"]
            self.assertEqual(len(mounts), 1)
            self.assertTrue(mounts[0].startswith("/tmp:rw,noexec,nosuid,size="))
            self.assertTrue(mounts[0].endswith(",mode=1777"))

    def test_original_split_mounts_and_unbounded_tmpfs_refused(self):
        for mounts in (
            ["/tmp:rw", "noexec", "nosuid", "size=32m", "mode=1777"],
            ["/tmp:rw"],
            ["/tmp:rw,exec,nosuid,size=32m,mode=1777"],
        ):
            cfg = copy.deepcopy(self.config)
            cfg["services"]["proxy"]["tmpfs"] = mounts
            with self.subTest(mounts=mounts), self.assertRaises(ValueError):
                checker.validate(cfg)

    def test_backend_and_trusted_proxy_use_distinct_reserved_addresses(self):
        services = self.config["services"]
        self.assertEqual(
            services["proxy"]["networks"]["api"]["ipv4_address"], "172.29.236.2"
        )
        self.assertEqual(
            services["backend"]["networks"]["api"]["ipv4_address"], "172.29.236.3"
        )
        self.assertEqual(
            services["backend"]["environment"]["DEPLOY_FORWARDED_PROXY_IP"],
            "172.29.236.2",
        )

    def test_colliding_dynamic_gateway_and_out_of_subnet_backend_refused(self):
        for address in (
            "172.29.236.2",
            None,
            "172.29.236.1",
            "172.29.236.0",
            "172.29.236.255",
            "172.29.237.3",
        ):
            cfg = copy.deepcopy(self.config)
            cfg["services"]["backend"]["networks"]["api"]["ipv4_address"] = address
            with (
                self.subTest(address=address),
                self.assertRaises((ValueError, TypeError)),
            ):
                checker.validate(cfg)

    def test_all_nginx_temp_paths_are_under_writable_tmpfs(self):
        deployment = Path(__file__).resolve().parents[1]
        for rel in ("frontend/nginx.conf", "proxy/nginx.conf.template"):
            config = (deployment / rel).read_text()
            self.assertIn("pid /tmp/nginx.pid;", config)
            for name in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"):
                self.assertRegex(config, rf"{name}_temp_path /tmp/[a-z]+;")
        script = (deployment / "proxy/entrypoint.sh").read_text()
        self.assertIn("nginx -e /dev/stderr -p /tmp/ -t", script)
        self.assertIn("exec nginx -e /dev/stderr -p /tmp/", script)
        self.assertIn(
            'ENTRYPOINT ["nginx", "-e", "/dev/stderr", "-p", "/tmp/"]',
            (deployment / "frontend/Dockerfile").read_text(),
        )


if __name__ == "__main__":
    unittest.main()
