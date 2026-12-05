# -*- coding: utf-8 -*-
"""security.py 最小回归测试（标准库 unittest，无需第三方依赖）。

运行：
    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop", "backend"))

import security  # noqa: E402


def _req(addr, origin=None):
    headers = {"Origin": origin} if origin else {}
    return SimpleNamespace(remote_addr=addr, headers=headers)


class TestLoopback(unittest.TestCase):
    def test_loopback_addrs(self):
        for addr in ("127.0.0.1", "::1", "localhost", "[::1]"):
            self.assertTrue(security.is_loopback(addr), addr)

    def test_non_loopback_addrs(self):
        for addr in ("8.8.8.8", "192.168.1.5", None, ""):
            self.assertFalse(security.is_loopback(addr), addr)

    def test_check_request_accepts_local(self):
        ok, status, _ = security.check_request(_req("127.0.0.1"))
        self.assertTrue(ok)
        self.assertEqual(status, 200)

    def test_check_request_rejects_remote(self):
        ok, status, _ = security.check_request(_req("8.8.8.8"))
        self.assertFalse(ok)
        self.assertEqual(status, 403)

    def test_check_request_rejects_external_origin(self):
        ok, status, _ = security.check_request(_req("127.0.0.1", "http://evil.example.com"))
        self.assertFalse(ok)
        self.assertEqual(status, 403)

    def test_check_request_allows_loopback_origin(self):
        ok, _, _ = security.check_request(_req("127.0.0.1", "http://127.0.0.1:5050"))
        self.assertTrue(ok)


class TestSanitize(unittest.TestCase):
    def test_strips_script_and_handler(self):
        raw = '<b>ok</b><script>alert(1)</script><img src="/static/uploads/a.png" onerror="alert(1)">'
        out = security.sanitize_html(raw)
        self.assertNotIn("<script", out)
        self.assertNotIn("onerror", out)
        self.assertIn("<b>ok</b>", out)
        self.assertIn('src="/static/uploads/a.png"', out)

    def test_strips_javascript_href(self):
        out = security.sanitize_html('<a href="javascript:alert(1)">x</a>')
        self.assertNotIn("javascript:", out)
        self.assertIn("<a", out)

    def test_strips_iframe(self):
        out = security.sanitize_html('<iframe src="http://x"></iframe>hi')
        self.assertNotIn("<iframe", out)
        self.assertIn("hi", out)

    def test_keeps_common_note_tags(self):
        raw = '<p>段落</p><ul><li>项</li></ul><sub>下标</sub><strong>粗</strong>'
        out = security.sanitize_html(raw)
        for tag in ("<p>", "<ul>", "<li>", "<sub>", "<strong>"):
            self.assertIn(tag, out)

    def test_non_string_safe(self):
        self.assertEqual(security.sanitize_html(None), "")
        self.assertIn("123", security.sanitize_html(123))

    def test_data_image_allowed(self):
        out = security.sanitize_html('<img src="data:image/png;base64,AAAA">')
        self.assertIn("data:image/png", out)

    def test_blocks_non_image_data(self):
        out = security.sanitize_html('<a href="data:text/html,xxx">x</a>')
        self.assertNotIn("data:text/html", out)


if __name__ == "__main__":
    unittest.main()
