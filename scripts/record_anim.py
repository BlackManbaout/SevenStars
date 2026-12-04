# -*- coding: utf-8 -*-
"""
品牌动画(anim)素材录制 / 转码 / 入库工具。

用途：把 Wallpaper Engine 中已经露出到桌面的场景壁纸，用 ffmpeg 录制一段循环短片，
转码为启动器品牌动画可识别的 H.264 mp4，并抽取首帧作为封面，落到 anim 素材目录。

前置条件：
  1. 已在 Wallpaper Engine 中把目标场景设为当前壁纸，并最小化其他窗口露出桌面；
  2. 本机存在可用 ffmpeg（脚本自动探测剪映 / TRAE / ShareX / PATH）。

用法（在源码根目录 .venv 或系统 python 下）：
  # 录制主屏 8 秒并入库，素材名「鸣潮绯雪」
  python scripts/record_anim.py --name 鸣潮绯雪 --seconds 8

  # 不录制，仅把已有视频转码入库（用于录屏文件已手动备好的情况）
  python scripts/record_anim.py --name 鸣潮绯雪 --input D:/tmp/raw.mkv

  # 指定素材目录 / ffmpeg（素材目录缺省取 SEVEN_STARS_ROOT/static/ico/anim）
  python scripts/record_anim.py --name 鸣潮绯雪 --anim-dir "<便携根>/static/ico/anim" --ffmpeg "%LOCALAPPDATA%/JianyingPro/Apps/<版本号>/ffmpeg.exe"
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

def _default_anim_dir() -> str:
    """与后端 ANIM_ICON_DIR 一致：<便携根>/static/ico/anim。

    便携根优先取环境变量 SEVEN_STARS_ROOT，其次 STARS_ANIM_DIR 直接给定素材目录；
    两者都没有则返回空串，由调用方要求用 --anim-dir 显式指定，避免写死本机盘符。
    """
    env_root = os.environ.get("SEVEN_STARS_ROOT", "").strip()
    if env_root:
        return os.path.join(env_root, "static", "ico", "anim")
    return os.environ.get("STARS_ANIM_DIR", "").strip()


def _list(ffmpeg: str, flag: str) -> list:
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", flag],
                             capture_output=True, text=True, timeout=30)
        return out.stdout.splitlines()
    except Exception:
        return []


def _entry(lines: list, name: str) -> bool:
    """按列表第二列精确匹配 devices/encoders/muxers 条目，避免帮助文本误命中。"""
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == name:
            return True
    return False


def _candidates(explicit: str) -> list:
    if explicit and os.path.isfile(explicit):
        return [explicit]
    local = os.environ.get("LOCALAPPDATA", "")
    cand = []
    if local:
        prog = os.path.join(local, "Programs")
        if os.path.isdir(prog):
            for app in os.listdir(prog):
                if app.upper().startswith("TRAE"):
                    cand.append(os.path.join(prog, app, "resources", "app", "bin", "ffmpeg.exe"))
        jy = os.path.join(local, "JianyingPro", "Apps")
        if os.path.isdir(jy):
            for ver in os.listdir(jy):
                cand.append(os.path.join(jy, ver, "ffmpeg.exe"))
    which = shutil.which("ffmpeg")
    if which:
        cand.append(which)
    # 去重并保留存在的文件
    seen, res = set(), []
    for c in cand:
        if c and os.path.isfile(c) and c.lower() not in seen:
            seen.add(c.lower())
            res.append(c)
    return res


def pick_ffmpeg(explicit: str):
    """返回 (recorder, transcoder, cover) 三个角色对应的 ffmpeg。

    能力实测（本机）：
      - ShareX 版：gdigrab 采集 + libx264 + png 编码器，三项俱全；
      - Trae 系：仅 libx264，无 gdigrab、无 png；
      - 剪映自带：仅 png，无 gdigrab、无 libx264。
    因此录制必须挑带 gdigrab 的，转码挑带 libx264 的，封面挑带 png+image2 的；
    有一个三项俱全的就优先复用同一个。
    """
    recorder, transcoder, cover = None, None, None
    for c in _candidates(explicit):
        enc, mux, dev = _list(c, "-encoders"), _list(c, "-muxers"), _list(c, "-devices")
        # 录制段命令里直接用 libx264 编码，故录制器必须同时具备 gdigrab 与 x264
        if recorder is None and _entry(dev, "gdigrab") and _entry(enc, "libx264"):
            recorder = c
        if transcoder is None and _entry(enc, "libx264"):
            transcoder = c
        if cover is None and _entry(enc, "png") and _entry(mux, "image2"):
            cover = c
        if recorder and transcoder and cover:
            break
    # 若存在三项俱全的，尽量让转码/封面复用录制那一个
    if recorder:
        if transcoder is None:
            transcoder = recorder
        if cover is None:
            cover = recorder
    fallback = explicit or "ffmpeg"
    return recorder, transcoder or fallback, cover or fallback


def run(cmd, timeout=300):
    print("[cmd]", " ".join('"%s"' % x if " " in x else x for x in cmd))
    subprocess.run(cmd, check=True, capture_output=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="素材名（不含扩展名），如 鸣潮绯雪")
    ap.add_argument("--seconds", type=float, default=8.0, help="录制时长（秒），默认 8")
    ap.add_argument("--input", default="", help="已有视频文件；给定则跳过录制直接转码入库")
    ap.add_argument("--anim-dir", default="", help="anim 素材目录；缺省取 SEVEN_STARS_ROOT/static/ico/anim 或 STARS_ANIM_DIR")
    ap.add_argument("--ffmpeg", default="", help="手动指定 ffmpeg.exe 路径")
    ap.add_argument("--crf", default="20", help="H.264 CRF，默认 20")
    args = ap.parse_args()

    ff_r, ff_t, ff_c = pick_ffmpeg(args.ffmpeg)
    print("录制 ffmpeg:", ff_r)
    print("转码 ffmpeg:", ff_t)
    print("封面 ffmpeg:", ff_c)
    anim_dir = args.anim_dir or _default_anim_dir()
    if not anim_dir:
        raise SystemExit("未指定素材目录：请用 --anim-dir 指定，或设置 SEVEN_STARS_ROOT / STARS_ANIM_DIR。")
    cover_dir = os.path.join(anim_dir, "cover")
    os.makedirs(anim_dir, exist_ok=True)
    os.makedirs(cover_dir, exist_ok=True)

    stem = args.name.strip() or "动画"
    out_mp4 = os.path.join(anim_dir, stem + ".mp4")
    out_cover = os.path.join(cover_dir, stem + ".png")

    raw = args.input
    tmp = None
    try:
        if not raw:
            if not ff_r or ff_r == "ffmpeg":
                raise SystemExit("未找到带 gdigrab 采集器的 ffmpeg，无法录屏；可先用 --input 指定已有视频再转码入库。")
            tmp = tempfile.NamedTemporaryFile(suffix=".mkv", delete=False)
            tmp.close()
            raw = tmp.name
            # gdigrab 抓取主屏；framerate 30，时长 seconds
            run([ff_r, "-hide_banner", "-loglevel", "error", "-y",
                 "-f", "gdigrab", "-framerate", "30", "-i", "desktop",
                 "-t", str(args.seconds), "-c:v", "libx264", "-crf", "18",
                 "-preset", "veryfast", "-pix_fmt", "yuv420p", raw])

        # 转码为启动器品牌动画通用规格：H.264 / yuv420p / 30fps / 无音频 / faststart
        run([ff_t, "-hide_banner", "-loglevel", "error", "-y", "-i", raw,
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
             "-crf", args.crf, "-preset", "medium", "-movflags", "+faststart",
             out_mp4])
        # 抽取首帧作为封面（用带 png 编码器的 ffmpeg）
        run([ff_c, "-hide_banner", "-loglevel", "error", "-y", "-i", out_mp4,
             "-vframes", "1", out_cover])

        print("\n入库完成：")
        print("  视频:", out_mp4, "(%d KB)" % (os.path.getsize(out_mp4) // 1024))
        if os.path.isfile(out_cover):
            print("  封面:", out_cover, "(%d KB)" % (os.path.getsize(out_cover) // 1024))
        print("\n随后在启动器「设置 → 桌面 → 品牌动画图标 → 从库中选择」即可选用。")
    finally:
        if tmp and os.path.isfile(tmp.name):
            os.remove(tmp.name)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        print("ffmpeg 执行失败：", e, file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print("失败：", e, file=sys.stderr)
        sys.exit(1)
