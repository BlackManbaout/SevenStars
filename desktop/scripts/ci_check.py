# -*- coding: utf-8 -*-
"""出包 / 提交前的本地自检入口（无第三方依赖）。

依次执行：
  1. 后端 Python 语法编译（app.py / security.py / diagnostics.py / picker_daemon.py）
  2. 模板一致性校验（desktop 与 web 两份 index.html）
  3. unittest 回归测试

运行：
    python desktop/scripts/ci_check.py

任一环节失败则退出非零，便于接入 CI 或打包前拦截。
"""
import compileall
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "desktop" / "backend"
SCRIPTS = ROOT / "desktop" / "scripts"


def step_compile() -> bool:
    targets = [
        BACKEND / "app.py",
        BACKEND / "security.py",
        BACKEND / "diagnostics.py",
        ROOT / "desktop" / "py" / "picker_daemon.py",
    ]
    ok = True
    for t in targets:
        if not t.exists():
            print(f"[编译] 缺少文件：{t}")
            ok = False
            continue
        if not compileall.compile_file(str(t), quiet=1, force=True):
            print(f"[编译] 失败：{t}")
            ok = False
    print("[编译] 通过" if ok else "[编译] 存在失败")
    return ok


def step_templates() -> bool:
    sys.path.insert(0, str(SCRIPTS))
    import check_templates  # noqa: WPS433
    return check_templates.main() == 0


def step_tests() -> bool:
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests")],
        cwd=str(ROOT),
    )
    return proc.returncode == 0


def main() -> int:
    steps = [("语法编译", step_compile), ("模板一致性", step_templates), ("回归测试", step_tests)]
    for name, fn in steps:
        print(f"\n=== {name} ===")
        if not fn():
            print(f"\n自检未通过：{name}")
            return 1
    print("\n自检全部通过 ✔")
    return 0


if __name__ == "__main__":
    sys.exit(main())
