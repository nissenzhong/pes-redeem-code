# -*- coding: utf-8 -*-
"""Assemble v1.0.1 public release assets from the rebuilt, updated exe."""
from pathlib import Path
import hashlib
import shutil
import zipfile

stage = Path(r"D:\Users\nissen\Documents\deepseek-harness\工作区1\pes-open-build")
pub = Path(r"D:\Users\nissen\Documents\deepseek-harness\工作区1\pes-redeem-publish")
build = Path(r"D:\Users\nissen\Documents\deepseek-harness\工作区1\pes-source-release")
SHARE = Path(r"D:\桌面1\game\实况\实况足球兑换码-分享版")
if build.exists():
    shutil.rmtree(build)
folder = build / "folder"
folder.mkdir(parents=True)
exe = folder / "实况足球兑换码.exe"
shutil.copy2(stage / "dist" / "实况足球兑换码.exe", exe)
shutil.copy2(pub / "USAGE-zh-CN.txt", folder / "使用说明.txt")
shutil.copy2(pub / "USAGE-zh-CN.txt", build / "USAGE-zh-CN.txt")
zip_path = build / "PES-Redeem-Code-v1.0.1-win64.zip"
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for p in (exe, folder / "使用说明.txt"):
        z.write(p, p.name)

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

eh, zh = sha(exe), sha(zip_path)
es, zs = exe.stat().st_size, zip_path.stat().st_size
print("EXE sha", eh, "size", es)
print("ZIP sha", zh, "size", zs)
(build / "SHA256SUMS.txt").write_text(f"{eh}  PES-Redeem-Code-v1.0.1-win64.exe\n{zh}  PES-Redeem-Code-v1.0.1-win64.zip\n", encoding="utf-8", newline="\n")

readme = (pub / "README.md").read_text(encoding="utf-8")
# Version/paths/files
readme = readme.replace("PES-Redeem-Code-v1.0.0-win64", "PES-Redeem-Code-v1.0.1-win64")
readme = readme.replace("v1.0.0", "v1.0.1").replace("2026-12-20。", "2026-12-26。")
# sizes and old hashes
readme = readme.replace("约 24.3 MB", f"约 {zs / 1048576:.1f} MB").replace("约 24.6 MB", f"约 {es / 1048576:.1f} MB")
readme = readme.replace("25,837,220", f"{es:,}").replace("25,508,395", f"{zs:,}")
readme = readme.replace("eac8391e9241cc682453c3ec5aa033db704d5de014c67678ef7fdf0b6173aafb", eh)
readme = readme.replace("f5b04dda8a580ba16dd753544c9157d73e6a57809ee5632121f30c531bf54ab7", zh)
# parsing wording
readme = readme.replace("只识别 8–20 位、同时含大写字母和数字的大写兑换码，中文说明自动忽略，重复码自动去重。", "只识别 8–20 位的大写兑换码（纯大写字母或含数字都可以，像 BDGSFDMBHWB 这种纯字母码也能识别），中文说明自动忽略，重复码自动去重。")
# changelog insert before 已实测
if "## 更新记录" not in readme:
    readme = readme.replace("## 已实测范围与边界", "## 更新记录\n\n- **v1.0.1（2026-12-26）**：修复解析规则过窄的问题。之前要求码里必须同时有数字，导致纯大写字母的 11 位兑换码（如 `BDGSFDMBHWB`）被当成说明文字漏掉；现在纯大写字母码和含数字码都能识别。常见英文全大写说明词仍会忽略。新增 4 项解析回归测试（共 29 项）。\n- **v1.0.0（2026-12-20）**：首个公开版本，通讯录→搜索《实况足球》→私信→发『兑换码』触发→逐条发码→识别回复。\n\n## 已实测范围与边界")
(pub / "README.md").write_text(readme, encoding="utf-8", newline="\n")
(build / "README.md").write_text(readme, encoding="utf-8", newline="\n")
# local share dir
if SHARE.exists():
    for old in SHARE.glob("*.exe"):
        old.unlink()
    shutil.copy2(exe, SHARE / "实况足球兑换码.exe")
    shutil.copy2(folder / "使用说明.txt", SHARE / "使用说明.txt")
    oldzip = SHARE.parent / "实况足球兑换码-分享版.zip"
    if oldzip.exists(): oldzip.unlink()
    with zipfile.ZipFile(oldzip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in (SHARE / "实况足球兑换码.exe", SHARE / "使用说明.txt"):
            z.write(p, p.name)
print("updated README, share folder and zip")
