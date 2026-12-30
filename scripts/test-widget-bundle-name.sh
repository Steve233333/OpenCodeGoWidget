#!/bin/bash
# 防回归：macOS 27 的 ExtensionKit 会拒绝位于中文 .app 包名内的 WidgetKit 扩展。
# 磁盘包名保持 ASCII，中文只作为 Info.plist 显示名，并负责迁移旧中文路径。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$ROOT/build.sh"
fail=0

check() {
  local pattern="$1"
  local message="$2"
  if ! grep -Fq -- "$pattern" "$BUILD"; then
    echo "  ❌ $message"
    fail=1
  else
    echo "  ✅ $message"
  fi
}

echo "==> 小组件宿主包名自检"
if rg -n '^APP_BUNDLE_NAME="[^"]*[^ -~][^"]*"' "$BUILD" >/dev/null 2>&1; then
  echo "  ❌ APP_BUNDLE_NAME 含非 ASCII 字符：WidgetKit 在 macOS 27 会报 not inside its containing app"
  fail=1
else
  echo "  ✅ 磁盘上的 APP_BUNDLE_NAME 仅使用 ASCII"
fi

check 'APP_NAME="OpenCodeGoWidget"' "宿主可执行文件名为 OpenCodeGoWidget"
check 'APP_BUNDLE_NAME="$APP_NAME"' "宿主 .app 文件名复用 ASCII APP_NAME"
check 'APP_DISPLAY_NAME="OpenCode 小组件"' "中文显示名独立保存"
check '<key>CFBundleName</key><string>${APP_DISPLAY_NAME}</string>' "CFBundleName 使用中文显示名"
check '<key>CFBundleDisplayName</key><string>${APP_DISPLAY_NAME}</string>' "CFBundleDisplayName 使用中文显示名"
check 'LEGACY_APP_BUNDLE_NAME="OpenCode 小组件"' "保留旧中文包名用于一次性迁移"
check 'pluginkit -r "$LEGACY_APP/Contents/PlugIns/${WIDGET_NAME}.appex"' "安装前撤销旧中文路径的扩展登记"
check 'rm -rf "$LEGACY_APP"' "安装时清掉旧中文路径副本"
check 'killall extensionkitservice' "注册后清掉 ExtensionKit 旧解析缓存"

if [ "$fail" -ne 0 ]; then
  exit 1
fi
