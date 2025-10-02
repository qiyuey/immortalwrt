# 采集和报告

在本地用 `umask 077` 和 `mktemp -d` 建工作目录，设 `ROUTER` 为用户已授权的 SSH 目标、`WORK` 为该绝对路径。用已有 SSH 主机密钥验证。示例采用标准 ImmortalWrt 备份选项，先用设备上的 `sysupgrade -h` 核对版本支持。

```sh
ssh "$ROUTER" 'sysupgrade -b -' > "$WORK/backup.tar.gz"
ssh "$ROUTER" 'sysupgrade -l' > "$WORK/backup.list"
ssh "$ROUTER" 'sysupgrade -u -l' > "$WORK/reduced.list"
ssh "$ROUTER" 'for f in /etc/sysupgrade.conf /lib/upgrade/keep.d/*; do
    [ -f "$f" ] || continue
    printf "\n@@ %s\n" "$f"
    cat "$f"
done' > "$WORK/keep-rules"
```

标准 APK 设备可把 `/lib/apk/db/installed` 的文本归属表复制到工作目录，传给 `--apk-db`。其他包管理器按设备查询文件归属并另行补记，不把缺失归属当成卸载证据。显式 keep 规则不匹配的备份成员，可能因为包配置被修改而选入。也可能是版本特有的合成条目，例如 `/etc/uci-defaults/10_disable_services`，应对照设备的 sysupgrade 实现。

```sh
ssh "$ROUTER" 'set -o pipefail
while IFS= read -r path; do
    case "$path" in /*) ;; *) exit 1 ;; esac
    printf "%s" "$path"
    for root in "" /rom; do
        file="$root$path"
        if [ -L "$file" ]; then
            hash=$(busybox readlink -n "$file" | busybox sha256sum) || exit 1
            printf "\tl:%s" "${hash%% *}"
        elif [ -f "$file" ]; then
            hash=$(busybox sha256sum < "$file") || exit 1
            printf "\tf:%s" "${hash%% *}"
        else
            printf "\t-"
        fi
    done
    printf "\n"
done' < "$WORK/backup.list" > "$WORK/live-rom.tsv"

python3 scripts/reconcile.py "$WORK/backup.tar.gz" \
    --snapshots "$WORK/live-rom.tsv" --reduced-list "$WORK/reduced.list" \
    --keep-rules "$WORK/keep-rules" > "$WORK/reconciliation.csv"
```

从技能目录运行 Python 命令。CSV 记录路径、类型、大小、归属、保留规则、快照比较和 `-u` 是否选入，不输出原文、链接目标或哈希。快照比较的是内容及链接目标，而不是权限、所有者或 ACL；如清理依据涉及权限，另行检查。路径含换行或制表符不适用上述行格式，改用单文件查询。对账后在分析结果里补充实际用途、状态和处理建议，不把空白或未采集值解释为无对应项。
