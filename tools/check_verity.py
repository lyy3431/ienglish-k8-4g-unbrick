import struct, hashlib, sys

def probe(path, label):
    f = open(path, 'rb')
    size = f.seek(0, 2)
    print("=" * 70)
    print("%s  (%s)  size=%d" % (label, path, size))

    # 1) find verity footer magic "verity\0\0"
    magic = b"verity\x00\x00"
    f.seek(0)
    tail = f.read(1 << 20)  # first 1MB is enough for superblock check
    f.seek(max(0, size - (1 << 20)))
    tailend = f.read()

    fpos = None
    f.seek(max(0, size - 4096))
    blk = f.read(4096)
    if blk[:8] == magic:
        fpos = size - 4096
    else:
        # scan last 1MB
        base = max(0, size - (1 << 20))
        f.seek(base)
        buf = f.read()
        i = buf.find(magic)
        if i >= 0:
            fpos = base + i
    print("  verity footer magic at:", hex(fpos) if fpos else "NOT FOUND")

    footer = None
    if fpos:
        f.seek(fpos)
        footer = f.read(512)
        # verity_footer: magic[8] version u32 hash_size u32 algorithm[32] root_hash[64] salt[256] data_blocks u64 ...
        version = struct.unpack_from("<I", footer, 8)[0]
        hash_size = struct.unpack_from("<I", footer, 12)[0]
        algo = footer[16:48].split(b"\x00")[0].decode("ascii", "replace")
        root = footer[48:48 + 64].hex()
        salt = footer[112:112 + 256]
        print("  version=%d hash_size=%d algo=%s" % (version, hash_size, algo))
        print("  root_hash=%s" % root)
        print("  salt=%s" % salt[:32].hex())

    # 2) ext4 superblock params
    f.seek(1024)
    sb = f.read(1024)
    bsize = 1024 << struct.unpack_from("<I", sb, 0x18)[0]
    print("  ext4 block size =", bsize)

    # 3) read fs block 190
    f.seek(190 * bsize)
    b190 = f.read(bsize)
    print("  block190 sha256 =", hashlib.sha256(b190).hexdigest())
    # look for build.prop inode size field at inode 448
    # inode table location: need group desc
    return size, bsize, b190, footer, fpos

for p, lbl in [(r"D:\mtkclient\backup_full\system_spft.img", "ORIGINAL"),
               (r"D:\SPFlashTool\system_adb2.img", "ADB2")]:
    probe(p, lbl)
