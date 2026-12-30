"""Repack the boot image: proven boot_adb patch PLUS a pre-seeded /adb_keys.

Why this file exists
--------------------
boot_adb.img (ro.adb.secure=0 + persist.sys.usb.config=mtp,adb) WORKED: the
device now enumerates as VID_0E8D&PID_201D (MTP+ADB composite) and adbd runs.
But `adb devices` reports "unauthorized".

Root cause found by inspecting the ramdisk's /sbin/adbd binary:
  * the string "ro.adb.secure" does NOT appear anywhere in this adbd build,
    so setting ro.adb.secure=0 cannot disable the RSA prompt -- this adbd
    unconditionally requires auth;
  * it only loads its public-key allow-list from two paths:
        /adb_keys
        /data/misc/adb/adb_keys
    ("Loading keys from '%s'" followed by exactly those two strings);
  * init.rc already runs `restorecon /adb_keys` in early-init and
    file_contexts maps `/adb_keys` -> u:object_r:adb_keys_file:s0, i.e. a
    ramdisk-level /adb_keys is the officially supported mechanism.

So the single-variable change versus boot_adb.img is: add one extra cpio entry
named "adb_keys" whose body is this PC's ~/.android/adbkey.pub verbatim.

We deliberately do NOT touch /data: userdata is forceencrypt, so writing
/data/misc/adb/adb_keys from init would race with vold/keymaster. The ramdisk
path needs none of that.

Usage:
    python repack_boot2.py <src_boot.img> <out_boot.img> <adbkey.pub>
"""
import gzip
import os
import struct
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else r"D:\mtkclient\backup_full\boot_full.bin"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\SPFlashTool\boot_adb2.img"
PUB = sys.argv[3] if len(sys.argv) > 3 else os.path.expanduser("~/.android/adbkey.pub")

data = open(SRC, "rb").read()
if data[:8] != b"ANDROID!":
    raise SystemExit("not an Android boot image")

kernel_size, kernel_addr = struct.unpack_from("<II", data, 0x08)
ramdisk_size, ramdisk_addr = struct.unpack_from("<II", data, 0x10)
second_size, second_addr = struct.unpack_from("<II", data, 0x18)
page_size = struct.unpack_from("<I", data, 0x24)[0]
header_version = struct.unpack_from("<I", data, 0x28)[0]

pub = open(PUB, "rb").read()
if b"\r" in pub:
    pub = pub.replace(b"\r\n", b"\n")
if not pub.endswith(b"\n"):
    pub += b"\n"
print("adbkey.pub     : %s (%d bytes after normalisation)" % (PUB, len(pub)))
print("  first 40     : %r" % pub[:40])
print("  lines        : %d" % pub.count(b"\n"))


def pages(n):
    return (n + page_size - 1) // page_size * page_size


kernel_off = page_size
ramdisk_off = kernel_off + pages(kernel_size)
second_off = ramdisk_off + pages(ramdisk_size)
tail_off = second_off + pages(second_size)

kernel_blob = data[kernel_off:kernel_off + pages(kernel_size)]
ramdisk_gz = data[ramdisk_off:ramdisk_off + ramdisk_size]
tail_blob = data[tail_off:]

print("src            : %s (%d bytes)" % (SRC, len(data)))
print("page_size      : %d  header_version=%d" % (page_size, header_version))
print("ramdisk        : off 0x%X size %d" % (ramdisk_off, ramdisk_size))

raw = gzip.decompress(ramdisk_gz)
print("ramdisk raw    : %d bytes" % len(raw))


# ---------------- cpio newc parse ----------------
def fld(b, o):
    return int(b[o:o + 8], 16)


class Entry(object):
    __slots__ = ("hdr", "name", "body")

    def __init__(self, hdr, name, body):
        self.hdr = hdr
        self.name = name
        self.body = body


entries = []
pos = 0
while pos + 110 <= len(raw):
    if raw[pos:pos + 6] != b"070701":
        raise SystemExit("bad cpio magic at %d: %r" % (pos, raw[pos:pos + 6]))
    hdr = raw[pos:pos + 110]
    namesize = fld(hdr, 94)
    filesize = fld(hdr, 54)
    name_off = pos + 110
    name = raw[name_off:name_off + namesize - 1].decode("utf-8", "replace")
    data_off = name_off + namesize
    data_off = (data_off + 3) & ~3
    body = raw[data_off:data_off + filesize]
    entries.append(Entry(hdr, name, body))
    pos = (data_off + filesize + 3) & ~3
    if name == "TRAILER!!!":
        break

print("cpio entries   : %d" % len(entries))


def rebuild_entry(e):
    hdr = bytearray(e.hdr)
    name_bytes = e.name.encode("utf-8") + b"\x00"
    hdr[54:62] = ("%08X" % len(e.body)).encode("ascii")
    hdr[94:102] = ("%08X" % len(name_bytes)).encode("ascii")
    out = bytearray(hdr)
    out += name_bytes
    while len(out) % 4:
        out.append(0)
    out += e.body
    while len(out) % 4:
        out.append(0)
    return bytes(out)


