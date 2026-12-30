# 固件清单（MANIFEST）

本仓库**不包含 >100MB 的文件**（GitHub 普通仓库单文件上限 100MB）。
本文件列出所有相关镜像的**大小 + MD5**，你可以：

- 用它们**核对**你自己 Read Back 出来的备份是否正确
- 按 [docs/02](../docs/02-分区表与备份.md) 的步骤自行从设备读回

---

## ✅ 本仓库已包含（`images/`）

| 文件 | 大小 | MD5 | 说明 |
|---|---|---|---|
| `images/boot_adb2.img` | 16,777,216 | `47d42520c349270cce6ea686fcd19fb3` | ★ 改好的 boot（开 ADB + 预置作者公钥） |
| `images/boot_full.bin` | 16,777,216 | `5a7711d144540c0cb648380e711dbe3e` | 原厂 boot（未改动） |
| `images/recovery.bin` | 16,777,216 | `2e4cf597c6186866d1ccf09b6e1dc49b` | 原厂 recovery（未改动） |

> ### 🚫 不要直接刷 `boot_adb2.img`
> 它里面预置的是**作者的 adb 公钥**。你刷了之后 `adb devices` 会一直
> `unauthorized`。请用 `tools/repack_boot2.py` + 你自己的 `adbkey.pub` 重新生成。
> 详见 [docs/05](../docs/05-ADB授权机制.md)。

### 已验证（实跑 `tools/verify_img_key.py`）

```
ramdisk raw: 4058120 bytes
cpio entries: 63
[PASS] adb_keys entry present   (711 bytes)
[PASS] entry body == current adbkey.pub
[PASS] single line
OK: image carries the CURRENT adbkey.pub
```

---

## ❌ 本仓库不包含（体积过大）

| 文件 | 大小 | MD5 | 说明 |
|---|---|---|---|
| `system_spft.img` | 2,684,354,560 (2.5 GB) | `864c9a7d81d438d0855690d9327afbdd` | **原厂 system 完整备份，唯一退路** |
| `cache.bin` | 419,430,400 (400 MB) | `d72774ed4e7b70d371e53dbcda59a127` | 原厂 cache |

**如何获取**：SP Flash Tool → Read Back，读回地址见 [docs/02](../docs/02-分区表与备份.md)。

**为什么要自己读回**：`system` 是**这台设备自己的**内容，
不同机器的 `system` 可能有差异（预装软件版本、iEnglish 版本）。
别人的 system 镜像不一定适合你的机器。

### 如果你一定要用 GitHub 存大文件

用 Git LFS：

```sh
git lfs install
git lfs track "*.img"
git lfs track "*.bin"
git add .gitattributes
git commit -m "track large images with LFS"
```

LFS 免费额度 1GB 存储 / 1GB 月流量，单文件可到 2GB（需 GitHub Pro）到 5GB。
`system_spft.img` 2.5GB 超出免费额度。

**但实际上不推荐**：`system` 备份是你自己的退路，
放在公开仓库等于把你的设备完整系统公开（含预装商业软件），
可能涉及第三方软件的再分发许可问题。

---

## 其它已下载但不包含的文件

| 文件 | 大小 | 说明 |
|---|---|---|
| `system_adb.img` | 2.5 GB | 失败实验产物（加了 `ro.debuggable=1`，黑屏） |
| `system_adb2.img` | 2.5 GB | 同上，去掉 `ro.debuggable=1`，未刷 |
| `system_new.img` | 2.5 GB | 失败实验产物（换 APK + 删 odex 目录项） |

这三个是**教训的产物**，没有保留价值，详见 [docs/06](../docs/06-失败实验与教训.md)。

---

## 第三方工具（不打包，请自行下载）

| 工具 | 用途 | 获取 |
|---|---|---|
| Smart Phone Flash Tool v5.2404 (Win) | 刷写 / Read Back | <https://spflashtool.com/> |
| MTK USB 驱动 | 识别 Preloader VCOM 端口 | 设备管理器自动装，或 SPFT 包内 `Driver\` |
| Android Platform Tools (`adb`) | ADB 操作 | <https://developer.android.com/tools/releases/platform-tools> |
| Python 3.8+ | 跑 `tools/` 里的脚本 | <https://python.org/> |
| KISS Launcher | 替代桌面 | F-Droid / GitHub |

> ⚠️ SPFT 请解压到**无中文、无空格**的路径，例如 `D:\SPFT\`。
> 中文路径会导致 scatter 里的相对路径解析失败。

---

## `scatter/` 文件 MD5

| 文件 | MD5 |
|---|---|
| `LF808_BOOTADB2_scatter.txt` | `a7b2bf911c33cbaf2209ab12c50267ab` |
| `LF808_BOOTADB_scatter.txt` | `9593dedc87258dfc7f4db2a208cdfec6` |
| `LF808_MT6737M_scatter.txt` | `b70fa6a2f7b7b9c05cc9d28ba4a8bdf7` |
| `LF808_RESTORE_scatter.txt` | `2c4187bd45209ecfeac8ec64313c8aa6` |

> ⚠️ scatter 里的 `file_name` 是**绝对路径**（作者本机）。
> 用之前必须改成你自己的镜像路径，或用 `tools/make_*_scatter.py` 重新生成。
