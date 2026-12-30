"""Create a restore scatter that points system -> the untouched original backup.

Avoids copying the 2.5GB backup by using an absolute path in file_name.
"""
import re

SRC = r"D:\SPFlashTool\LF808_MT6737M_scatter.txt"
DST = r"D:\SPFlashTool\LF808_RESTORE_scatter.txt"
RESTORE_IMG = r"D:\mtkclient\backup_full\system_spft.img"

text = open(SRC, "r", encoding="utf-8").read()

# locate the system partition block and replace its file_name
lines = text.splitlines()
out = []
in_system = False
replaced = 0
for ln in lines:
    stripped = ln.strip()
    if stripped.startswith("partition_name:"):
        in_system = stripped.split(":", 1)[1].strip() == "system"
    if in_system and stripped.startswith("file_name:"):
        indent = ln[: len(ln) - len(ln.lstrip())]
        out.append("%sfile_name: %s" % (indent, RESTORE_IMG))
        replaced += 1
        continue
    out.append(ln)

if replaced != 1:
    raise SystemExit("expected exactly 1 system file_name, replaced %d" % replaced)

open(DST, "w", encoding="utf-8", newline="\n").write("\n".join(out) + "\n")

print("wrote", DST)
print("replaced system file_name ->", RESTORE_IMG)
print()
print("--- verify: system block in restore scatter ---")
txt = open(DST, "r", encoding="utf-8").read()
m = re.search(r"partition_name: system\n(?:.*\n){0,12}", txt)
print(m.group(0) if m else "system block not found")
print()
print("--- backup integrity ---")
import hashlib
import os
p = RESTORE_IMG
print("path :", p)
print("size :", os.path.getsize(p), "bytes")
h = hashlib.md5()
with open(p, "rb") as f:
    while True:
        b = f.read(8 * 1024 * 1024)
        if not b:
            break
        h.update(b)
print("md5  :", h.hexdigest())
