# iEnglish K8 4G 平板：解除管控 + 开启 ADB 全记录

把两台 **iEnglish K8 4G**（英语学习平板）改造成普通安卓平板的完整过程、
工具、镜像与踩坑记录。目标是：**开 ADB、换桌面、去掉 iEnglish、解除上网管控**。

> ⚠️ **刷机有变砖风险。** 本仓库所有内容仅供学习参考，
> 操作前请务必按 [docs/02-分区表与备份.md](docs/02-分区表与备份.md) 完整备份。
> 作者不对任何损坏负责。

---

## 一句话总结

这台平板出厂**没有 ADB、没有 Play 商店、没有文件管理器**，且被一个系统应用
用 `iptables` 锁死了全部 HTTP 流量。最终方案是**只改 boot 镜像的 ramdisk**
（三处改动，约 1KB），全程不碰 `/system`（它开了 dm-verity，改必砖）。

| 改造项 | 做法 | 持久性 |
|---|---|---|
| 开启 ADB | 改 boot ramdisk 的 `default.prop` + `init.mt6735.usb.rc` | ✅ 刷入即永久 |
| ADB 免授权 | 把本机 `adbkey.pub` 预置进 ramdisk 的 `/adb_keys` | ✅ 永久 |
| 换桌面 | `adb install` KISS + `set-home-activity` | ✅ |
| 停用 iEnglish | `pm disable com.ReadApp.client` | ✅ |
| 解除上网管控 | `iptables -F OUTPUT` + `pm hide/disable com.mid.netiptables` | ✅ 重启验证 |
| 装应用 | `adb install`（注意 `pm install` 在本机有 bug，见 FAQ） | ✅ |

---

## 目录

```
docs/            完整教程（按顺序读）
  01-设备档案.md              硬件/系统/固件的全部实测信息
  02-分区表与备份.md          分区布局、Read Back 备份步骤
  03-开ADB-改boot-ramdisk.md  ★ 核心教程：最终方案
  04-解除上网管控.md          iptables 管控的根因与解法
  05-ADB授权机制.md           为什么只有一台电脑能连上
  06-失败实验与教训.md        改 /system 黑屏的完整归因
  07-恢复与救砖.md            出问题怎么救回来

scatter/         SP Flash Tool 用的分区布局文件
  LF808_BOOTADB2_scatter.txt  ★ 最终使用：只下载 boot
  LF808_RESTORE_scatter.txt   恢复用：只下载 system
  LF808_BOOTADB_scatter.txt   中间版本（仅开 ADB、无预置 key）
  LF808_MT6737M_scatter.txt   原厂布局（Read Back 备份时用）

images/          可直接上传的镜像（各 16MB）
  boot_adb2.img               ★ 改好的 boot（开 ADB + 预置 key）
  boot_full.bin               原厂 boot（改坏了刷回它）
  recovery.bin                原厂 recovery

tools/           自研 Python 脚本（解包/重打包 boot、生成 scatter、验证）
scripts/         设备端 shell 脚本
firmware/        大文件清单（本仓库不含 >100MB 的文件，见其中的说明）
```

---

## 快速开始（如果你只想照做）

### 前置

- Windows 10/11，**以管理员身份**运行 SP Flash Tool
- [SP Flash Tool v5.2404](https://spflashtool.com/)（解压到**无中文无空格**的路径）
- MTK USB 驱动（设备管理器能看到 `MediaTek PreLoader USB VCOM (COMx)`）
- Python 3.8+（只用于跑 `tools/` 里的脚本）
- `adb`（platform-tools）

### 步骤

1. **先备份**（最重要，别跳）→ [docs/02](docs/02-分区表与备份.md)
2. **生成你自己的 boot 镜像**（**不要直接用 `images/boot_adb2.img`**，
   里面预置的是作者的 adb 公钥，用了你会一直 `unauthorized`）：

   ```bash
   python tools/repack_boot2.py  images/boot_full.bin  my_boot.img  %USERPROFILE%\.android\adbkey.pub
   ```

3. **生成 scatter**，把 `boot` 分区指向你的镜像：

   ```bash
   python tools/make_bootadb_scatter.py  scatter/LF808_MT6737M_scatter.txt  my_scatter.txt  my_boot.img
   ```

4. **刷入**（只勾 `boot`，只点 `Download`）→ [docs/03](docs/03-开ADB-改boot-ramdisk.md)
5. 开机后 `adb devices` 应该直接是 `device` 状态，**不需要在平板上点任何授权**
6. 装桌面、停用 iEnglish、解除上网管控 → [docs/04](docs/04-解除上网管控.md)

---

## 安全红线（刻在脑子里）

| ❌ 绝对不要 | 后果 |
|---|---|
| `Format All + Download` | 全盘擦除，含 Wi-Fi/蓝牙校准（`nvdata`），**救不回来** |
| `Firmware Upgrade` | 重写分区表 |
| 工厂模式「清除 eMMC」 | 同上 |
| 勾选 `preloader` / `lk` / `nvram` / `userdata` | 变砖或丢校准 |
| 原地改 `/system` 分区镜像 | dm-verity 校验失败 → **黑屏** |
| 刷入其他机型的镜像/scatter | 面板驱动不匹配，直接砖 |

✅ 只勾目标分区、只点 `Download`、原始备份永不覆盖。

---

## 这个项目踩过的最大的三个坑

1. **「ping 通但网页打不开」不是网络问题** —— 是系统应用 `com.mid.netiptables`
   写了 `iptables` OUTPUT 链，按 `Host:` 头白名单放行，其余全部 `REJECT`。
   ICMP 不走这条链，所以 ping 正常、HTTP 全挂。
   详见 [docs/04](docs/04-解除上网管控.md)。

2. **改 `/system` 的 `build.prop` 加 `ro.debuggable=1` 会黑屏** ——
   它是构建类型标志，会让所有应用变可调试、启用 JDWP、改变 dex2oat 行为，
   而这台是 `ro.build.type=user` 的出厂固件，framework 没为 debuggable 模式准备过。
   详见 [docs/06](docs/06-失败实验与教训.md)。

3. **这个 adbd 不认 `ro.adb.secure`** —— 属性设成 `0` 也没用，二进制里根本没这个字符串。
   它硬性要求密钥白名单，只能靠 ramdisk 里预置 `/adb_keys`。
   详见 [docs/05](docs/05-ADB授权机制.md)。

---

## 已放弃的路线（别再重查）

| 路线 | 为什么不行 |
|---|---|
| LineageOS / 第三方 ROM | GitHub 搜 PM8001 / K8 4G / mt8735b 全部 0 结果，无设备树 |
| GSI | 无 Treble、无 `/system/etc/manifest.xml`、scatter 无 vendor 分区 |
| TWRP | `HK4567/twrp_device_mid_PM8001` 无 releases；且 TWRP ≠ 新系统 |
| 同 ODM 的 8.1 固件 | LF710T/LF718T 是 7 寸，面板驱动不匹配；且缺 `nvdata` 备份，失败救不回 |
| 刷 `/system` 换掉 iEnglish APK | dm-verity + `ro.debuggable` 黑屏（见上） |
| 装带 Google 服务的 ROM | `com.android.vending` 原厂就缺失，Google 域名不可达 |

---

## 免责声明

- 本仓库**不含**任何人的 adb 私钥/公钥、账号信息或付费内容。
- 教程中的设备序列号、路径均已脱敏为占位符。
- `images/` 里的镜像是**原厂 boot/recovery 的备份**与**由它派生的修改版**，
  不含第三方商业软件。
- 刷机属于对设备的深度修改，可能影响保修。
