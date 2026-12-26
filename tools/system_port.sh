#!/bin/sh
# 在三星 25G450 上执行。默认只预检；install/uninstall 才写系统文件。
set -eu

MODE=${1:-preflight}
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DRIVER=AppleIntelICLGraphicsMTLDriver.bundle
ESP=/tmp/metalcheck-esp
BACKUP=/System/Volumes/Data/MetalCheck-backup
CONFIG="$ESP/EFI/OC/config.plist"
STATE=/tmp/metalcheck-state
DRIVER_BINARY=AppleIntelICLGraphicsMTLDriver

fail() { printf '错误：%s\n' "$*" >&2; exit 2; }
sudo_check() {
    test "$(sw_vers -buildVersion)" = 25G450 || fail "系统构建不匹配"
    test -d /System/Library/Extensions/"$DRIVER" || fail "缺少原生 ICL 驱动"
    ioreg -rc IOAccelerator | grep -qi 'Intel.*Accelerator' || fail "不是目标 ICL 设备"
    test "$(ioreg -rc IOAccelerator | grep -c '\"MetalPluginName\" = \"AppleIntelICLGraphicsMTLDriver\"')" = 1 || fail "ICL Metal 插件声明不匹配"
    sudo -v || fail "需要管理员权限"
    sudo mkdir -p "$ESP" "$BACKUP"
    sudo diskutil mount -mountPoint "$ESP" disk0s1
    trap 'sudo diskutil unmount "$ESP" >/dev/null 2>&1 || true' EXIT
}
save_original() {
    test -e "$BACKUP/config.plist" || sudo cp "$CONFIG" "$BACKUP/config.plist"
    sudo cp "$CONFIG" "$STATE.plist"
}
validate_payload() {
    test -f "$ROOT/payload/$DRIVER/Contents/MacOS/$DRIVER_BINARY" || fail "缺少驱动"
    codesign --verify --deep --strict "$ROOT/payload/$DRIVER"
    for item in AMFIAnchor.kext MetalCheckAnchor.kext; do
        test -f "$ROOT/$item/Contents/Info.plist" || fail "缺少 $item"
    done
    test -f "$ROOT/config.plist" || fail "缺少 OpenCore 配置"
}
install_payload() {
    test ! -e "/Library/GPUBundles/$DRIVER" || fail "已有 ICL 外部驱动，拒绝覆盖"
    for item in AMFIAnchor.kext MetalCheckAnchor.kext; do
        test ! -e "$ESP/EFI/OC/Kexts/$item" || fail "已有 $item，拒绝覆盖"
    done
    sudo cp -R "$ROOT/payload/$DRIVER" /Library/GPUBundles/"$DRIVER"
    sudo chown -R root:wheel "/Library/GPUBundles/$DRIVER"
    sudo chmod -R u+rwX,go+rX,go-w "/Library/GPUBundles/$DRIVER"
    for item in AMFIAnchor.kext MetalCheckAnchor.kext; do
        test ! -e "$ESP/EFI/OC/Kexts/$item" || fail "已有 $item，拒绝覆盖"
        sudo cp -R "$ROOT/$item" "$ESP/EFI/OC/Kexts/$item"
    done
    sudo cp "$ROOT/config.plist" "$CONFIG"
    sudo plutil -lint "$CONFIG"
}
replace_payload() {
    test -d "/Library/GPUBundles/$DRIVER" || fail "没有可替换的已验证 ICL 外部驱动"
    codesign --verify --deep --strict "/Library/GPUBundles/$DRIVER" || fail "现有驱动签名无效，保留不动"
    sudo rm -rf "$BACKUP/$DRIVER"
    sudo cp -R "/Library/GPUBundles/$DRIVER" "$BACKUP/$DRIVER"
    sudo ditto "$ROOT/payload/$DRIVER" "/Library/GPUBundles/$DRIVER"
    sudo chown -R root:wheel "/Library/GPUBundles/$DRIVER"
    codesign --verify --deep --strict "/Library/GPUBundles/$DRIVER"
    cmp "$ROOT/payload/$DRIVER/Contents/MacOS/$DRIVER_BINARY" \
        "/Library/GPUBundles/$DRIVER/Contents/MacOS/$DRIVER_BINARY" || fail "替换后文件不一致"
}

remove_payload() {
    test -f "$BACKUP/config.plist" || fail "没有可回退的配置备份"
    sudo cp "$BACKUP/config.plist" "$CONFIG"
    sudo rm -rf "$ESP/EFI/OC/Kexts/AMFIAnchor.kext" \
        "$ESP/EFI/OC/Kexts/MetalCheckAnchor.kext" "/Library/GPUBundles/$DRIVER"
    sudo plutil -lint "$CONFIG"
}

case "$MODE" in
    preflight)
        validate_payload
        printf '预检通过：尚未写入目标系统。payload=%s\n' "$ROOT"
        ;;
    install|uninstall)
        sudo_check
        validate_payload
        save_original
        if test "$MODE" = install; then install_payload; else remove_payload; fi
        printf '%s 完成。请人工重启；失败时从 OpenCore 使用备份配置恢复。\n' "$MODE"
        ;;
    replace)
        sudo_check
        validate_payload
        replace_payload
        printf '%s 完成。请人工重启；当前包已备份至 %s。\n' "$MODE" "$BACKUP/$DRIVER"
        ;;
    *) fail "用法：$0 [preflight|install|replace|uninstall]" ;;
esac