def make_entry(name, body, mode=0o100644):
    """Build a fresh newc cpio entry (root:root, nlink 1, mtime 0)."""
    name_bytes = name.encode("utf-8") + b"\x00"
    fields = [
        b"070701",               # magic
        b"%08X" % 0,             # ino
        b"%08X" % mode,          # mode
        b"%08X" % 0,             # uid
        b"%08X" % 0,             # gid
        b"%08X" % 1,             # nlink
        b"%08X" % 0,             # mtime
        b"%08X" % len(body),     # filesize
        b"%08X" % 0,             # devmajor
        b"%08X" % 0,             # devminor
        b"%08X" % 0,             # rdevmajor
        b"%08X" % 0,             # rdevminor
        b"%08X" % len(name_bytes),  # namesize
        b"%08X" % 0,             # check
    ]
    hdr = b"".join(fields)
    assert len(hdr) == 110, len(hdr)
    out = bytearray(hdr)
    out += name_bytes
    while len(out) % 4:
        out.append(0)
    out += body
    while len(out) % 4:
        out.append(0)
    return bytes(out)


# ---------------- patches (identical to boot_adb.img) ----------------
def patch_default_prop(text):
    lines = text.split("\n")
    hit_secure = hit_usb = False
    for i, ln in enumerate(lines):
        if ln.strip() == "ro.adb.secure=1":
            lines[i] = "ro.adb.secure=0"
            hit_secure = True
        elif ln.strip() == "persist.sys.usb.config=mtp":
            lines[i] = "persist.sys.usb.config=mtp,adb"
            hit_usb = True
    if not (hit_secure and hit_usb):
        raise SystemExit("default.prop patch target not found (secure=%s usb=%s)"
                         % (hit_secure, hit_usb))
    return "\n".join(lines)


ENFORCE_BLOCK = (
    "\n"
    "# ---- ADB enforcement (added) ----\n"
    "on property:sys.usb.state=mtp\n"
    "    setprop sys.usb.config mtp,adb\n"
)


def patch_usb_rc(text):
    if "ADB enforcement (added)" in text:
        raise SystemExit("init.mt6735.usb.rc already patched")
    if not text.endswith("\n"):
        text += "\n"
    return text + ENFORCE_BLOCK


PATCHES = {
    "default.prop": patch_default_prop,
    "init.mt6735.usb.rc": patch_usb_rc,
}

applied = []
for e in entries:
    base = e.name.lstrip("./")
    fn = PATCHES.get(base)
    if not fn:
        continue
    old = e.body.decode("utf-8")
    new = fn(old)
    if new == old:
        raise SystemExit("patch produced no change for %s" % base)
    e.body = new.encode("utf-8")
    applied.append((base, len(old), len(new)))

if len(applied) != len(PATCHES):
    raise SystemExit("expected %d patches, applied %d: %r"
                     % (len(PATCHES), len(applied), [a[0] for a in applied]))

for base, o, n in applied:
    print("patched %-24s %d -> %d bytes" % (base, o, n))

# ---------------- insert /adb_keys before TRAILER!!! ----------------
if any(e.name.lstrip("./") == "adb_keys" for e in entries):
    raise SystemExit("adb_keys already present in ramdisk")

new_raw = bytearray()
for e in entries:
    if e.name == "TRAILER!!!":
        new_raw += make_entry("adb_keys", pub)
        print("inserted adb_keys           %d bytes" % len(pub))
    new_raw += rebuild_entry(e)
while len(new_raw) % 4:
    new_raw.append(0)
new_raw = bytes(new_raw)

new_gz = gzip.compress(new_raw, 9, mtime=0)
print("new ramdisk    : raw %d -> %d, gz %d -> %d"
      % (len(raw), len(new_raw), len(ramdisk_gz), len(new_gz)))

# ---------------- rebuild boot image ----------------
new_header = bytearray(data[:page_size])
struct.pack_into("<I", new_header, 0x10, len(new_gz))

out = bytearray()
out += new_header
out += kernel_blob
out += new_gz
# Pad the ramdisk region back to its ORIGINAL page-aligned size so that the
# trailing blob (MTK device-tree area) keeps its factory offset. The bootloader
# only reads ramdisk_size bytes, so trailing zeros are ignored.
while len(out) < second_off:
    out.append(0)
if len(out) != second_off:
    raise SystemExit("ramdisk region overflow: %d > %d" % (len(out), second_off))
out += tail_blob

if len(out) < len(data):
    out += b"\x00" * (len(data) - len(out))
elif len(out) > len(data):
    raise SystemExit("new boot image (%d) larger than partition (%d)"
                     % (len(out), len(data)))

with open(OUT, "wb") as fh:
    fh.write(bytes(out))

print("wrote          : %s  %d bytes" % (OUT, len(out)))
print("kernel identical : %s"
      % (kernel_blob == data[kernel_off:kernel_off + pages(kernel_size)]))
print("tail identical   : %s" % (tail_blob == data[tail_off:]))
