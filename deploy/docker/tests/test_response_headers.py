"""Engine-free assertions for the exact packaged browser policy."""

import re
import unittest
from pathlib import Path


class BrowserHeaders(unittest.TestCase):
    def setUp(self):
        self.template = (
            Path(__file__).resolve().parents[1] / "proxy/nginx.conf.template"
        ).read_text(encoding="utf-8")

    def test_csp_has_no_inline_eval_or_wildcard_allowance(self):
        match = re.search(
            r'add_header Content-Security-Policy "([^"]+)" always;', self.template
        )
        self.assertIsNotNone(match)
        policy = match.group(1)
        for unsafe in ["unsafe-inline", "unsafe-eval", "*", "https:", "http:"]:
            self.assertNotIn(unsafe, policy)
        for directive in [
            "default-src 'none'",
            "script-src 'self'",
            "style-src 'self'",
            "connect-src 'self'",
            "frame-ancestors 'none'",
            "base-uri 'none'",
            "object-src 'none'",
            "frame-src 'none'",
            "worker-src 'none'",
            "img-src 'self' data: blob:",
        ]:
            self.assertIn(directive, policy)

    def test_framing_and_transport_headers_apply_to_error_responses(self):
        for line in [
            "add_header X-Frame-Options DENY always;",
            "add_header X-Content-Type-Options nosniff always;",
            "add_header Referrer-Policy same-origin always;",
            'add_header Strict-Transport-Security "max-age=86400" always;',
        ]:
            self.assertIn(line, self.template)
        # No location override silently drops inherited server add_header values.
        for body in re.findall(r"location [^{]+\{([^}]+)\}", self.template):
            self.assertNotIn("add_header", body)

    def test_api_retains_its_stricter_csp_and_no_store(self):
        self.assertNotIn("proxy_hide_header Content-Security-Policy", self.template)
        self.assertNotIn("proxy_hide_header Cache-Control", self.template)
        self.assertIn("proxy_pass http://api_backend;", self.template)
