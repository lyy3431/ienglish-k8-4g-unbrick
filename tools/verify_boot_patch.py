"""Verify the repacked boot image against the original backup.

Checks:
  1. header fields sane, image size == partition size
  2. kernel blob byte-identical
  3. tail (device tree / padding after ramdisk) byte-identical
  4. ramdisk re-parses, and the two patched files contain the expected lines
  5. no other cpio entry changed
"""
import gzip
import os
import struct
import sys

ORIG = sys.argv[1] if len(sys.argv) > 1 else r"D:\mtkclient\backup_full\boot_full.bin"
NEW = sys.argv[2] if len(sys.argv) > 2 else r"D:\SPFlashTool\boot_adb.img"

a = open(ORIG, "rb").read()
b = open(NEW, "rb").read()

ok = True


def check(label, cond, extra=""):
    global ok
    if not cond:
        ok = False
    print("[%s] %s %s" % ("OK" if cond else "FAIL", label, extra))


check("image size identical", len(a) == len(b), "%d vs %d" % (len(a), len(b)))
check("magic ANDROID!", b[:8] == b"ANDROID!")


def parse(d):
    ks, ka = struct.unpack_from("<II", d, 0x08)
    rs, ra = struct.unpack_from("<II", d, 0x10)
    ss, sa = struct.unpack_from("<II", d, 0x18)
    ps = struct.unpack_from("<I", d, 0x24)[0]
    hv = struct.unpack_from("<I", d, 0x28)[0]

    def pg(n):
        return (n + ps - 1) // ps * ps

    koff = ps
    roff = koff + pg(ks)
    soff = roff + pg(rs)
    toff = soff + pg(ss)
    return dict(ks=ks, ka=ka, rs=rs, ra=ra, ss=ss, ps=ps, hv=hv,
                koff=koff, roff=roff, soff=soff, toff=toff,
                kernel=d[koff:koff + pg(ks)],
                ramdisk=d[roff:roff + rs],
                tail=d[toff:])


pa = parse(a)
pb = parse(b)

check("page_size unchanged", pa["ps"] == pb["ps"], str(pb["ps"]))
check("header_version unchanged", pa["hv"] == pb["hv"], str(pb["hv"]))
check("kernel_size unchanged", pa["ks"] == pb["ks"], str(pb["ks"]))
check("kernel_addr unchanged", pa["ka"] == pb["ka"], hex(pb["ka"]))
check("ramdisk_addr unchanged", pa["ra"] == pb["ra"], hex(pb["ra"]))
check("second_size unchanged", pa["ss"] == pb["ss"], str(pb["ss"]))
check("kernel blob identical", pa["kernel"] == pb["kernel"],
      "%d bytes" % len(pb["kernel"]))
ta, tb = pa["tail"], pb["tail"]
# the new ramdisk is one page smaller, so the tail starts 4096 bytes earlier and
# the image is zero-padded back to partition size at the very end.
tail_same = tb[:len(ta)] == ta
pad_zero = all(x == 0 for x in tb[len(ta):])
check("tail blob identical (+ zero pad at end)", tail_same and pad_zero,
      "tail %d bytes, extra pad %d bytes all zero=%s" % (len(ta), len(tb) - len(ta), pad_zero))
check("ramdisk size updated", pa["rs"] != pb["rs"],
      "%d -> %d" % (pa["rs"], pb["rs"]))


def cpio(raw):
    out = []
    pos = 0
    while pos + 110 <= len(raw):
        if raw[pos:pos + 6] != b"070701":
            raise SystemExit("bad cpio magic at %d" % pos)
        hdr = raw[pos:pos + 110]
        ns = int(hdr[94:102], 16)
        fs = int(hdr[54:62], 16)
        no = pos + 110
        name = raw[no:no + ns - 1].decode("utf-8", "replace")
        do = (no + ns + 3) & ~3
        body = raw[do:do + fs]
        out.append((name, body))
        pos = (do + fs + 3) & ~3
        if name == "TRAILER!!!":
            break
    return out


ea = dict((n.lstrip("./"), v) for n, v in cpio(gzip.decompress(pa["ramdisk"])))
eb = dict((n.lstrip("./"), v) for n, v in cpio(gzip.decompress(pb["ramdisk"])))

check("cpio entry set identical", set(ea) == set(eb),
      "%d entries" % len(eb))

changed = sorted(k for k in ea if ea[k] != eb[k])
check("only the 2 intended files changed", changed == ["default.prop", "init.mt6735.usb.rc"],
      str(changed))

dp = eb["default.prop"].decode("utf-8")
check("default.prop ro.adb.secure=0", "ro.adb.secure=0" in dp)
check("default.prop no ro.adb.secure=1", "ro.adb.secure=1" not in dp)
check("default.prop persist.sys.usb.config=mtp,adb",
      "persist.sys.usb.config=mtp,adb" in dp)
check("default.prop no plain mtp persist",
      "\npersist.sys.usb.config=mtp\n" not in dp)
check("default.prop NOT debuggable", "ro.debuggable=1" not in dp)

ur = eb["init.mt6735.usb.rc"].decode("utf-8")
check("usb rc has enforcement trigger",
      "on property:sys.usb.state=mtp\n    setprop sys.usb.config mtp,adb" in ur)
check("usb rc still has mtp,adb gadget trigger",
      "on property:sys.usb.config=mtp,adb\n" in ur)
check("usb rc unchanged apart from appended block",
      ur.startswith(ea["init.mt6735.usb.rc"].decode("utf-8")))

print()
print("RESULT:", "ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
