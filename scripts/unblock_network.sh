#!/system/bin/sh
# 解除 iEnglish K8 4G 的上网管控
#
# 根因：系统应用 com.mid.netiptables 开机往 iptables OUTPUT 链写规则，
#       按 HTTP Host 头打 mark，只有 9 个白名单域名放行，其余 REJECT。
#       ICMP 不受影响，所以表现为「ping 通但网页打不开」。
#
# 用法（电脑端执行）：
#   adb shell sh /data/local/tmp/unblock_network.sh
#
# 需要 root（设备 SELinux 为 permissive，su 可用）。

set -e

PKG="com.mid.netiptables"
BACKUP="/data/local/tmp/iptables_backup.txt"

echo "=== 1/5 备份当前 iptables 规则 ==="
iptables-save > "$BACKUP" 2>/dev/null && echo "已备份到 $BACKUP" || echo "备份失败（继续）"

echo
echo "=== 2/5 当前 OUTPUT 链（清理前）==="
iptables -S OUTPUT

echo
echo "=== 3/5 清空 OUTPUT 链 ==="
iptables -F OUTPUT
echo "已清空"

echo
echo "=== 4/5 隐藏并停用管控应用 ==="
# 注意：只 pm disable 会被系统恢复，必须配合 pm hide
pm hide "$PKG" 2>/dev/null && echo "pm hide  OK" || echo "pm hide  跳过（可能已隐藏）"
pm disable "$PKG" 2>/dev/null && echo "pm disable  OK" || echo "pm disable  跳过（可能已停用）"

echo
echo "=== 5/5 验证 ==="
echo "--- OUTPUT 链（清理后，应只剩标准链）---"
iptables -S OUTPUT

echo
echo "--- 管控应用状态 ---"
dumpsys package "$PKG" 2>/dev/null | grep -E "hidden|enabled=" | head -5

echo
echo "--- 管控进程（应无输出）---"
ps | grep -i netiptables | grep -v grep || echo "（无进程，符合预期）"

echo
echo "=== 完成 ==="
echo "请重启设备后再次执行以下命令确认持久化："
echo "  adb shell \"su -c 'iptables -S OUTPUT'\""
echo "期望：只剩 oem_out / firewall / fw_OUTPUT / st_OUTPUT / bw_OUTPUT 等标准链"
echo
echo "真实 HTTP 连通性测试（不要用 ping，ICMP 不受管控影响）："
echo "  adb shell curl -sI http://www.baidu.com | head -1"
