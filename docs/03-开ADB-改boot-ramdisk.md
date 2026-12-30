# 03 · 开启 ADB：修改 boot ramdisk（★ 核心教程）

这是整个项目**唯一真正需要的刷机操作**。改完之后：
- 平板开机即带 ADB，USB 枚举从 `PID_2008`（仅 MTP）变成 `PID_201D`（MTP+ADB）
- 电脑端 `adb devices` 直接是 `device` 状态，**不需要在平板上点任何授权**
- 之后装桌面、停用 iEnglish、解除管控**全部走 ADB，再也不用刷机**

---

## 为什么是 boot 而不是 system

Android 决定「是否启动 adbd」「USB gadget 是否包含 ADB」的依据，
是 **boot 镜像 ramdisk 里的文件**，不是 `/system/build.prop`：

| 文件 | 作用 |
|---|---|
| `/default.prop` | `ro.adb.secure` / `ro.secure` / `ro.debuggable` 的**原始值** |
| `/init.rc` | `service adbd` 定义 + `on property:` 触发条件 |
| `/init.usb.rc` | `sys.usb.config` → USB gadget functions 映射 |
| `/init.mt6735.usb.rc` | MTK 板级覆盖 |

而 `/system` 在这台设备上**开了 dm-verity**，任何原地修改都会导致
hash tree 校验失败 → **黑屏**。所以正解是只动 boot。

> 作者先后尝试过「改 `/system/build.prop`」「换掉 `/system` 里的 iEnglish APK」，
> 全部黑屏，归因过程见 [06-失败实验与教训.md](06-失败实验与教训.md)。

---

## 实际改动：3 处，总共约 1KB

`tools/repack_boot2.py` 做的事，对比原厂 `boot_full.bin`：

### 改动 1：`default.prop`

```diff
- ro.adb.secure=1
+ ro.adb.secure=0
- persist.sys.usb.config=mtp
+ persist.sys.usb.config=mtp,adb
```

> ⚠️ **MTK 的 USB 顺序必须是 `mtp,adb`，没有 `adb,mtp` 这种写法。**
> 写反了 USB 枚举会出问题。

> 💡 讽刺的是：`ro.adb.secure=0` **对这个 adbd 完全无效**
> （二进制里没这个字符串，见 [05](05-ADB授权机制.md)）。
> 留着它只是无害的冗余，真正起作用的是改动 2 和 3。

### 改动 2：`init.mt6735.usb.rc` 末尾追加

```sh
# ---- ADB enforcement (added) ----
on property:sys.usb.state=mtp
    setprop sys.usb.config mtp,adb
```

**这一条才是让 ADB 接口真正出现的关键。**
原理：framework 起来后 `UsbDeviceManager` 会根据「当前用户是否授权 USB 调试」
主动把 `persist.sys.usb.config` 改回 `mtp`。这个触发器会在它改回去的瞬间
立刻再改成 `mtp,adb`，形成对抗，保证 ADB 接口不掉。

### 改动 3：插入 `/adb_keys`（新文件）

把你的 `~/.android/adbkey.pub` **原样**塞进 ramdisk，文件名 `adb_keys`。

- 为什么可行：这个 adbd 只从两个路径加载公钥白名单：
  `/adb_keys` 和 `/data/misc/adb/adb_keys`
- `init.rc` 在 early-init 就跑 `restorecon /adb_keys`，
  `file_contexts` 里 `/adb_keys → u:object_r:adb_keys_file:s0`，
  也就是说 **ramdisk 级 `/adb_keys` 是官方支持的机制**
- 为什么不用 `/data/misc/adb/adb_keys`：userdata 是 forceencrypt，
  从 init 里写会和 vold/keymaster 抢时序；ramdisk 路径没这个问题

---

## 生成你自己的镜像

> ### 🚫 不要直接刷 `images/boot_adb2.img`
> 里面预置的是**作者的 adb 公钥**。你刷了之后，`adb devices` 会一直显示
> `unauthorized`，因为你的电脑不在白名单里。
> **必须用你自己的 `adbkey.pub` 重新生成。**

### 1. 确认你有 adb 密钥

```sh
# Windows
dir %USERPROFILE%\.android\adbkey*
# Linux / macOS
ls -l ~/.android/adbkey*
```

没有的话先跑一次 `adb devices`（会自动生成），或者：

```sh
adb keygen %USERPROFILE%\.android\adbkey
```

### 2.（可选但推荐）验证公私钥配对

```sh
python tools/verify_adbkey_match.py %USERPROFILE%\.android\adbkey %USERPROFILE%\.android\adbkey.pub
```

输出 `RESULT: MATCH` 才继续。脚本原理：用 openssl 取出私钥 modulus，
在 base64 解码后的公钥 blob 里搜（大端/小端/补零四种形态）。
它**不对 adb 的 RSA blob 布局做任何假设**。

### 3. 重打包 boot

```sh
python tools/repack_boot2.py  images/boot_full.bin  my_boot.img  %USERPROFILE%\.android\adbkey.pub
```

脚本做的事：

1. 校验 `ANDROID!` magic，读出 `kernel_size` / `ramdisk_size` / `page_size`
2. gzip 解压 ramdisk，**逐条解析 cpio newc 条目**
3. 应用改动 1、2（找不到目标行会直接报错退出，不会静默跳过）
4. 在 `TRAILER!!!` 之前插入 `adb_keys` 条目（root:root，mode `0100644`）
5. 重新 gzip（level 9，`mtime=0` 保证可复现）
6. 回填 header 里的 `ramdisk_size`
7. **把 ramdisk 区域补零到原来的页对齐长度**，保证尾部 MTK device-tree 区偏移不变
8. 校验新镜像不超过原分区大小

