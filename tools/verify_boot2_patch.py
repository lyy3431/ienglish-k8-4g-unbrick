"""Independently verify boot_adb2.img by reading it back from disk.

Checks:
  1. file size == partition size (16 MiB), ANDROID! magic, header fields
  2. kernel blob byte-identical to boot_full.bin
  3. tail (dt/second) blob byte-identical to boot_full.bin
  4. cpio archive parses, entry count is original + 1
  5. exactly the expected entries changed vs the original ramdisk
  6. adb_keys exists, is 0644, and equals the host adbkey.pub
  7. default.prop has ro.adb.secure=0 and persist.sys.usb.config=mtp,adb
     and does NOT contain ro.debuggable=1
  8. init.mt6735.usb.rc carries the mtp -> mtp,adb enforcement trigger
  9. no other .rc/.prop file differs

Usage:
    python verify_boot2_patch.py <new.img> <orig.bin> <adbkey.pub>
"""
import os
import gzip
import struct
import sys

NEW = sys.argv[1] if len(sys.argv) > 1 else r"D:\SPFlashTool\boot_adb2.img"
ORIG = sys.argv[2] if len(sys.argv) > 2 else r"D:\mtkclient\backup_full\boot_full.bin"
PUB = sys.argv[3] if len(sys.argv) > 3 else os.path.expanduser("~/.android/adbkey.pub")

fails = []
def check(name, ok, extra=""):
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, ("  " + extra) if extra else ""))
    if not ok:
        fails.append(name)


def load(path):
    d = open(path, "rb").read()
    ks = struct.unpack_from("<I", d, 0x08)[0]
    rs = struct.unpack_from("<I", d, 0x10)[0]
    ss = struct.unpack_from("<I", d, 0x18)[0]
    ps = struct.unpack_from("<I", d, 0x24)[0]
    hv = struct.unpack_from("<I", d, 0x28)[0]

    def pg(n):
        return (n + ps - 1) // ps * ps

    ko = ps
    ro = ko + pg(ks)
    so = ro + pg(rs)
    to = so + pg(ss)
    return dict(
        data=d, ps=ps, hv=hv, ks=ks, rs=rs, ss=ss,
        kernel=d[ko:ko + pg(ks)],
        ramdisk_gz=d[ro:ro + rs],
        # tail_off / tail are re-derived by the caller against the ORIGINAL
        # layout, because repack deliberately pads the ramdisk region back to
        # its factory page count so the trailing MTK blob keeps its offset.
        ramdisk_raw=gzip.decompress(d[ro:ro + rs]),
    )


def parse_cpio(raw):
    ents = []
    pos = 0
    while pos + 110 <= len(raw):
        if raw[pos:pos + 6] != b"070701":
            raise SystemExit("bad cpio magic at %d" % pos)
        hdr = raw[pos:pos + 110]
        def f(o):
            return int(hdr[o:o + 8], 16)
        mode = f(14)
        filesize = f(54)
        namesize = f(94)
        no = pos + 110
        name = raw[no:no + namesize - 1].decode("utf-8", "replace")
        do = (no + namesize + 3) & ~3
        body = raw[do:do + filesize]
        ents.append((name, mode, body))
        pos = (do + filesize + 3) & ~3
        if name == "TRAILER!!!":
            break
    return ents


new = load(NEW)
orig = load(ORIG)

print("=" * 72)
print("VERIFY  %s" % NEW)
print("=" * 72)

check("file size == 16777216", len(new["data"]) == 16777216,
      "got %d" % len(new["data"]))
check("ANDROID! magic", new["data"][:8] == b"ANDROID!")
check("page_size == 2048", new["ps"] == 2048, "got %d" % new["ps"])
check("header_version == 0", new["hv"] == 0, "got %d" % new["hv"])
check("kernel_size unchanged", new["ks"] == orig["ks"],
      "%d vs %d" % (new["ks"], orig["ks"]))
