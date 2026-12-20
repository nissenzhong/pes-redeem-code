# -*- coding: utf-8 -*-
"""One-file Windows build for 实况足球兑换码 (PyInstaller).

Run from the project root with Python 3.12:
    python -m pip install -r requirements-build.txt
    python tools\\make_onefile.py
Output: dist\\实况足球兑换码.exe
The executable bundles the Python runtime, Tk, pywin32, comtypes and uiautomation
(including its native DLLs). It writes progress/logs beside the exe itself.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import sys

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
TOOLS = Path(__file__).resolve().parent / "build"
NAME = "实况足球兑换码"
DIST = ROOT / "dist"
WORK = TOOLS / "build"
VERSION_FILE = ROOT / "tools" / "version_info.txt"


def make_icon() -> Path:
    """Draw a simple, readable tray/app icon (blue rounded square + 足球 + 票券)."""
    from PIL import Image, ImageDraw, ImageFont

    ico = ROOT / "build" / "app.ico"
    ico.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    scale = 4
    big = size * scale
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = 12 * scale
    radius = 54 * scale
    # Soft shadow
    d.rounded_rectangle((pad, pad + 8 * scale, big - pad, big - pad + 8 * scale), radius, fill=(11, 35, 58, 90))
    d.rounded_rectangle((pad, pad, big - pad, big - pad), radius, fill=(22, 93, 166, 255))
    # Pitch-style diagonal bands
    d.polygon([(big - 82 * scale, 18 * scale), (big - 18 * scale, 18 * scale), (big - 18 * scale, 110 * scale)], fill=(37, 126, 206, 255))
    # Soccer ball
    cx, cy, rr = 108 * scale, 108 * scale, 62 * scale
    d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=(250, 250, 250, 255), outline=(214, 224, 235, 255), width=3 * scale)
    # black pentagon centre and spokes
    import math
    pts = [(cx + math.cos(math.radians(-90 + i * 72)) * 24 * scale, cy + math.sin(math.radians(-90 + i * 72)) * 24 * scale) for i in range(5)]
    d.polygon(pts, fill=(23, 53, 86, 255))
    for i in range(5):
        ang = math.radians(-90 + i * 72 + 36)
        x1, y1 = cx + math.cos(ang) * 46 * scale, cy + math.sin(ang) * 46 * scale
        x2, y2 = cx + math.cos(ang) * 62 * scale, cy + math.sin(ang) * 62 * scale
        d.line((x1, y1, x2, y2), fill=(23, 53, 86, 255), width=6 * scale)
    # Ticket badge bottom-right with "兑"
    bx, by, bs = 165 * scale, 164 * scale, 70 * scale
    d.rounded_rectangle((bx - bs // 2, by - bs // 2, bx + bs // 2, by + bs // 2), 18 * scale, fill=(255, 198, 21, 255))
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 42 * scale)
        bbox = d.textbbox((0, 0), "兑", font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text((bx - tw / 2 - bbox[0], by - th / 2 - bbox[1]), "兑", font=font, fill=(20, 45, 74, 255))
    except Exception:
        pass
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    im.save(ico, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    return ico


def write_version_file() -> Path:
    text = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0), prodvers=(1, 0, 0, 0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([StringTable('080404b0', [
      StringStruct('CompanyName', '个人工具 · 非官方'),
      StringStruct('FileDescription', '实况足球公众号礼包码批量兑换'),
      StringStruct('FileVersion', '1.0.0'),
      StringStruct('InternalName', 'pes-redeem'),
      StringStruct('OriginalFilename', '实况足球兑换码.exe'),
      StringStruct('ProductName', '实况足球兑换码'),
      StringStruct('ProductVersion', '1.0.0')
    ])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""
    VERSION_FILE.write_text(text, encoding="utf-8")
    return VERSION_FILE


def main() -> int:
    ico = make_icon()
    ver = write_version_file()
    if DIST.exists():
        shutil.rmtree(DIST)
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True, exist_ok=True)
    (ROOT / "build" / "spec").mkdir(parents=True, exist_ok=True)
    args = [
        str(ROOT / "pes_redeem_gui.py"),
        "--name", NAME,
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--icon", str(ico),
        "--version-file", str(ver),
        "--distpath", str(DIST),
        "--workpath", str(WORK),
        "--specpath", str(ROOT / "build"),
        "--paths", str(ROOT),
        "--collect-submodules", "comtypes",
        "--collect-submodules", "comtypes.gen",
        "--collect-binaries", "uiautomation",
        "--collect-binaries", "pywin32_system32",
        "--collect-submodules", "win32",
        "--hidden-import", "win32api",
        "--hidden-import", "win32con",
        "--hidden-import", "win32gui",
        "--hidden-import", "win32process",
        "--hidden-import", "win32clipboard",
        "--hidden-import", "win32ui",
        "--hidden-import", "pywintypes",
        "--hidden-import", "comtypes.stream",
        "--hidden-import", "comtypes.typeinfo",
        "--hidden-import", "comtypes.automation",
        "--exclude-module", "PyInstaller",
        "--exclude-module", "pytest",
        "--exclude-module", "numpy",
        "--exclude-module", "pandas",
        "--log-level", "WARN",
    ]
    import comtypes
    gen = Path(comtypes.__file__).resolve().parent / "gen"
    if gen.is_dir():
        args += ["--add-data", f"{gen};comtypes\\gen"]
    print("PyInstaller args:\n", args, flush=True)
    PyInstaller.__main__.run(args)
    exe = DIST / (NAME + ".exe")
    if not exe.exists():
        print("BUILD FAILED: exe missing", file=sys.stderr)
        return 1
    print("BUILT", exe, exe.stat().st_size, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
