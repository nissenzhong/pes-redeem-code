# -*- coding: utf-8 -*-
"""Assemble final public release assets from the sanitized rebuilt exe."""
from pathlib import Path
import hashlib
import shutil
import zipfile

stage = Path(r"D:\Users\nissen\Documents\deepseek-harness\工作区1\pes-open-build")
pub = Path(r"D:\Users\nissen\Documents\deepseek-harness\工作区1\pes-redeem-publish")
build = Path(r"D:\Users\nissen\Documents\deepseek-harness\工作区1\pes-source-release")
if build.exists():
    shutil.rmtree(build)
folder = build / "folder"
folder.mkdir(parents=True)
exe = folder / "实况足球兑换码.exe"
shutil.copy2(stage / "dist" / "实况足球兑换码.exe", exe)
shutil.copy2(pub / "USAGE-zh-CN.txt", folder / "使用说明.txt")
shutil.copy2(pub / "USAGE-zh-CN.txt", build / "USAGE-zh-CN.txt")
# Make a zip with exact names and no parent folder wrapper
zip_path = build / "PES-Redeem-Code-v1.0.0-win64.zip"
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
(build / "SHA256SUMS.txt").write_text(f"{eh}  PES-Redeem-Code-v1.0.0-win64.exe\n{zh}  PES-Redeem-Code-v1.0.0-win64.zip\n", encoding="utf-8", newline="\n")

readme = (stage / "README.md").read_text(encoding="utf-8")
readme = readme.replace("25,838,260", f"{es:,}").replace("25,510,105", f"{zs:,}")
readme = readme.replace("c7bde58d6e4e496073e440c06fbcc0e9aee70408eb48d5930ff90815127fc6b2", eh)
readme = readme.replace("0b7df5158db652ddf731296785add013f866957f5269fad21bd1e20c30ea7dfc", zh)
readme = readme.replace("（约 25.5 MB）", f"（约 {zs / 1048576:.1f} MB）").replace("约 25.8 MB", f"约 {es / 1048576:.1f} MB")
assert zh in readme and eh in readme and f"{es:,}" in readme
if "## 许可证" not in readme:
    readme = readme.replace("---\n\n非官方个人项目。", "## 许可证\n\n[MIT License](LICENSE) —— 可以查看、修改、再分发；按“现状”提供，不附带任何担保。\n\n---\n\n非官方个人项目。")
(stage / "README.md").write_text(readme, encoding="utf-8", newline="\n")
(build / "README.md").write_text(readme, encoding="utf-8", newline="\n")
print("wrote checksums and README")
