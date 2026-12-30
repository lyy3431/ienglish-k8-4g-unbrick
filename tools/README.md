# tools/ · 自研脚本说明

全部是纯 Python 3 标准库实现（`verify_adbkey_match.py` 额外需要 `openssl` 命令行）。
无第三方依赖。

> ⚠️ 所有脚本的**默认参数都是作者本机路径**（已脱敏为 `~/.android/...`）。
> **请一律用命令行参数显式传入路径。**

---

## 核心流程

### `unpack_boot.py`

把 boot 镜像的 ramdisk 解出来，dump 关键 init/prop 文件。

```sh
python unpack_boot.py <boot.img> <输出目录>
```

用途：改之前先看看 ramdisk 里有什么（`default.prop` / `init.rc` / `init.usb.rc` /
`sbin/adbd`）。**这是做技术判断的第一步**——比如确认 `adbd` 里到底有没有
`ro.adb.secure` 这个字符串。

### `repack_boot2.py` ★ 最终方案

在原厂 boot 上打三处补丁并重打包：

1. `default.prop`：`ro.adb.secure=1→0`、`persist.sys.usb.config=mtp→mtp,adb`
2. `init.mt6735.usb.rc`：末尾追加 `on property:sys.usb.state=mtp → setprop sys.usb.config mtp,adb`
3. 插入 `/adb_keys`（内容 = 你的 `adbkey.pub`）

```sh
python repack_boot2.py <原厂boot.img> <输出boot.img> <你的adbkey.pub>
```

**行为保证**：
- 找不到要 patch 的目标行 → **直接报错退出**，不会静默跳过
- `adb_keys` 已存在 → 报错退出（避免重复插入）
- 新镜像超过原分区大小 → 报错退出
- ramdisk 区域补零到原页对齐长度，**保证尾部 MTK device-tree 偏移不变**

脚本开头的 docstring 详细记录了「为什么是这三处改动」，
是理解整个方案最好的入口。

### `repack_boot.py`（第一版，仅供参考）

只做改动 1、2，**不插入 `/adb_keys`**。
结果是 ADB 能出现但一直 `unauthorized`。

保留它是为了体现**单变量实验**的过程：
先验证「改 ramdisk 就能开 ADB」这个方向，再只加一个变量解决授权。

### `make_bootadb_scatter.py` ★

生成**只下载 `boot`** 的 scatter，其余分区全部 `file_name: NONE` + `is_download: false`。

```sh
python make_bootadb_scatter.py <基础scatter> <输出scatter> <boot镜像路径>
```

**行为保证**：如果最终的 `is_download: true` 集合不是 `['boot']`，脚本**报错退出**，
防止误刷其他分区。

### `make_restore_scatter.py`

生成指向原厂 `system` 备份的恢复 scatter。

---

## 验证脚本

> 原则：**验证必须用独立脚本从新镜像读回，不要相信打包脚本自己的输出。**

### `verify_boot2_patch.py`

从**新镜像**重新解出 ramdisk，逐项核对：

- kernel 是否逐字节相同
- 尾部（MTK device-tree）是否逐字节相同
- `default.prop` / `init.mt6735.usb.rc` 改动是否正确
- `adb_keys` 是否存在且内容等于你的公钥

```sh
python verify_boot2_patch.py <新boot.img> <原厂boot.bin> <你的adbkey.pub>
```

### `verify_img_key.py`

只做一件事：确认镜像里的 `/adb_keys` 等于当前公钥。

```sh
python verify_img_key.py <boot.img> <adbkey.pub>
```

实跑输出示例（本仓库 `images/boot_adb2.img`）：

```
ramdisk raw: 4058120 bytes
cpio entries: 63
[PASS] adb_keys entry present   (711 bytes)
[PASS] entry body == current adbkey.pub
[PASS] single line
OK: image carries the CURRENT adbkey.pub -- flash it and this PC is authorised
```

### `verify_adbkey_match.py`

**刷之前**确认 `adbkey.pub` 真的是 `adbkey`（私钥）的公钥半边。

```sh
python verify_adbkey_match.py <adbkey> <adbkey.pub>
```

原理：用 `openssl rsa -modulus` 取出私钥 modulus，在 base64 解码后的公钥 blob 里
搜索 modulus（大端 / 小端 / 补零四种形态）。
**不对 adb 的 RSA blob 布局做任何假设** —— 这样才不会因为格式变化而误判。

输出 `RESULT: MATCH` 才能继续。

### `verify_boot_patch.py`

第一版（无 `adb_keys`）的验证脚本。

---

## 辅助分析

| 脚本 | 用法 | 用途 |
|---|---|---|
| `diff_images.py` | `<image_a> <image_b>` | 两个镜像逐字节比对，输出差异区间并**分类**：落在 build.prop 数据块 / inode 表 = 预期内；其它位置 = `UNEXPECTED`。**黑屏归因的关键工具** |
| `audit_scatter.py` | `<scatter> [期望分区=boot]` | 审计 scatter：列出哪些分区 `is_download: true`，与期望不符会报错 |
| `parse_gpt.py` | `<gpt.bin>` | 解析 GPT 分区表 |
| `check_verity.py` | ⚠️ **路径硬编码，需改** | 在镜像尾部找 dm-verity footer magic `verity\0\0`，打印 root_hash / salt / 算法。**判断能不能原地改 `/system` 用** |
| `check_csum.py` | ⚠️ **路径硬编码，需改** | dump ext4 的 feature flags 与 checksum 相关字段，判断改 inode 需不需要重算校验和 |
| `verify_adb_only.py` | ⚠️ **路径硬编码，需改** | 失败实验的归因脚本：确认 `system_adb.img` 与原厂**只在 build.prop 有差异**（APK/odex 未动），并做全镜像 diff 校验差异区间都落在 build.prop 数据块内。**「102 字节就能黑屏」这个结论就是它证明的** |

> ⚠️ `check_verity.py` / `check_csum.py` / `verify_adb_only.py` 是当初做技术判断时写的
> **探索性脚本**，镜像路径直接写死在文件里（`ORIG` / `NEW` 等常量），**用之前要改路径**。
> 它们不是流程必需，只是想自己复核 dm-verity / metadata_csum 状态、
> 或想复现「黑屏归因」时用得上。

---

## 典型工作流

```sh
# 0. 先看看 ramdisk 里有什么
python unpack_boot.py images/boot_full.bin ./ramdisk_dump
grep -c "ro.adb.secure" ./ramdisk_dump/sbin/adbd    # 0 = 属性无效

# 1. 确认密钥配对
python verify_adbkey_match.py ~/.android/adbkey ~/.android/adbkey.pub

# 2. 打包
python repack_boot2.py images/boot_full.bin my_boot.img ~/.android/adbkey.pub

# 3. 独立验证（从新镜像读回）
python verify_boot2_patch.py my_boot.img images/boot_full.bin ~/.android/adbkey.pub

# 4. 生成只刷 boot 的 scatter
python make_bootadb_scatter.py scatter/LF808_MT6737M_scatter.txt my_scatter.txt my_boot.img

# 5. 审计 scatter（确认只有 boot）
python audit_scatter.py my_scatter.txt

# 6. 用 SPFT 刷入 —— 只勾 boot，只点 Download
```
