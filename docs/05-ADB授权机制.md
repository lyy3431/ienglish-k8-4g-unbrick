# 05 · ADB 授权机制：为什么只有一台电脑能连上

> 刷完 boot 之后，一个常见疑问：
> 「为什么我的电脑能 `adb shell`，换一台电脑就显示 `unauthorized`？」
> 这篇把机制讲清楚，全部是实机取证。

## 现象

```
# 本机
adb devices
<序列号>   device          ← 正常

# 另一台电脑
adb devices
<序列号>   unauthorized    ← 卡死，且平板上弹不出授权对话框
```

## 实测证据

```sh
# ① ramdisk 里的公钥白名单
adb shell "su -c 'ls -l /adb_keys; cat /adb_keys'"
# -rw-r--r-- 1 root root 711 1970-01-01 08:00 /adb_keys
# QAAAAIte2EHdZgE8KrBFNL+OhZBvSWD2Ri16z9MCmEscMXrht72nTSFklxXBYkd7b5tu...  @unknown

# ② 运行时授权库
adb shell "su -c 'ls -l /data/misc/adb/adb_keys'"
# ls: /data/misc/adb/adb_keys: No such file or directory

# ③ 相关属性
adb shell "getprop | grep -i adb"
# [init.svc.adbd]: [running]
# [persist.sys.usb.config]: [mtp,adb]     ← 改动 1 的产物
# [ro.adb.secure]: [0]                    ← 看着像"不需要授权"？没用
# [sys.usb.config]: [mtp,adb]
# [sys.usb.state]: [mtp,adb]

# ④ adbd 里有没有 ro.adb.secure 这个字符串
adb shell "su -c 'strings /sbin/adbd | grep -i adb.secure'"
# NOT FOUND
```

对照本机 `~/.android/adbkey.pub`（710 字节）：
**与设备 `/adb_keys` 里那唯一一把 key 逐字节一致**（设备侧多一个换行）。

## 机制

### 1. 授权是绑在「哪把钥匙」上，不是「哪台设备」

`/adb_keys` 是 adbd 的**公钥白名单**。adb 客户端连上来时，
会拿自己的私钥做一次挑战-应答；公钥在白名单里 → 放行，否则 → `unauthorized`。

设备上的白名单**只有一把 key**，就是当初打包 boot 时塞进去的那台电脑的公钥。

### 2. `/data/misc/adb/adb_keys` 不存在 = 从没通过 UI 授权过

这个文件是「允许 USB 调试」对话框点「允许」之后，adbd 写入新公钥的地方。
它**不存在**，说明：

- 所有授权都来自 ramdisk 预置
- **从来没有任何电脑通过对话框被授权过**

### 3. 这个 adbd 硬性要求白名单，`ro.adb.secure=0` 无效

`ro.adb.secure` 的值是 `0`，但**adbd 二进制里根本没有这个字符串**。

标准 AOSP 的 adbd 会在启动时读 `ro.adb.secure` 决定是否要求授权。
这台设备的定制 adbd **不走这条逻辑**——它无条件要求密钥白名单。

> 📌 **方法论**：**不要凭属性名推断程序行为。**
> 改 `ro.adb.secure` 之前先 `strings` 确认这个字符串真的存在于二进制里。
> 作者当年就是先改了属性、发现无效，才去 `strings` 的。

### 4. 为什么平板弹不出「允许 USB 调试」

正常流程是：陌生电脑连上 → adbd 通知 framework → 弹出对话框 →
用户点「允许」→ 公钥写进 `/data/misc/adb/adb_keys`。

这台平板**弹不出这个对话框**（这正是当初被迫走「预置 key」路线的原因），
所以对话框这条路走不通，白名单只能靠刷机预置。

---

## 换电脑想用怎么办

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **A. 共用钥匙** | 把本机 `~/.android/adbkey` + `adbkey.pub` 拷到对方电脑的 `%USERPROFILE%\.android\` | 零改动，立刻可用 | **两台电脑共用一把私钥**，等于把钥匙给了对方；且任意一台泄露都能控制设备 |
| **B. 追加公钥**（推荐） | 把对方电脑的 `adbkey.pub` 追加到设备的 `/data/misc/adb/adb_keys` | 每台电脑独立钥匙；只存公钥；能持久化 | 需要 root；改完要重启 adbd 或重插 USB |
| C. 点对话框授权 | 在平板上点「允许 USB 调试」 | 标准做法 | **大概率弹不出来**，别指望 |

### 方案 B 的做法

```sh
# 1. 拿到对方电脑的公钥（让对方执行）
adb keygen   # 或直接 cat %USERPROFILE%\.android\adbkey.pub

# 2. 在设备上追加（注意保持 root:shell 640 权限，adbd 要能读）
adb push their_adbkey.pub /data/local/tmp/
adb shell "su -c 'cat /data/local/tmp/their_adbkey.pub >> /data/misc/adb/adb_keys; \
  chown root:shell /data/misc/adb/adb_keys; chmod 640 /data/misc/adb/adb_keys; \
  restorecon /data/misc/adb/adb_keys'"

# 3. 重启 adbd（或重插 USB）
adb shell "su -c 'killall adbd'"
```

> ⚠️ 方案 B **作者未实测**，按 adbd 加载两个路径的原理推导。
> 实测过的是「预置进 ramdisk」这条（方案 B 的 ramdisk 版本）。
>
> 如果你要走方案 B，注意：一旦 `/data/misc/adb/adb_keys` 里有内容，
> 它会成为**额外的**白名单来源，不会覆盖 ramdisk 里的那把。

### 方案 A 的安全提醒

`adbkey`（无扩展名那个）是**私钥**。拷给别人的电脑意味着：
- 对方能完全控制设备（`adb shell`、`adb install`、root 权限）
- 私钥泄露后任何人都能用它连你的设备（需要物理接触）

**只在完全信任对方时用。**

---

## 验证你的镜像确实会授权你的电脑

打包完之后、刷之前，可以先确认：

```sh
# 从镜像里解出 /adb_keys，和你的公钥比对
python tools/verify_img_key.py my_boot.img %USERPROFILE%\.android\adbkey.pub
```

刷完之后：

```sh
# 设备上的白名单内容
adb shell "su -c 'cat /adb_keys'"
# 应该和你本机 ~/.android/adbkey.pub 一致
```

## 一句话总结

**这个 adbd 不认属性、只认钥匙。**
授权是刷机时预置进去的，绑定的是**当初那台电脑的密钥**，
换电脑必须显式把新公钥加进白名单（或直接共用同一把私钥）。
