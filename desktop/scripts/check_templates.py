# -*- coding: utf-8 -*-
"""校验桌面端与网页端模板是否逐行一致。

网页版薄服务复用后端页面结构，两份 index.html 必须保持同步；
任一改动只改一处会造成双份漂移。出包 / CI 前运行本脚本：

    python desktop/scripts/check_templates.py

退出码 0 = 一致；1 = 存在差异并打印分歧行。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESKTOP_TPL = ROOT / "desktop" / "backend" / "templates" / "index.html"
WEB_TPL = ROOT / "web" / "templates" / "index.html"


def main() -> int:
    if not DESKTOP_TPL.exists() or not WEB_TPL.exists():
        print(f"[模板校验] 缺少模板文件：{DESKTOP_TPL} / {WEB_TPL}")
        return 1

    a = DESKTOP_TPL.read_text(encoding="utf-8").splitlines()
    b = WEB_TPL.read_text(encoding="utf-8").splitlines()

    if a == b:
        print(f"[模板校验] 通过：两份 index.html 一致（{len(a)} 行）")
        return 0

    print("[模板校验] 失败：两份模板存在差异")
    import difflib
    for line in difflib.unified_diff(a, b, fromfile=str(DESKTOP_TPL), tofile=str(WEB_TPL), lineterm=""):
        print(line)
    return 1


if __name__ == "__main__":
    sys.exit(main())
