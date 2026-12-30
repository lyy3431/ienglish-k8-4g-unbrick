"""Build a scatter that downloads ONLY the patched boot image.

Everything else keeps is_download: false, so a Download Only run cannot touch
preloader / lk / nvram / userdata / system.
"""
import re
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else r"D:\SPFlashTool\LF808_MT6737M_scatter.txt"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\SPFlashTool\LF808_BOOTADB_scatter.txt"
IMG = sys.argv[3] if len(sys.argv) > 3 else r"D:\SPFlashTool\boot_adb.img"
TARGET = "boot"

text = open(SRC, "r", encoding="utf-8").read()
lines = text.split("\n")

blocks = []
cur = None
head = []
for ln in lines:
    if ln.startswith("- partition_index:"):
        cur = [ln]
        blocks.append(cur)
    elif cur is None:
        head.append(ln)
    else:
        cur.append(ln)

if not blocks:
    raise SystemExit("no partition blocks found")

found = False
for b in blocks:
    name = None
    for ln in b:
        m = re.match(r"\s*partition_name:\s*(\S+)", ln)
        if m:
            name = m.group(1)
            break
    is_target = (name == TARGET)
    if is_target:
        found = True
    for i, ln in enumerate(b):
        if re.match(r"\s*file_name:", ln):
            b[i] = "  file_name: %s" % (IMG if is_target else "NONE")
        elif re.match(r"\s*is_download:", ln):
            b[i] = "  is_download: %s" % ("true" if is_target else "false")

if not found:
    raise SystemExit("partition %r not found in scatter" % TARGET)

out = "\n".join(head + [ln for b in blocks for ln in b])
with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(out)

print("wrote", OUT)
print("blocks:", len(blocks))
dl = []
for b in blocks:
    name = None
    flag = None
    for ln in b:
        m = re.match(r"\s*partition_name:\s*(\S+)", ln)
        if m:
            name = m.group(1)
        m2 = re.match(r"\s*is_download:\s*(\S+)", ln)
        if m2:
            flag = m2.group(1)
    if flag == "true":
        dl.append(name)
print("downloadable partitions:", dl)
if dl != [TARGET]:
    raise SystemExit("unexpected download set: %r" % dl)
