"""Unpack the ramdisk out of an Android boot image and dump key init/prop files.

Why this matters
----------------
Android decides whether to start adbd and how to configure the USB gadget based
on files that live in the BOOT IMAGE RAMDISK, not in /system:

    /default.prop          ro.debuggable / ro.adb.secure / ro.secure
    /init.rc               adbd service definition + property triggers
    /init.usb.rc           sys.usb.config -> gadget functions mapping
    /init.mt*.rc           board specific overrides

Our build.prop patch only touched /system/build.prop.  If /init.usb.rc or
/init.rc forces the gadget back to plain MTP, or if adbd is only started on
specific property values, no amount of build.prop editing will ever give us ADB.

Usage:
    python unpack_boot.py D:\\mtkclient\\backup_full\\boot.bin D:\\mtkclient\\bootram
"""
import gzip
import io
import os
import struct
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else r"D:\mtkclient\backup_full\boot.bin"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\mtkclient\bootram"

data = open(SRC, "rb").read()
if data[:8] != b"ANDROID!":
    raise SystemExit("not an Android boot image (magic %r)" % data[:8])

kernel_size, kernel_addr = struct.unpack_from("<II", data, 0x08)
ramdisk_size, ramdisk_addr = struct.unpack_from("<II", data, 0x10)
second_size, second_addr = struct.unpack_from("<II", data, 0x18)
tags_addr = struct.unpack_from("<I", data, 0x20)[0]
page_size = struct.unpack_from("<I", data, 0x24)[0]
dt_size = struct.unpack_from("<I", data, 0x28)[0] if len(data) > 0x2C else 0

print("boot image   : %s (%d bytes)" % (SRC, len(data)))
print("page_size    : %d" % page_size)
print("kernel_size  : %d  addr 0x%08X" % (kernel_size, kernel_addr))
print("ramdisk_size : %d  addr 0x%08X" % (ramdisk_size, ramdisk_addr))
print("second_size  : %d" % second_size)
print("tags_addr    : 0x%08X" % tags_addr)
print("dt_size      : %d" % dt_size)
print()


def pages(n):
    return (n + page_size - 1) // page_size * page_size


kernel_off = page_size
ramdisk_off = kernel_off + pages(kernel_size)
second_off = ramdisk_off + pages(ramdisk_size)

print("kernel  @ 0x%X" % kernel_off)
print("ramdisk @ 0x%X" % ramdisk_off)
print()

ramdisk = data[ramdisk_off: ramdisk_off + ramdisk_size]
print("ramdisk first bytes: %s" % ramdisk[:8].hex())

# gzip magic 1f 8b, or a raw cpio "070701"
if ramdisk[:2] == b"\x1f\x8b":
    print("ramdisk is gzip compressed, decompressing...")
    try:
        raw = gzip.decompress(ramdisk)
    except Exception as e:
        print("gzip failed (%s), trying LZMA..." % e)
        import lzma
        raw = lzma.decompress(ramdisk)
elif ramdisk[:6] == b"070701":
    print("ramdisk is an uncompressed cpio archive")
    raw = ramdisk
else:
    import lzma
    print("unknown magic, trying LZMA...")
    raw = lzma.decompress(ramdisk)

print("decompressed ramdisk: %d bytes" % len(raw))
print()

# --- minimal newc cpio parser ---
os.makedirs(OUT, exist_ok=True)
entries = []
pos = 0
while pos + 110 <= len(raw):
    magic = raw[pos:pos + 6]
    if magic != b"070701":
        # cpio archives may be padded; scan forward for next header
        nxt = raw.find(b"070701", pos)
        if nxt < 0:
            break
        pos = nxt
        continue
    def fld(o, n=8):
        return int(raw[pos + o: pos + o + n], 16)
    namesize = fld(94)
    filesize = fld(54)
    name_off = pos + 110
    name = raw[name_off: name_off + namesize - 1].decode("utf-8", "replace")
    data_off = name_off + namesize
    data_off = (data_off + 3) & ~3
    body = raw[data_off: data_off + filesize]
    entries.append((name, filesize, body))
    pos = (data_off + filesize + 3) & ~3
    if name == "TRAILER!!!":
        break

print("cpio entries: %d" % len(entries))
print()

WANT = [e for e in entries if any(k in e[0] for k in (
    "default.prop", "init.rc", "init.usb", "init.mt", "init.environ",
    "fstab", "ueventd", "adbd", "usb"))]

print("=== relevant entries ===")
for name, size, body in entries:
    if any(k in name for k in ("default.prop", "init.rc", "init.usb", "init.mt", "fstab")):
        print("  %-40s %d bytes" % (name, size))
print()

# write out every text file we care about, and dump content of the important ones
for name, size, body in entries:
    base = name.lstrip("/")
    if not base:
        continue
    dst = os.path.join(OUT, base.replace("/", os.sep))
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
    except Exception:
        pass
    try:
        with open(dst, "wb") as fh:
            fh.write(body)
    except Exception as e:
        print("could not write %s: %s" % (name, e))

print("extracted to: %s" % OUT)
print()

def show(pred, title, limit=400):
    print("=" * 70)
    print(title)
    print("=" * 70)
    found = False
    for name, size, body in entries:
        if not pred(name):
            continue
        found = True
        print("--- %s (%d bytes) ---" % (name, size))
        try:
            txt = body.decode("utf-8", "replace")
        except Exception:
            continue
        lines = txt.splitlines()
        for ln in lines[:limit]:
            print(ln)
        if len(lines) > limit:
            print("... (%d more lines)" % (len(lines) - limit))
        print()
    if not found:
        print("(no matching entry)")
        print()

show(lambda n: n == "default.prop", "default.prop (ro.debuggable / ro.adb.secure / ro.secure)")
show(lambda n: n.endswith("init.usb.rc"), "init.usb.rc (USB gadget config logic)")
show(lambda n: n == "init.rc", "init.rc (adbd service + property triggers)", limit=500)
show(lambda n: n.startswith("init.mt") and n.endswith(".rc"), "init.mt*.rc (board specific)")
show(lambda n: n.endswith("fstab") or "fstab" in n, "fstab")
