# -*- coding: utf-8 -*-
"""v1.0.7 边界加固回归测试：收藏 URL 协议白名单 + 富文本/字段类型健壮性。

运行：
    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop", "backend"))

import security  # noqa: E402
from bp_bookmarks import _safe_web_url  # noqa: E402


class TestSafeWebUrl(unittest.TestCase):
    def test_rejects_dangerous_schemes(self):
        for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<script>1</script>",
                    "file:///C:/Windows/win.ini", "vbscript:msgbox(1)", "ftp://example.com/x", "", None):
            self.assertEqual(_safe_web_url(bad), "", bad)

    def test_accepts_http_https(self):
        self.assertEqual(_safe_web_url("https://example.com/a?b=1"), "https://example.com/a?b=1")
        self.assertEqual(_safe_web_url("http://127.0.0.1:5050/x"), "http://127.0.0.1:5050/x")
        # 无协议但有域名时按原规则补 https://
        self.assertEqual(_safe_web_url("example.com/path"), "https://example.com/path")


class TestSanitizeRobust(unittest.TestCase):
    def test_non_string_inputs(self):
        for v in (["a", "b"], 123, {"k": "v"}, True):
            out = security.sanitize_html(v)
            self.assertIsInstance(out, str)
            self.assertNotIn("<script", out.lower())

    def test_image_data_url_kept_other_data_dropped(self):
        ok = security.sanitize_html('<img src="data:image/png;base64,AAAA">')
        self.assertIn("data:image/png", ok)
        bad = security.sanitize_html('<img src="data:text/html,<script>x</script>">')
        self.assertNotIn("data:text/html", bad)


if __name__ == "__main__":
    unittest.main()