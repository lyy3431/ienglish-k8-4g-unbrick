import struct
import sys

path = sys.argv[1] if len(sys.argv) > 1 else r"D:\mtkclient\backup_full\gpt.bin"
with open(path, "rb") as f:
    data = f.read()

print("file size:", len(data), "bytes")
if len(data) < 1024:
    raise SystemExit("GPT dump too small")

entries_start = 1024
entry_size = 128
count = (len(data) - entries_start) // entry_size
print("entries:", count)
print()
print(f"{'name':<20} {'start_hex':>14} {'size_hex':>14} {'size_MB':>10}")
print("-" * 64)
for i in range(count):
    e = data[entries_start + i * entry_size: entries_start + (i + 1) * entry_size]
    if not any(e):
        continue
    name = e[56:128].decode("utf-16-le", errors="replace").rstrip("\x00")
    first = struct.unpack_from("<Q", e, 32)[0]
    last = struct.unpack_from("<Q", e, 40)[0]
    sectors = last - first + 1
    start = first * 512
    size = sectors * 512
    print(f"{name:<20} 0x{start:013X} 0x{size:013X} {size/1048576:10.1f}")
