"""Precisely dump ext4 feature flags + checksum-related fields for both images."""
import struct

IMGS = [
    ("BACKUP(original)", r"D:\mtkclient\backup_full\system_spft.img"),
    ("PATCHED(new)", r"D:\SPFlashTool\system_new.img"),
]

# ext4 feature flags
COMPAT = {
    0x0001: "DIR_PREALLOC", 0x0002: "IMAGIC_INODES", 0x0004: "HAS_JOURNAL",
    0x0008: "EXT_ATTR", 0x0010: "RESIZE_INODE", 0x0020: "DIR_INDEX",
    0x0040: "SPARSE_SUPER2", 0x0080: "FAST_COMMIT", 0x0100: "STABLE_INODES",
    0x0200: "ORPHAN_FILE", 0x0400: "SHARED_BLOCKS",
}
INCOMPAT = {
    0x0001: "COMPRESSION", 0x0002: "FILETYPE", 0x0004: "RECOVER",
    0x0008: "JOURNAL_DEV", 0x0010: "META_BG", 0x0040: "EXTENTS",
    0x0080: "64BIT", 0x0100: "MMP", 0x0200: "FLEX_BG",
    0x0400: "EA_INODE", 0x1000: "DIRDATA", 0x2000: "CSUM_SEED",
    0x4000: "LARGEDIR", 0x8000: "INLINE_DATA", 0x10000: "ENCRYPT",
    0x20000: "CASEFOLD",
}
RO_COMPAT = {
    0x0001: "SPARSE_SUPER", 0x0002: "LARGE_FILE", 0x0004: "BTREE_DIR",
    0x0008: "HUGE_FILE", 0x0010: "GDT_CSUM", 0x0020: "DIR_NLINK",
    0x0040: "EXTRA_ISIZE", 0x0100: "QUOTA", 0x0200: "BIGALLOC",
    0x0400: "METADATA_CSUM", 0x0800: "REPLICA", 0x1000: "READONLY",
    0x2000: "PROJECT", 0x4000: "SHARED_BLOCKS", 0x8000: "VERITY",
}

for label, path in IMGS:
    f = open(path, "rb")
    f.seek(1024)
    sb = f.read(1024)

    def u16(o):
        return struct.unpack_from("<H", sb, o)[0]

    def u32(o):
        return struct.unpack_from("<I", sb, o)[0]

    compat = u32(0x5C)
    incompat = u32(0x60)
    ro_compat = u32(0x64)
    inode_size = u16(0x58)
    desc_size = u16(0xFE)
    blocks_per_group = u32(0x20)
    inodes_per_group = u32(0x28)
    first_data_block = u32(0x14)
    log_block_size = u32(0x18)
    BS = 1024 << log_block_size
    uuid = sb[0x68:0x78]
    csum_seed = sb[0x270:0x280]

    print("=" * 70)
    print(label, "->", path)
    print("=" * 70)
    print("block size        :", BS)
    print("inode size        :", inode_size)
    print("desc size         :", desc_size)
    print("blocks per group  :", blocks_per_group)
    print("inodes per group  :", inodes_per_group)
    print("first data block  :", first_data_block)
    print()
    print("s_feature_compat    = 0x%08X" % compat)
    for bit, name in COMPAT.items():
        if compat & bit:
            print("    0x%04X %s" % (bit, name))
    print("s_feature_incompat  = 0x%08X" % incompat)
    for bit, name in INCOMPAT.items():
        if incompat & bit:
            print("    0x%04X %s" % (bit, name))
    print("s_feature_ro_compat = 0x%08X" % ro_compat)
    for bit, name in RO_COMPAT.items():
        if ro_compat & bit:
            print("    0x%04X %s" % (bit, name))
    print()
    print(">>> METADATA_CSUM (ro_compat 0x0400):",
          "ENABLED  <== checksum required!" if ro_compat & 0x0400 else "disabled")
    print(">>> CSUM_SEED     (incompat 0x2000):",
          "yes" if incompat & 0x2000 else "no")
    print(">>> EXTRA_ISIZE   (ro_compat 0x0040):",
          "yes" if ro_compat & 0x0040 else "no")
    print(">>> GDT_CSUM      (ro_compat 0x0010):",
          "yes" if ro_compat & 0x0010 else "no")
    print(">>> 64BIT         (incompat 0x0080):",
          "yes" if incompat & 0x80 else "no")
    print(">>> VERITY        (ro_compat 0x8000):",
          "yes" if ro_compat & 0x8000 else "no")
    print()
    print("s_uuid        :", uuid.hex())
    print("s_checksum_seed:", csum_seed.hex())
    print()

    # ---- inode 115 checksum fields ----
    gd_start = (first_data_block + 1) * BS
    GD = 64 if (incompat & 0x80) else 32
    f.seek(gd_start)
    gd = f.read(GD * 1024)

    def inode_offset(num):
        group = (num - 1) // inodes_per_group
        idx = (num - 1) % inodes_per_group
        return struct.unpack_from("<I", gd, group * GD + 8)[0] * BS + idx * inode_size

    for ino, label2 in ((115, "Ienglish.apk"), (117, "oat/arm dir"), (118, "odex")):
        f.seek(inode_offset(ino))
        raw = f.read(inode_size)
        i_mode = struct.unpack_from("<H", raw, 0)[0]
        i_size = struct.unpack_from("<I", raw, 4)[0] | (struct.unpack_from("<I", raw, 0x6C)[0] << 32)
        i_gen = struct.unpack_from("<I", raw, 0x64)[0]
        i_extra_isize = struct.unpack_from("<H", raw, 0x80)[0]
        csum_lo = struct.unpack_from("<H", raw, 0x7C)[0]
        csum_hi = struct.unpack_from("<H", raw, 0x82)[0] if i_extra_isize >= 4 else None
        print("inode %-4d %-14s mode=%o size=%-10d gen=0x%08X extra_isize=%d csum_lo=0x%04X csum_hi=%s"
              % (ino, label2, i_mode, i_size, i_gen, i_extra_isize, csum_lo,
                 ("0x%04X" % csum_hi) if csum_hi is not None else "n/a"))
    print()

    # ---- does the arm directory block have a checksum tail? ----
    f.seek(inode_offset(117))
    raw = f.read(inode_size)
    # extent header at 0x28
    magic = struct.unpack_from("<H", raw, 0x28)[0]
    if magic == 0xF30A:
        pblock = struct.unpack_from("<I", raw, 0x28 + 12 + 8)[0] | (struct.unpack_from("<H", raw, 0x28 + 12 + 6)[0] << 32)
        f.seek(pblock * BS)
        block = f.read(BS)
        print("arm dir block pblock =", pblock)
        off = 0
        while off + 8 <= len(block):
            ino = struct.unpack_from("<I", block, off)[0]
            rl = struct.unpack_from("<H", block, off + 4)[0]
            nl = block[off + 6]
            ft = block[off + 7]
            if rl < 8 or off + rl > len(block):
                break
            name = block[off + 8: off + 8 + nl].decode("utf-8", "replace") if nl else ""
            print("   off=%-5d ino=%-8d reclen=%-6d namelen=%-3d filetype=0x%02X name=%r"
                  % (off, ino, rl, nl, ft, name))
            if ft == 0xDE:
                print("      ^^^ DIR_CSUM TAIL detected (metadata_csum on)")
            off += rl
        print("   block total walked:", off, "of", BS)
    print()

    f.close()
