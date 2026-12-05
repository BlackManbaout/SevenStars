# -*- coding: utf-8 -*-
"""组装干净便携运行包（不改动源运行包）。

布局：
  - Electron 运行时（壳 exe / Chromium dll / pak / 语言包）取自现有运行包 ``--src``；
  - 后端 ``SevenStarsBackend``、``picker_daemon.exe``、壳 ``app.asar`` 取自新打包产物
    ``--dist``（已含源码侧安全加固）；
  - 用户素材 / 旧数据 / 开发备份一律不带，只重建空素材骨架，首启自动生成。

剔除项：
  - backup/、backup-*/、*.bak*、app.asar.bak*
  - 用户素材 static/uploads、static/music、static/ico 候选与历史
  - 多余语言包：locales 仅保留 zh-CN / zh-TW / en-US
  - 运行日志 *.log / *.err、__pycache__、api_log.json

用法：
    python desktop/scripts/assemble_clean.py \
        --src "E:\\七星启动器" --dist "desktop\\dist" --dst "dist-clean"
"""
import argparse
import shutil
from pathlib import Path

KEEP_LOCALES = {"zh-CN.pak", "zh-TW.pak", "en-US.pak"}

# 顶层 Electron 运行时允许复制的扩展名
RUNTIME_SUFFIX = {".exe", ".dll", ".pak", ".dat", ".bin", ".json", ".txt", ".cmd", ".js"}

MATERIAL_DIRS = [
    "static/uploads/wallpaper",
    "static/uploads/wallpaper_h264",
    "static/uploads/avatar",
    "static/uploads/avatar_history",
    "static/uploads/cover",
    "static/uploads/cover/apps",
    "static/uploads/audio",
    "static/uploads/screenshots",
    "static/music",
    "static/ico/icon/files",
    "static/ico/icon/history",
    "static/ico/anim/files",
    "static/ico/anim/cover",
    "static/ico/anim/history/files",
    "static/ico/anim/history/cover",
]

EXCLUDE_SUFFIX = (".log", ".err", ".bak")
EXCLUDE_NAME_PATTERN = (".asar.bak", ".bak-", "api_log.json")


def _excluded_file(name: str) -> bool:
    if name.endswith(EXCLUDE_SUFFIX):
        return True
    return any(p in name for p in EXCLUDE_NAME_PATTERN)


def copy_runtime(src: Path, dst: Path, stats: dict) -> None:
    """从旧运行包复制 Electron 运行时（顶层文件 + 白名单语言包）。"""
    for fp in src.iterdir():
        if fp.is_dir():
            if fp.name == "locales":
                for loc in fp.iterdir():
                    if loc.name in KEEP_LOCALES and loc.is_file():
                        target = dst / "locales" / loc.name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(loc, target)
                        stats["copied"] += 1
                        stats["bytes"] += loc.stat().st_size
            # 其余目录（resources / static / data / backup）不从旧包复制
            continue
        if _excluded_file(fp.name):
            stats["skipped_backup"] += 1
            continue
        if fp.suffix.lower() not in RUNTIME_SUFFIX:
            stats["skipped_material"] += 1
            continue
        target = dst / fp.name
        shutil.copy2(fp, target)
        stats["copied"] += 1
        stats["bytes"] += fp.stat().st_size


def inject_dist(dist: Path, dst: Path, stats: dict) -> None:
    """把新打包产物注入干净包。"""
    core = dst / "resources" / "core"
    core.mkdir(parents=True, exist_ok=True)

    # 壳 asar
    asar = dist / "app.asar"
    if asar.exists():
        shutil.copy2(asar, dst / "resources" / "app.asar")
        stats["copied"] += 1
        stats["bytes"] += asar.stat().st_size

    # 后端 onedir：SevenStarsBackend.exe + _internal
    be = dist / "SevenStarsBackend"
    be_exe = be / "SevenStarsBackend.exe"
    be_internal = be / "_internal"
    if be_exe.exists():
        shutil.copy2(be_exe, core / "SevenStarsBackend.exe")
        stats["copied"] += 1
        stats["bytes"] += be_exe.stat().st_size
    if be_internal.exists():
        shutil.copytree(be_internal, core / "_internal")
        for f in (core / "_internal").rglob("*"):
            if f.is_file():
                stats["copied"] += 1
                stats["bytes"] += f.stat().st_size

    # picker 守护
    picker = dist / "picker_daemon.exe"
    if picker.exists():
        shutil.copy2(picker, core / "picker_daemon.exe")
        stats["copied"] += 1
        stats["bytes"] += picker.stat().st_size


def assemble(src: Path, dist: Path, dst: Path) -> dict:
    stats = {"copied": 0, "skipped_material": 0, "skipped_backup": 0, "bytes": 0}
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)

    copy_runtime(src, dst, stats)
    inject_dist(dist, dst, stats)

    for sub in MATERIAL_DIRS:
        (dst / sub).mkdir(parents=True, exist_ok=True)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=r"E:\七星启动器")
    ap.add_argument("--dist", default=str(Path(__file__).resolve().parents[2] / "desktop" / "dist"))
    ap.add_argument("--dst", default=str(Path(__file__).resolve().parents[2] / "dist-clean"))
    args = ap.parse_args()

    src, dist, dst = Path(args.src), Path(args.dist), Path(args.dst)
    if not src.exists():
        print(f"源运行包不存在：{src}")
        return 1
    if not dist.exists():
        print(f"新打包产物目录不存在：{dist}")
        return 1

    stats = assemble(src, dist, dst)
    print(f"干净包输出：{dst}")
    print(f"复制文件：{stats['copied']} 个；剔除素材：{stats['skipped_material']}；"
          f"剔除备份/日志：{stats['skipped_backup']}")
    print(f"产物体积：{stats['bytes'] / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
