"""Verify system_adb.img differs from the original backup ONLY in build.prop.

Checks:
 1. Ienglish.apk inode size + first bytes still the original 50,385,050-byte APK
 2. /app/Ienglish/oat/arm/Ienglish.odex dirent still present with original size
 3. build.prop size == 7562 and contains the 3 ADB lines
 4. whole-image diff: byte ranges that differ between backup and system_adb.img
    must all fall inside the build.prop data block.
"""
import struct
import hashlib

ORIG = r"D:\mtkclient\backup_full\system_spft.img"
NEW = r"D:\SPFlashTool\system_adb.img"

BP_INODE = 448
APK_INODE = 115
ODEX_INODE = 118


def load(path):
    return open(path, "rb")


def make_reader(path):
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

    def size_of(inode):
        return u32(inode, 4) | (u32(inode, 108) << 32)

    def read_file(num):
        inode = read_inode(num)
        sz = size_of(inode)
        buf = bytearray()
        for lb, pb, cnt, uninit in extents_of(inode):
            if uninit:
                buf.extend(b"\0" * (cnt * BS))
            else:
                f.seek(pb * BS)
                buf.extend(f.read(cnt * BS))
        return bytes(buf[:sz])

    return dict(f=f, BS=BS, read_inode=read_inode, extents_of=extents_of,
                size_of=size_of, read_file=read_file)


print("=== 1/2. Ienglish.apk and odex untouched? ===")
for label, path in (("orig", ORIG), ("new ", NEW)):
    r = make_reader(path)
    apk_in = r["read_inode"](APK_INODE)
    apk_sz = r["size_of"](apk_in)
    odex_in = r["read_inode"](ODEX_INODE)
    odex_sz = r["size_of"](odex_in)
    head = r["read_file"](APK_INODE)[:4]
    print("%s  apk size=%d head=%s   odex size=%d" % (label, apk_sz, head.hex(), odex_sz))
    r["f"].close()

print()
print("=== 3. build.prop ===")
r = make_reader(NEW)
bp = r["read_file"](BP_INODE)
print("size:", len(bp))
for key in (b"ro.debuggable=1", b"ro.adb.secure=0", b"persist.sys.usb.config=adb,mtp"):
    print("  contains %-34s : %s" % (key.decode(), key in bp))
print("  contains persist.service.adb.enable (should be False):",
      b"persist.service.adb.enable" in bp)

# physical byte range of build.prop data block
bp_in = r["read_inode"](BP_INODE)
ranges = [(pb * r["BS"], cnt * r["BS"]) for lb, pb, cnt, uninit in r["extents_of"](bp_in)]
print("  build.prop physical ranges:", [(hex(a), hex(b)) for a, b in ranges])
# inode table range (size field changed)
ipg_off = None
r["f"].close()

print()
print("=== 4. whole-image diff (must be confined to build.prop block + its inode) ===")
a = open(ORIG, "rb")
b = open(NEW, "rb")
CH = 8 * 1024 * 1024
off = 0
diff_ranges = []
while True:
    ba = a.read(CH)
    bb = b.read(CH)
    if not ba and not bb:
        break
    n = min(len(ba), len(bb))
    if ba[:n] != bb[:n]:
        # find exact differing offsets
        for i in range(n):
            if ba[i] != bb[i]:
                diff_ranges.append(off + i)
    off += n
a.close()
b.close()
if not diff_ranges:
    print("NO DIFFERENCE AT ALL - patch did not apply?!")
else:
    # group into contiguous ranges
    groups = []
    s = p = diff_ranges[0]
    for x in diff_ranges[1:]:
        if x == p + 1:
            p = x
        else:
            groups.append((s, p))
            s = p = x
    groups.append((s, p))
    print("differing byte ranges (%d groups, %d bytes total):"
          % (len(groups), sum(e - s + 1 for s, e in groups)))
    for s, e in groups:
        inside = any(s >= rs and e < rs + rl for rs, rl in ranges)
        print("  0x%X - 0x%X  (%d bytes)  inside build.prop data block: %s"
              % (s, e, e - s + 1, inside))
print()
print("DONE")