check("kernel blob byte-identical", new["kernel"] == orig["kernel"])

# Tail (MTK appended blob) must keep its FACTORY offset.  repack pads the
# ramdisk region back to the original page count, so compute the expected
# offset from the ORIGINAL header, not from the new ramdisk_size.
def pg(n, ps):
    return (n + ps - 1) // ps * ps

factory_tail_off = (orig["ps"]
                    + pg(orig["ks"], orig["ps"])
                    + pg(orig["rs"], orig["ps"])
                    + pg(orig["ss"], orig["ps"]))
new_tail = new["data"][factory_tail_off:]
orig_tail = orig["data"][factory_tail_off:]
check("tail blob byte-identical at factory offset 0x%X" % factory_tail_off,
      new_tail == orig_tail,
      "%d bytes" % len(new_tail))

# The padding between the end of the new gzip ramdisk and the factory tail
# offset must be all zeros.
new_ramdisk_end = (new["ps"]
                   + pg(new["ks"], new["ps"])
                   + new["rs"])
pad = new["data"][new_ramdisk_end:factory_tail_off]
check("ramdisk padding all zero", pad == b"\x00" * len(pad),
      "%d bytes" % len(pad))

ne = parse_cpio(new["ramdisk_raw"])
oe = parse_cpio(orig["ramdisk_raw"])
check("cpio parses, entries orig+1", len(ne) == len(oe) + 1,
      "new %d vs orig %d" % (len(ne), len(oe)))

nm = {n: (m, b) for n, m, b in ne}
om = {n: (m, b) for n, m, b in oe}

added = sorted(set(nm) - set(om))
removed = sorted(set(om) - set(nm))
changed = sorted(n for n in set(nm) & set(om) if nm[n][1] != om[n][1])

check("no entries removed", removed == [], "removed=%r" % removed)
check("exactly one entry added == ['adb_keys']", added == ["adb_keys"],
      "added=%r" % added)
check("exactly two entries changed",
      changed == ["default.prop", "init.mt6735.usb.rc"], "changed=%r" % changed)

# adb_keys content
pub = open(PUB, "rb").read().replace(b"\r\n", b"\n")
if not pub.endswith(b"\n"):
    pub += b"\n"
am, ab = nm.get("adb_keys", (0, b""))
check("adb_keys body == host adbkey.pub", ab == pub,
      "img %d vs pub %d" % (len(ab), len(pub)))
check("adb_keys mode 0644", (am & 0o7777) == 0o644, "mode=%o" % am)
check("adb_keys single line", ab.count(b"\n") == 1)

# default.prop
dp = nm["default.prop"][1].decode("utf-8")
check("default.prop ro.adb.secure=0", "ro.adb.secure=0" in dp)
check("default.prop ro.adb.secure=1 gone", "ro.adb.secure=1" not in dp)
check("default.prop persist.sys.usb.config=mtp,adb",
      "persist.sys.usb.config=mtp,adb" in dp)
check("default.prop NOT ro.debuggable=1", "ro.debuggable=1" not in dp)
check("default.prop ro.debuggable=0 kept", "ro.debuggable=0" in dp)

# init.mt6735.usb.rc
rc = nm["init.mt6735.usb.rc"][1].decode("utf-8")
check("usb.rc has mtp -> mtp,adb trigger",
      "on property:sys.usb.state=mtp" in rc and "setprop sys.usb.config mtp,adb" in rc)

# other text files untouched
textish = [n for n in om if n.endswith((".rc", ".prop")) and n not in changed]
bad = [n for n in textish if nm[n][1] != om[n][1]]
check("all other .rc/.prop files untouched", bad == [], "diff=%r" % bad)

print()
print("=" * 72)
if fails:
    print("FAILED %d check(s): %s" % (len(fails), fails))
    sys.exit(1)
print("ALL CHECKS PASSED")
print("=" * 72)
