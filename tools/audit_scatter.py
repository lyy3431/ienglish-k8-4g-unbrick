"""Audit a scatter file block-by-block: which partitions will actually be written.

Guards the safety red line: only `boot` may be downloadable.
"""
import re
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else r"D:\SPFlashTool\LF808_BOOTADB2_scatter.txt"
EXPECT = sys.argv[2] if len(sys.argv) > 2 else "boot"

lines = open(PATH, encoding="utf-8").read().split("\n")

blocks = []
cur = None
for ln in lines:
    if ln.startswith("- partition_index:"):
        cur = []
        blocks.append(cur)
    elif cur is not None:
        cur.append(ln)

print("scatter : %s" % PATH)
print("blocks  : %d" % len(blocks))
print()

res = {}
for b in blocks:
    name = flag = fn = None
    for ln in b:
        m = re.match(r"\s*partition_name:\s*(\S+)", ln)
        if m:
            name = m.group(1)
            continue
        m = re.match(r"\s*is_download:\s*(\S+)", ln)
        if m:
            flag = m.group(1)
            continue
        m = re.match(r"\s*file_name:\s*(\S+)", ln)
        if m:
            fn = m.group(1)
    res[name] = (flag, fn)

WATCH = ["preloader", "lk", "nvram", "userdata", "system", "cache",
         "recovery", "boot", "logo", "tee1", "seccfg", "proinfo", "para"]
for n in WATCH:
    if n in res:
        print("  %-10s is_download=%-6s file=%s" % (n, res[n][0], res[n][1]))
    else:
        print("  %-10s (not in this scatter)" % n)

print()
dl = sorted(n for n, (f, fn) in res.items() if f == "true")
print("DOWNLOAD SET = %r" % dl)

if dl != [EXPECT]:
    print("!! UNEXPECTED download set, do NOT flash this scatter")
    sys.exit(1)
print("OK: only %r is downloadable" % EXPECT)
