"""Format-agnostic check: does adbkey.pub contain the modulus of adbkey?

No assumptions about the adb RSA blob layout.  We simply:
  1. decode the base64 blob from adbkey.pub
  2. extract the modulus from the private key with openssl
  3. search the blob for the modulus in big-endian AND little-endian order,
     and also for a zero-padded big-endian copy (some writers pad n to a
     fixed width)

If any hit is found, the .pub really is the public half of the private key
and boot_adb2.img's embedded /adb_keys will authorise this PC.
"""
import os
import base64
import re
import subprocess
import sys

PRIV = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.android/adbkey")
PUB = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/.android/adbkey.pub")

raw = open(PUB, "rb").read()
line = raw.split(b"\n")[0].strip()
blob_b64 = line.split(b" ", 1)[0] if b" " in line else line
blob = base64.b64decode(blob_b64)

print("pub file     : %s" % PUB)
print("  base64 len : %d" % len(blob_b64))
print("  blob len   : %d bytes" % len(blob))
print("  first 32   : %s" % blob[:32].hex(" "))
print("  last  32   : %s" % blob[-32:].hex(" "))
print()

out = subprocess.run(["openssl", "rsa", "-in", PRIV, "-noout", "-modulus"],
                     capture_output=True, text=True, check=False)
if out.returncode != 0:
    print("!! openssl failed: %s" % out.stderr.strip())
    sys.exit(2)
m = re.search(r"Modulus=([0-9A-Fa-f]+)", out.stdout)
if not m:
    print("!! cannot parse modulus: %r" % out.stdout[:200])
    sys.exit(2)

hexs = m.group(1)
if len(hexs) % 2:
    hexs = "0" + hexs
mod_be = bytes.fromhex(hexs)
mod_le = bytes(reversed(mod_be))
print("private key  : %s" % PRIV)
print("  modulus    : %d bytes (%d bit)" % (len(mod_be), len(mod_be) * 8))
print("  modulus BE first 16: %s" % mod_be[:16].hex(" "))
print()

hits = []
def search(label, needle):
    i = blob.find(needle)
    if i >= 0:
        hits.append((label, i, len(needle)))
        print("  HIT  %-28s at blob offset %d (%d bytes)" % (label, i, len(needle)))
    else:
        print("  miss %-28s" % label)

search("modulus big-endian", mod_be)
search("modulus little-endian", mod_le)
search("modulus BE, 512-padded", mod_be.rjust(512, b"\x00"))
search("modulus LE, 512-padded", mod_le.ljust(512, b"\x00"))

# common public exponents, little endian, as they appear at the end of adb blobs
for e in (3, 65537):
    for width in (3, 4, 8):
        pat = e.to_bytes(width, "little")
        i = blob.find(pat)
        if i >= 0:
            print("  note exponent %-6d width %d at offset %d" % (e, width, i))

print()
print("=" * 64)
if hits:
    print("RESULT: MATCH -- adbkey.pub contains the private key's modulus")
    for label, off, ln in hits:
        print("        %s at offset %d" % (label, off))
    print()
    print("=> boot_adb2.img's embedded /adb_keys WILL authorise this PC.")
    sys.exit(0)
print("RESULT: NO MATCH -- adbkey.pub is NOT the public half of adbkey")
print()
print("=> Flashing boot_adb2.img as-is would still leave the device")
print("   'unauthorized'. Regenerate the keypair first, then rebuild.")
sys.exit(1)