正常输出大概长这样：

```
adbkey.pub     : C:\Users\xxx\.android\adbkey.pub (711 bytes after normalisation)
src            : images/boot_full.bin (16777216 bytes)
page_size      : 2048  header_version=0
ramdisk        : off 0x... size ...
cpio entries   : 4xx
patched default.prop             1037 -> 1037 bytes
patched init.mt6735.usb.rc       2696 -> 2796 bytes
inserted adb_keys           711 bytes
new ramdisk    : raw ... -> ..., gz ... -> ...
wrote          : my_boot.img  16777216 bytes
kernel identical : True
tail identical   : True
```

### 4.（可选）独立验证

```sh
# 参数顺序：<新镜像> <原厂boot> <你的公钥>
python tools/verify_boot2_patch.py  my_boot.img  images/boot_full.bin  %USERPROFILE%\.android\adbkey.pub
```

脚本会**从新镜像重新解出 ramdisk**，逐项核对：kernel 是否逐字节相同、
尾部是否相同、`default.prop` / `init.mt6735.usb.rc` 改动是否正确、
`adb_keys` 是否存在且内容等于你的公钥。

> 原则：**验证必须用独立脚本从新镜像读回，不要相信打包脚本自己的输出。**

---

## 生成 scatter（只下载 boot）

```sh
python tools/make_bootadb_scatter.py  scatter/LF808_MT6737M_scatter.txt  my_scatter.txt  my_boot.img
```

脚本会把**所有其他分区的 `file_name` 改成 `NONE`、`is_download` 改成 `false`**，
只有 `boot` 指向你的镜像。最后会打印：

```
downloadable partitions: ['boot']
```

如果这里不是 `['boot']`，**脚本会直接报错退出**，防止误刷。

> ⚠️ 本仓库 `scatter/LF808_BOOTADB2_scatter.txt` 里的 `file_name` 是
> **作者本机的绝对路径**（`D:/SPFlashTool/boot_adb2.img`）。
> 直接用会找不到文件，请用上面的命令重新生成，或手动改这一行。

---

## 刷入

1. **完全关闭** SP Flash Tool
2. **右键 → 以管理员身份运行** `flash_tool.exe`
3. **Download** 页 → 点 `Scatter-loading` 旁边的 **choose** 按钮 →
   **手动选择** `my_scatter.txt`
   > 不要用下拉历史记录，避免加载到旧文件。
4. 确认：
   - 模式是 `Download only`（不是 `Firmware Upgrade`）
   - 分区列表里**只有 `boot` 一行被勾选**
   - `boot` 行的 Location 显示你的 `my_boot.img`
5. 点 **Download**，工具进入等待设备状态
6. 平板**彻底关机**后插线：
   - 先试不按键直接插（Preloader）
   - 20 秒没反应 → 拔线、重新关机、**按住音量+ 插线约 5 秒**后松手
7. 等绿色 **`Download OK`** 圆圈出现再拔线
   > 16MB 很快，但**中途别碰线、别点 Stop**。
8. 开机。首次启动会比平时慢（要重新 dexopt），耐心等 1-3 分钟

### 判断成功的标志

```sh
# USB 枚举应该从 2008 变成 201D
Get-PnpDevice -Class USB | Where-Object { $_.InstanceId -like "*VID_0E8D*" }

# adb 应该直接是 device，不需要点授权
adb devices
# <序列号>   device
```

---

## 刷完之后（全部走 ADB，不用再刷机）

```sh
# 1. 装桌面（KISS Launcher：开源、无广告、2020 版不用 AndroidX、支持 Android 7 32 位）
adb install kiss.apk

# 2. 设为默认 HOME
adb shell cmd package set-home-activity fr.neamar.kiss/.MainActivity

# 3. 停用 iEnglish
adb shell su -c 'pm disable com.ReadApp.client'

# 4. 解除上网管控（见 docs/04）
```

---

## 风险与兜底

| 风险 | 兜底 |
|---|---|
| boot 刷坏 → 开不了机 | 刷回 `images/boot_full.bin`（原厂 boot，本仓库已含） |
| 改坏了想全部还原 | 用 `scatter/LF808_RESTORE_scatter.txt` 刷回原厂 `system` |
| SPFT 走 Preloader/BROM | **不依赖 boot 能否启动**，所以 boot 坏了也救得回来 |

> 刷 boot 比刷 system 风险高（boot 坏了会真砖），
> 但因为 SPFT 走 Preloader/BROM，**救砖路径始终存在**——
> 这也是为什么必须先有 `preloader` / `lk` 备份。

详见 [07-恢复与救砖.md](07-恢复与救砖.md)。

---

## 附：`repack_boot.py`（第一版）vs `repack_boot2.py`

| | `repack_boot.py` | `repack_boot2.py` |
|---|---|---|
| `default.prop` 改动 | ✅ | ✅ |
| `init.mt6735.usb.rc` 改动 | ✅ | ✅ |
| `/adb_keys` 预置 | ❌ | ✅ |
| 结果 | ADB 出现，但 `unauthorized` | ✅ 直接 `device` |

第一版验证了「改 ramdisk 就能开 ADB」这个方向（USB 从 `2008` 变成 `201D`），
但因为这个 adbd 硬性要求密钥白名单，设备一直显示 `unauthorized`。
第二版就是在此基础上**只增加一个变量**（插入 `adb_keys`）——
**每次刷写只允许一个变量**，这是整个项目最重要的方法论。
