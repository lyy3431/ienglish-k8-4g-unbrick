"""Repack the boot image with an ADB-enabling ramdisk patch.

What we change (and why)
------------------------
default.prop:
    ro.adb.secure=1              -> ro.adb.secure=0        (no RSA prompt on the tablet)
    persist.sys.usb.config=mtp   -> persist.sys.usb.config=mtp,adb

init.mt6735.usb.rc (append):
    on property:sys.usb.state=mtp
        setprop sys.usb.config mtp,adb

Why the second hunk is required
-------------------------------
init.usb.rc has:

    on property:persist.sys.usb.config=*
        setprop sys.usb.config ${persist.sys.usb.config}

and init.mt6735.usb.rc only defines gadget triggers for MTK orderings such as
"mtp,adb" -- there is NO trigger for "adb,mtp".  So a build.prop value of
"adb,mtp" matches nothing: adbd is never started and the gadget is never
reconfigured.  That is exactly why both earlier ADB images produced no ADB
while the device still enumerated as MTP.

The appended trigger re-arms ADB if framework's UsbDeviceManager later pushes
sys.usb.config back to plain "mtp" (it strips "adb" when USB debugging is off
in Settings).  It is self-limiting: the mtp,adb trigger sets
sys.usb.state=mtp,adb, so this trigger stops matching.

We deliberately do NOT set ro.debuggable=1 -- it is known to break framework
startup on this user build.

Usage:
    python repack_boot.py <src_boot.img> <out_boot.img>
"""
import gzip
import os
import struct
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else r"D:\mtkclient\backup_full\boot_full.bin"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\SPFlashTool\boot_adb.img"

data = open(SRC, "rb").read()
if data[:8] != b"ANDROID!":
    raise SystemExit("not an Android boot image")

kernel_size, kernel_addr = struct.unpack_from("<II", data, 0x08)
ramdisk_size, ramdisk_addr = struct.unpack_from("<II", data, 0x10)
second_size, second_addr = struct.unpack_from("<II", data, 0x18)
tags_addr = struct.unpack_from("<I", data, 0x20)[0]
page_size = struct.unpack_from("<I", data, 0x24)[0]
header_version = struct.unpack_from("<I", data, 0x28)[0]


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
print("kernel         : off 0x%X size %d (padded %d)" % (kernel_off, kernel_size, pages(kernel_size)))
print("ramdisk        : off 0x%X size %d (padded %d)" % (ramdisk_off, ramdisk_size, pages(ramdisk_size)))
print("second         : size %d" % second_size)
print("tail preserved : off 0x%X  %d bytes" % (tail_off, len(tail_blob)))

raw = gzip.decompress(ramdisk_gz)
print("ramdisk decompressed: %d bytes" % len(raw))


# ---------------- cpio newc parse / serialize ----------------
def fld(b, o):
    return int(b[o:o + 8], 16)


class Entry(object):
    __slots__ = ("hdr", "name", "body")

    def __init__(self, hdr, name, body):
        self.hdr = hdr          # 110-byte ascii header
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


# ---------------- patches ----------------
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
    "# framework's UsbDeviceManager strips 'adb' when USB debugging is off in\n"
    "# Settings; re-arm it.  Self-limiting: the mtp,adb trigger sets\n"
    "# sys.usb.state=mtp,adb, so this trigger stops matching afterwards.\n"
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

new_raw = bytearray()
for e in entries:
    new_raw += rebuild_entry(e)
while len(new_raw) % 4:
    new_raw.append(0)
new_raw = bytes(new_raw)

new_gz = gzip.compress(new_raw, 9, mtime=0)
print("new ramdisk    : raw %d -> %d, gz %d -> %d"
      % (len(raw), len(new_raw), len(ramdisk_size and ramdisk_gz), len(new_gz)))

# ---------------- rebuild boot image ----------------
new_header = bytearray(data[:page_size])
struct.pack_into("<I", new_header, 0x10, len(new_gz))     # ramdisk_size

out = bytearray()
out += new_header
out += kernel_blob
out += new_gz
while len(out) % page_size:
    out.append(0)
out += tail_blob

# keep the image exactly partition sized
if len(out) < len(data):
    out += b"\x00" * (len(data) - len(out))
elif len(out) > len(data):
    raise SystemExit("new boot image (%d) larger than partition (%d)"
                     % (len(out), len(data)))

with open(OUT, "wb") as fh:
    fh.write(bytes(out))

print("wrote          : %s  %d bytes" % (OUT, len(out)))
print("kernel blob identical : %s" % (kernel_blob == data[kernel_off:kernel_off + pages(kernel_size)]))
print("tail blob identical   : %s" % (tail_blob == data[tail_off:]))
