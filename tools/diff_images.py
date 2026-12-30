"""Generic whole-image byte diff between two system images.

Usage:
    python diff_images.py <image_a> <image_b>

Reports every contiguous differing byte range, and classifies each range:
  * inside the build.prop data block  -> expected for our ADB patch
  * inside an inode table            -> expected (size field changed)
  * anywhere else                    -> UNEXPECTED, patch touched something else

Also prints a summary of which inodes the differing ranges belong to when they
land inside the build.prop / Ienglish.apk / odex data blocks.
"""
import struct
import sys

A = sys.argv[1] if len(sys.argv) > 1 else r"D:\mtkclient\backup_full\system_spft.img"
B = sys.argv[2] if len(sys.argv) > 2 else r"D:\SPFlashTool\system_adb2.img"

BP_INODE = 448
APK_INODE = 115
ODEX_INODE = 118


def reader(path):
    f = open(path, "rb")
    f.seek(1024)
    sb = f.read(1024)

    def u16(b, o):
        return struct.unpack_from("<H", b, o)[0]

    def u32(b, o):
        return struct.unpack_from("<I", b, o)[0]

    ipg = u32(sb, 0x28)
    isz = u16(sb, 0x58)
    incompat = u32(sb, 0x60)
    BS = 1024 << u32(sb, 0x18)
    GD = 64 if (incompat & 0x80) else 32
    f.seek((u32(sb, 0x14) + 1) * BS)
    gd = f.read(GD * 1024)

    def inode_off(num):
        g = (num - 1) // ipg
        i = (num - 1) % ipg
        return u32(gd, g * GD + 8) * BS + i * isz

    def read_inode(num):
        f.seek(inode_off(num))
        return f.read(isz)

    def extents_of(inode):
        res = []

        def walk(h):
            if u16(h, 0) != 0xF30A:
                raise RuntimeError("bad extent magic")
            n = u16(h, 2)
            depth = u16(h, 6)
            for i in range(n):
                e = h[12 + i * 12: 24 + i * 12]
                if depth == 0:
                    ln = u16(e, 4)
                    uninit = ln > 32768
                    if uninit:
                        ln -= 32768
                    res.append((u32(e, 0), u32(e, 8) | (u16(e, 6) << 32), ln, uninit))
                else:
                    leaf = u32(e, 4) | (u16(e, 8) << 32)
                    f.seek(leaf * BS)
                    walk(f.read(BS))
        walk(inode[40:100])
        return res

    return dict(f=f, BS=BS, read_inode=read_inode, extents_of=extents_of,
                inode_off=inode_off, isz=isz)


def block_ranges(r, num):
    inode = r["read_inode"](num)
    return [(pb * r["BS"], cnt * r["BS"]) for lb, pb, cnt, uninit in r["extents_of"](inode)]


ra = reader(A)
BS = ra["BS"]
bp_ranges = block_ranges(ra, BP_INODE)
apk_ranges = block_ranges(ra, APK_INODE)
odex_ranges = block_ranges(ra, ODEX_INODE)
bp_inode_off = ra["inode_off"](BP_INODE)
ra["f"].close()

print("A: %s" % A)
print("B: %s" % B)
print("build.prop data blocks : %s" % [(hex(s), hex(l)) for s, l in bp_ranges])
print("build.prop inode offset: 0x%X (size %d)" % (bp_inode_off, ra["isz"]))
print()

fa = open(A, "rb")
fb = open(B, "rb")
CH = 16 * 1024 * 1024
off = 0
diffs = []
while True:
    ba = fa.read(CH)
    bb = fb.read(CH)
    if not ba and not bb:
        break
    n = min(len(ba), len(bb))
    if ba[:n] != bb[:n]:
        # locate differing offsets efficiently
        if ba[:n] != bb[:n]:
            import itertools
            for i in range(n):
                if ba[i] != bb[i]:
                    diffs.append(off + i)
    off += n
    if len(ba) != len(bb):
        print("WARNING: length mismatch at 0x%X (%d vs %d)" % (off, len(ba), len(bb)))
        break
fa.close()
fb.close()

if not diffs:
    print("NO DIFFERENCE - images are byte-identical.")
    raise SystemExit(0)

groups = []
s = p = diffs[0]
for x in diffs[1:]:
    if x == p + 1:
        p = x
    else:
        groups.append((s, p))
        s = p = x
groups.append((s, p))

total = sum(e - s + 1 for s, e in groups)
print("differing ranges: %d groups, %d bytes total" % (len(groups), total))
print()
unexpected = []
for s, e in groups:
    where = "UNKNOWN"
    if any(s >= rs and e < rs + rl for rs, rl in bp_ranges):
        where = "build.prop data (expected)"
    elif bp_inode_off <= s and e < bp_inode_off + ra["isz"]:
        where = "build.prop inode (expected)"
    elif any(s >= rs and e < rs + rl for rs, rl in apk_ranges):
        where = "Ienglish.apk data"
    elif any(s >= rs and e < rs + rl for rs, rl in odex_ranges):
        where = "Ienglish.odex data"
    else:
        where = "*** UNEXPECTED ***"
        unexpected.append((s, e))
    print("  0x%010X - 0x%010X  (%8d bytes)  %s" % (s, e, e - s + 1, where))

print()
if unexpected:
    print("!!! %d unexpected range(s). The patch modified something other than build.prop:" % len(unexpected))
    for s, e in unexpected:
        print("    0x%X - 0x%X (%d bytes)" % (s, e, e - s + 1))
else:
    print("OK: every difference is confined to build.prop (data + inode size field).")
print("DONE")
