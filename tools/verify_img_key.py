"""Confirm the /adb_keys entry inside boot_adb2.img matches the CURRENT
~/.android/adbkey.pub byte for byte.

The ramdisk is gzip-compressed inside the boot image, so the key cannot be
found by searching the raw image -- it must be decompressed first.
"""
import os
import gzip
import hashlib
import struct
import sys

IMG = sys.argv[1] if len(sys.argv) > 1 else r"D:\SPFlashTool\boot_adb2.img"
PUB = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/.android/adbkey.pub")

fails = []
def check(name, ok, extra=""):
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, ("  " + extra) if extra else ""))
    if not ok:
        fails.append(name)

d = open(IMG, "rb").read()
ks = struct.unpack_from("<I", d, 0x08)[0]
rs = struct.unpack_from("<I", d, 0x10)[0]
ps = struct.unpack_from("<I", d, 0x24)[0]
def pg(n):
    return (n + ps - 1) // ps * ps
ro = ps + pg(ks)
raw = gzip.decompress(d[ro:ro + rs])
print("image      : %s" % IMG)
print("ramdisk raw: %d bytes" % len(raw))

pub = open(PUB, "rb").read().replace(b"\r\n", b"\n")
if not pub.endswith(b"\n"):
    pub += b"\n"
print("adbkey.pub : %d bytes  sha256 %s" % (len(pub), hashlib.sha256(pub).hexdigest()))
print()

# walk the cpio
pos = 0
found = None
count = 0
while pos + 110 <= len(raw):
    if raw[pos:pos + 6] != b"070701":
        break
    hdr = raw[pos:pos + 110]
    filesize = int(hdr[54:62], 16)
    namesize = int(hdr[94:102], 16)
    no = pos + 110
    name = raw[no:no + namesize - 1].decode("utf-8", "replace")
    do = (no + namesize + 3) & ~3
    body = raw[do:do + filesize]
    count += 1
    if name.lstrip("./") == "adb_keys":
        found = (name, body)
    pos = (do + filesize + 3) & ~3
    if name == "TRAILER!!!":
        break

print("cpio entries: %d" % count)
check("adb_keys entry present", found is not None)
if found:
    name, body = found
    print("  entry name : %r" % name)
    print("  entry size : %d bytes" % len(body))
    print("  sha256     : %s" % hashlib.sha256(body).hexdigest())
    check("entry body == current adbkey.pub", body == pub,
          "img %d vs pub %d" % (len(body), len(pub)))
    check("single line", body.count(b"\n") == 1)

print()
if fails:
    print("FAILED: %s" % fails)
    sys.exit(1)
print("OK: image carries the CURRENT adbkey.pub -- flash it and this PC is authorised")
