#!/bin/bash
set -euo pipefail

SOURCE="/Applications/ChatGPT.app"
PATCHED="$HOME/Applications/ChatGPT-Patched.app"
BASE="$HOME/.codex/picker-patch"
MARKER="$BASE/patch-state.json"
LOG="$BASE/patch.log"
AGENT_LABEL="com.steve233.codex-picker-patch"
AGENT_PLIST="$HOME/Library/LaunchAgents/$AGENT_LABEL.plist"
CODEX_HOME_DIR="$HOME/.codex-deepseek"
# 兼容补丁代际号。官方版本号相同不代表现有副本已经包含本轮修法，安装器/--install
# 用它强制重建一次。以后修改 asar 补丁语义时必须同步递增。
PATCH_REVISION="20261224.1"

# Self-signed code signing identity (Plan B): stable TCC authorization across
# rebuilds. Keychain lives at ~/Library/Keychains/codex-signing.keychain-db.
SIGN_IDENTITY="Codex Patched Signing"
SIGN_KEYCHAIN="$HOME/Library/Keychains/codex-signing.keychain-db"
SIGN_KEYCHAIN_PASS="$(cat "$HOME/.codex/picker-patch/.keychain-pass" 2>/dev/null | tr -d " \n\r" || true)"; [[ -z "$SIGN_KEYCHAIN_PASS" ]] && SIGN_KEYCHAIN_PASS="0000"  # fallback 兼容旧机，回退后 TCC 会提示重授

# 模型可见性过滤：把 `authMethod !== amazonBedrock ? availableModels.has(...) : !hidden`
# 里的 `!==` 翻成 `===`，非 Bedrock 账号就走 `!hidden` 分支，自定义（DeepSeek）
# 模型不会再被 availableModels 过滤掉。
#
# 上游改写过三次形态，正则必须同时吃下历史与当前两种字面量位置：
#   26.810-26.1027：useHiddenModels&&r!==`amazonBedrock`      （标识符在前，模板串在后）
#   26.1103+      ：useHiddenModels&&"amazonBedrock"!==a      （字面量在前，双引号）
#   26.1201+      ：整套 useHiddenModels/availableModels 过滤被移除，model/list
#                   改为 provider-scoped；新 codex CLI 直接返回自定义 provider 的模型。
# 事故：26.1103 只把字面量挪到运算符前面 + 换成双引号，旧正则 occurrences=0 →
# ABORTED:pattern-count → 安装器退化成放一份未打补丁的官方原版（下拉里没有 DeepSeek 模型）。
PATTERNS=('a.useHiddenModels&&i!==`amazonBedrock`' 'i.useHiddenModels&&r!==`amazonBedrock`')
PATTERN_REGEX='useHiddenModels&&[^=!]*(["`]amazonBedrock["`][[:space:]]*!==|!==[[:space:]]*["`]amazonBedrock["`])'
PATCHED_REGEX='useHiddenModels&&[^=!]*(["`]amazonBedrock["`][[:space:]]*===|===[[:space:]]*["`]amazonBedrock["`])'
# 0.169+ 的 providerScopedModelList 功能是官方原生兼容自定义 provider 的稳定结构标记。
# 只有它存在且旧过滤器已完全消失时，才允许跳过模型可见性补丁；两者同时出现仍拒绝。
MODEL_FILTER_NATIVE_MARKER='providerScopedModelList:"0.169.0-alpha.1"'
# 26.1103 浏览器 IPC 修复必须写在 app.asar 的源头。只改
# plugins/cache/.../.mcp.json 不够：新版每次启动都会重新生成它并把 wrapper 冲掉。
CUA_PATCHED_MARKER='args:[t+"/w.cjs",h],command:f'
# 26.1117 浏览器收尾标记：App 只在 agentMessage.phase=="commentary" 时解析
# ::browser-complete{...}，而 Go 直通的 Responses 上游不返回 phase，内部标记会
# 原样显示。把解析门禁去掉（普通文本解析器返回 undefined，不受影响）。
BROWSER_PATCHED_MARKER='browser-phase-patch'
I18N_TRUE_REGEX='get\(["`]enable_i18n["`],!0\)'
I18N_FALSE_REGEX='get\(["`]enable_i18n["`],!1\)'
PATTERN="$PATTERN_REGEX"
PATCH_FROM='!=='
PATCH_TO='==='
SILENT=0

log() {
  local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
  mkdir -p "$BASE"
  echo "$msg" >> "$LOG"
  if [ "$SILENT" -ne 1 ]; then echo "$msg"; fi
}

resolve_source() {
  if [ -d "$SOURCE" ] && [ -f "$SOURCE/Contents/Info.plist" ]; then
    echo "$SOURCE"
  elif [ -d "$HOME/Applications/ChatGPT.app" ] && [ -f "$HOME/Applications/ChatGPT.app/Contents/Info.plist" ]; then
    echo "$HOME/Applications/ChatGPT.app"
  else
    echo "$SOURCE"
  fi
}

app_version() {
  local src
  src=$(resolve_source)
  local plist="$src/Contents/Info.plist"
  if [ ! -f "$plist" ]; then echo "unknown"; return; fi
  # PlistBuddy prints "File Doesn't Exist, Will Create..." to stdout on missing file,
  # so pre-check existence and silence both stdout/stderr on error paths
  local v
  v=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$plist" 2>/dev/null) || v="unknown"
  # filter out PlistBuddy's creation message if it leaked
  if [[ "$v" == *"Will Create"* ]] || [[ "$v" == *"Does Not Exist"* ]]; then echo "unknown"; else echo "$v"; fi
}

patched_running() {
  pgrep -f "$PATCHED/Contents/MacOS" >/dev/null 2>&1
}

get_marker_version() {
  if [ -f "$MARKER" ]; then
    sed -nE 's/.*"sourceVersion": *"([^"]*)".*/\1/p' "$MARKER" 2>/dev/null | head -1 || true
  fi
}

get_marker_revision() {
  if [ -f "$MARKER" ]; then
    sed -nE 's/.*"patchRevision": *"([^"]*)".*/\1/p' "$MARKER" 2>/dev/null | head -1 || true
  fi
}

patched_identity_ok() {
  local plist="$PATCHED/Contents/Info.plist"
  [ -f "$plist" ] || return 1
  local bundle_id
  bundle_id=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$plist" 2>/dev/null || true)
  [ "$bundle_id" = "com.steve233.codex-patched" ] || return 1
  [ -x "$PATCHED/Contents/MacOS/ChatGPT.bin" ] || return 1
  [ -s "$PATCHED/Contents/MacOS/ChatGPT" ] || return 1
}

is_patched() {
  local asar="$PATCHED/Contents/Resources/app.asar"
  [ -f "$asar" ] || return 1
  # 2026-12-12 事故：副本被 Sparkle 自动升级成官方 26.1209 后，bundle id 变回
  # com.openai.codex，启动器 / CODEX_HOME / 自签全丢；但 26.1201+ 官方 asar 本身
  # 就带 providerScopedModelList 标记 —— 旧逻辑只查这个标记，把「官方原版」误判成
  # 「已打补丁」，配置流程跳过重建，最后版本闸门报「副本未同步」。
  # 先认结构性身份（独立 bundle id + ChatGPT.bin 启动器），再谈补丁特征。
  patched_identity_ok || return 1
  # 只有模型可见性是所有支持版本都必须有的核心补丁。CUA / 离线语言 /
  # browser-complete 是后续版本才出现的兼容补丁；旧版没有对应源码时应明确跳过，
  # 不能因此把一份健康副本永久判成 unpatched。
  if grep -aqE "$PATCHED_REGEX" "$asar" 2>/dev/null; then
    return 0
  fi
  # 26.1201+：官方移除旧过滤器，provider-scoped model/list 可直接返回自定义模型。
  grep -aqF "$MODEL_FILTER_NATIVE_MARKER" "$asar" 2>/dev/null \
    && ! grep -aqF 'useHiddenModels' "$asar" 2>/dev/null
}

sparkle_defaults_off() {
  # Info.plist 的 SU* 开关会被用户级 defaults 覆盖（事故里 SUAutomaticallyUpdate=1），
  # 所以重建后把这几项按 bundle id 写死为关闭，并清掉已下载/已见版本的缓存，
  # 避免副本在用户不知情时又把自己升级成官方原版。
  local domain="com.steve233.codex-patched"
  defaults write "$domain" SUEnableAutomaticChecks -bool false 2>/dev/null || true
  defaults write "$domain" SUAutomaticallyUpdate -bool false 2>/dev/null || true
  defaults write "$domain" SUAllowsAutomaticUpdates -bool false 2>/dev/null || true
  defaults delete "$domain" SULastCheckTime >/dev/null 2>&1 || true
  defaults delete "$domain" CodexSparkleSeenUpdateVersions >/dev/null 2>&1 || true
  rm -rf "$HOME/Library/Caches/$domain/org.sparkle-project.Sparkle"
  log "sparkle auto-update disabled in user defaults; update cache cleared"
}

# 2026-10-22：副本**体检**。光看 asar 里有没有补丁特征不够 ——
# 一个被中断/被改坏的副本可能还留着补丁特征，但签名已经失效（macOS 报"已损坏"）。
# 点「配置」时先体检，坏了就重建，做到"不论怎么折腾，点一次就修好"。
copy_healthy() {
  [ -d "$PATCHED" ] || return 1
  is_patched || return 1
  local bindir="$PATCHED/Contents/MacOS"
  [ -s "$bindir/ChatGPT" ] || return 1
  codesign --verify --deep --strict "$PATCHED" >/dev/null 2>&1 || return 1
  return 0
}

# 官方改布局会让 ~/.local/bin/codex 变成**悬空软链**（26.930 把 CLI 从
# Contents/Resources/codex 挪到 Contents/Resources/codex-cli/bin/codex）—— 手机端
# ccpocket 桥的 PATH 第一项就是这个软链，悬空就起不来会话。只在软链已存在时维护它，
# 绝不主动创建（别人的机器上可能故意没有这个软链）。
ensure_cli_symlink() {
  local link="$HOME/.local/bin/codex" target="" cand
  [ -L "$link" ] || return 0
  for cand in "$PATCHED/Contents/Resources/codex-cli/bin/codex" \
              "$PATCHED/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex" \
              "$PATCHED/Contents/Resources/codex"; do
    [ -s "$cand" ] && { target="$cand"; break; }
  done
  if [ -z "$target" ]; then
    log "WARN: 找不到 CLI 入口，跳过 codex 软链维护"
    return 0
  fi
  if [ "$(readlink "$link")" = "$target" ]; then
    log "codex CLI 软链无需变更 ($target)"
  elif ln -sfn "$target" "$link"; then
    log "codex CLI 软链已重指 → $target"
  else
    log "WARN: codex 软链重指失败 ($link)"
  fi
}

ensure_cua_wrapper() {
  local wrapper="$CODEX_HOME_DIR/w.cjs"
  local patcher="$BASE/scripts/patch-cua-mcp.py"
  local node_bin="$PATCHED/Contents/Resources/cua_node/bin/node"
  local node_repl="$PATCHED/Contents/Resources/cua_node/bin/node_repl"
  local manifest
  local patched=0

  [ -f "$BASE/scripts/cua-node-wrapper.cjs" ] || {
    log "WARN: CUA wrapper source missing"
    return 0
  }
  [ -f "$patcher" ] || {
    log "WARN: CUA manifest patcher missing"
    return 0
  }
  [ -x "$node_bin" ] && [ -x "$node_repl" ] || {
    log "WARN: patched CUA runtime missing, cannot install wrapper"
    return 0
  }

  /usr/bin/install -m 600 "$BASE/scripts/cua-node-wrapper.cjs" "$wrapper.tmp"
  mv -f "$wrapper.tmp" "$wrapper"

  while IFS= read -r -d '' manifest; do
    if python3 "$patcher" "$manifest" "$node_bin" "$wrapper" "$node_repl" >>"$LOG" 2>&1; then
      patched=$((patched + 1))
    else
      log "WARN: failed to patch CUA manifest $manifest"
    fi
  done < <(find "$CODEX_HOME_DIR/plugins/cache/openai-bundled/unified-computer-use" \
    -path '*/.mcp.json' -type f -print0 2>/dev/null)

  log "CUA node_repl wrapper installed at $wrapper (manifests checked: $patched)"
}

build_patched() {
  log "== build patched copy =="
  # Resolve actual source location (handles /Applications vs ~/Applications installs)
  local actual_source
  actual_source=$(resolve_source)
  if [ "$actual_source" != "$SOURCE" ]; then
    log "source resolved to $actual_source (canonical $SOURCE missing)"
    SOURCE="$actual_source"
  fi
  local version
  version=$(app_version)
  log "source version: $version"

  if [ "$version" = "unknown" ] || [ ! -d "$SOURCE" ]; then
    log "ERROR: cannot read source app"
    exit 1
  fi

  if patched_running; then
    log "ERROR: patched copy is running, cannot rebuild"
    exit 1
  fi

  # Safety: never touch CODEX_HOME. Only the patched app bundle is rebuilt.
  case "$PATCHED" in
    "$CODEX_HOME_DIR"|"$CODEX_HOME_DIR"/*|"$(dirname "$PATCHED")")
      log "FATAL: PATCHED path collides with CODEX_HOME, refusing"
      exit 1 ;;
  esac

  # 2026-10-22：**原子重建**（替换 2026-09-04 的"先备份、再原地重建"）。
  # 旧流程的问题：先把正式路径上的旧副本 mv 成备份，再把官方版 cp 到正式路径原地改。
  # 那一两分钟里，正式路径上是个半成品（asar 已改、签名没重做、启动器没编好）：
  #   * 用户这时双击 ChatGPT-Patched，macOS 直接报"已损坏，无法打开"；
  #   * 任务中途被取消/关机，半成品还会留在正式路径上，之后也开不了。
  # 现在改成：先在暂存目录里建好、验签通过，再原子换入 ——
  # 正式路径上永远是"旧的好的"或"新的好的"，没有半成品窗口。
  local PATCH_BAK="" STAGING=""
  STAGING="$(dirname "$PATCHED")/ChatGPT-Patched.new.$(date '+%Y%m%d-%H%M%S')"
  # 上次任务被 kill 时可能留下暂存目录，先清干净（只清 .new.*，绝不碰正式路径）
  rm -rf "$(dirname "$PATCHED")"/ChatGPT-Patched.new.* 2>/dev/null || true
  mkdir -p "$(dirname "$PATCHED")"

  discard_staging() {
    # $1 = 步骤名。失败只丢暂存目录；正式路径上的旧副本原封不动，不需要"恢复"。
    local step="$1"
    if [ -n "$STAGING" ] && [ -d "$STAGING" ]; then
      rm -rf "$STAGING"
      log "ABORTED:$step (暂存目录已清理，正式路径上的旧副本未受影响)"
    else
      log "ABORTED:$step (正式路径上的旧副本未受影响)"
    fi
    # 兜底（2026-10-22）：**绝不给用户留一个打不开的壳**。
    # 正式路径上连一个能用的副本都没有（首次安装 + 补丁没适配上这版官方）时，
    # 放一份官方原版进去：能打开，只是模型过滤没打补丁。
    # 退出码 2 = "副本可用，但未打补丁"（App 显示黄色提示，不是红色失败）。
    if [ ! -d "$PATCHED" ] || ! copy_healthy; then
      log "WARN: 正式路径上没有可用的副本，放一份官方原版进去（能打开，模型过滤未打补丁）"
      if [ -d "$PATCHED" ]; then
        # 坏副本先挪走（cp -R 到已存在的目录会变成"拷进去"，必须先腾位置）
        local bad_bak="$(dirname "$PATCHED")/ChatGPT-Patched.broken.$(date '+%Y%m%d-%H%M%S')"
        if mv "$PATCHED" "$bad_bak" 2>/dev/null; then
          log "损坏副本已挪走 -> $bad_bak"
        else
          rm -rf "$PATCHED"
        fi
      fi
      if cp -R "$SOURCE" "$PATCHED" 2>/dev/null; then
        codesign --force --deep --sign - "$PATCHED" >/dev/null 2>&1 || true
        log "已放置官方原版副本（未打补丁）"
        exit 2
      else
        log "ERROR: 官方原版也复制失败，请检查磁盘空间"
      fi
    fi
    exit 1
  }
  cleanup_backup() {
    if [ -n "$PATCH_BAK" ] && [ -d "$PATCH_BAK" ]; then
      rm -rf "$PATCH_BAK"
      log "backup removed ($PATCH_BAK)"
    fi
  }

  cp -R "$SOURCE" "$STAGING"
  log "copied source -> $STAGING"

  local asar="$STAGING/Contents/Resources/app.asar"
  local plist="$STAGING/Contents/Info.plist"

  # Unique-occurrence check: abort if the pattern moved (upstream rebuild).
  local matches off snippet within model_filter_native=0
  matches=$(grep -aboE "$PATTERN_REGEX" "$asar" 2>/dev/null | wc -l | tr -d ' ' || true)
  if [ "$matches" -eq 1 ]; then
    off=$(grep -aboE "$PATTERN_REGEX" "$asar" 2>/dev/null | head -1 | cut -d: -f1)
    snippet=$(grep -aoE "$PATTERN_REGEX" "$asar" 2>/dev/null | head -1)
    within=$(printf '%s' "$snippet" | grep -aboF "$PATCH_FROM" | head -1 | cut -d: -f1)
    if [ -z "$within" ]; then
      log "ERROR: cannot locate $PATCH_FROM within matched pattern, refusing"
      discard_staging "pattern-locate"
    fi
    off=$((off + within))
    printf '%s' "$PATCH_TO" | dd of="$asar" bs=1 seek="$off" count="${#PATCH_TO}" conv=notrunc 2>/dev/null
  elif [ "$matches" -eq 0 ] \
       && grep -aqF "$MODEL_FILTER_NATIVE_MARKER" "$asar" 2>/dev/null \
       && ! grep -aqF 'useHiddenModels' "$asar" 2>/dev/null; then
    model_filter_native=1
    log "model visibility patch skipped: upstream provider-scoped model/list is native"
  else
    log "ERROR: pattern occurrences=$matches (expected 1) for regex $PATTERN_REGEX, refusing to patch. App may have a code change."
    discard_staging "pattern-count"
  fi

  # 2026-10-22：必须校验**暂存目录里这份** asar。is_patched() 读的是正式路径，
  # 原子重建后正式路径上还是旧包（甚至还没建），拿它校验会永远失败。
  if [ "$model_filter_native" -eq 0 ] \
       && ! grep -aqE "$PATCHED_REGEX" "$asar" 2>/dev/null; then
    log "ERROR: patch byte verification failed, discarding staged copy"
    discard_staging "byte-verify"
  fi
  if [ "$model_filter_native" -eq 0 ]; then
    log "pattern '$PATTERN' patched ($PATCH_FROM -> $PATCH_TO) at offset $off"
  else
    log "pattern '$PATTERN' verified unnecessary (native provider-scoped model/list)"
  fi

  # Disable Sparkle updates in the patched copy: replace the feed URL with a
  # same-length RFC-2606 reserved host (always fails DNS) so the in-app
  # "Check for Updates" action can never download a fresh official bundle.
  #
  # 2026-12-12 二次事故：有人（我）顺手把同一个地址在 CodexCLI 二进制里也 dd
  # 掉了。那个二进制在 Contents/Resources 下，`codesign --deep` **不会**把它
  # 当嵌套代码重签（Authority 还是 OpenAI，但页面哈希已对不上）；启动时内核
  # 以 SIGKILL (Code Signature Invalid) 杀掉 codex 子进程，桌面端读不到
  # startup policy，报「无法加载组织设置」。所以这里只改 app.asar，绝不再碰
  # CodexCLI 二进制；Sparkle 的收口靠 Info.plist + 用户 defaults + 清缓存。
  local feed_old='https://persistent.oaistatic.com/codex-app-prod/appcast.xml'
  local feed_new='https://invalidx.invalid.invalid/codex-app-prod/appcast.xml'
  if [ ${#feed_old} -ne ${#feed_new} ]; then
    log "ERROR: sparkle feed replacement length mismatch (${#feed_old} vs ${#feed_new}), refusing"
    discard_staging "feed-length"
  fi
  local feed_matches
  feed_matches=$(grep -aboF "$feed_old" "$asar" 2>/dev/null | wc -l | tr -d ' ' || true)
  if [ "$feed_matches" -eq 1 ]; then
    local feed_off
    feed_off=$(grep -aboF "$feed_old" "$asar" 2>/dev/null | head -1 | cut -d: -f1)
    printf '%s' "$feed_new" | dd of="$asar" bs=1 seek="$feed_off" count=${#feed_old} conv=notrunc 2>/dev/null
    log "sparkle feed URL disabled (offset $feed_off)"
  elif [ "$feed_matches" -eq 0 ]; then
    log "WARN: sparkle feed URL not found (code change?), skipping"
  else
    log "ERROR: sparkle feed URL occurrences=$feed_matches (expected 1), refusing"
    discard_staging "feed-multi"
  fi

  # 26.901+: Electron validates per-file asar integrity on every read, using the
  # "integrity" objects in the asar header (mismatch => instant silent exit(1),
  # no window -- a rebuilt copy "won't open"). Same-length byte edits keep all
  # offsets valid, so: (1) picker single-line fix with space padding (no asar
  # repack, no npx needed), (2) recompute every per-file integrity hash in
  # place (same length -- the C++ layer FATALs on missing entries, so they
  # cannot be removed), (3) sha256(new header JSON) back into Info.plist
  # ElectronAsarIntegrity (the archive-level gate is fail-closed).
  # python 用 -u 关闭块缓冲，心跳日志才能实时写入文件
  local webview_asar="$STAGING/Contents/Resources/webview.asar"
  if [ -f "$webview_asar" ]; then
    # 26.1201 moved the renderer UI into Resources/webview.asar. The i18n
    # loader therefore no longer exists in app.asar. Patch it first, update
    # its plist archive hash, then let the app.asar block below recompute the
    # combined framework digest from both asar entries.
    if ! python3 -u - "$webview_asar" "$plist" >>"$LOG" 2>&1 <<'PYEOF'
import hashlib, json, os, plistlib, re, struct, sys

asar, plist = sys.argv[1], sys.argv[2]
with open(asar, 'rb') as f:
    raw = f.read()
_payload_size, header_size, _header_string_size, json_size = struct.unpack('<IIII', raw[:16])
blob = raw[16:16 + json_size]
header, end = json.JSONDecoder().raw_decode(blob.decode('utf-8'))
assert end == len(blob), 'webview asar header length mismatch'
assert 'files' in header, 'webview asar header parse failed'
hstart, hend = 16, 16 + end
buf = bytearray(raw)
assert len(buf) == len(raw)

old = b'get("enable_i18n",!1)'
new = b'get("enable_i18n",!0)'
count = buf.count(old)
assert count <= 1, 'webview i18n default: found %d, expected at most 1' % count
if count:
    buf = buf.replace(old, new)
    print('offline i18n default (webview.asar): 1 occurrence(s) patched')
else:
    print('offline i18n default (webview.asar): already patched or source absent - skipped')

# 26.1201 moved the ::browser-complete parser into webview.asar too. Remove
# its commentary-phase gate; ordinary text still returns undefined, so only
# the internal completion marker changes rendering.
BROWSER_GATE_RE = re.compile(
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\?\.phase==="commentary"(?:'
    rb'\?(?:\(0,)?([A-Za-z_$][A-Za-z0-9_$]*)(?:\._\)|\._)'
    rb'\(([A-Za-z_$][A-Za-z0-9_$]*),([A-Za-z_$][A-Za-z0-9_$]*)\)(?::void 0)?'
    rb'|&&(?:\(0,)?([A-Za-z_$][A-Za-z0-9_$]*)(?:\._\)|\._)'
    rb'\(([A-Za-z_$][A-Za-z0-9_$]*),([A-Za-z_$][A-Za-z0-9_$]*)\)'
    rb')'
)
browser_hits = list(BROWSER_GATE_RE.finditer(buf))
assert len(browser_hits) <= 1, (
    'webview browser-complete phase gate: found %d, expected at most 1'
    % len(browser_hits))
if not browser_hits:
    print('webview browser-complete phase gate: source pattern not present - skipped')
else:
    browser = browser_hits[0]
    browser_old = browser.group(0)
    assert b'{content:"",removed:!0}' in buf[browser.end():browser.end() + 250], (
        'webview browser-complete parser consumer not found nearby')
    browser_module = browser.group(2) or browser.group(5)
    browser_arg1 = browser.group(3) or browser.group(6)
    browser_arg2 = browser.group(4) or browser.group(7)
    browser_new = b'%s._(%s,%s)/*browser-phase-patch*/' % (
        browser_module, browser_arg1, browser_arg2)
    assert len(browser_new) <= len(browser_old), (
        'webview browser-complete replacement too long (%d > %d)'
        % (len(browser_new), len(browser_old)))
    buf[browser.start():browser.end()] = (
        browser_new + b' ' * (len(browser_old) - len(browser_new)))
    print('webview browser-complete phase gate removed')

# 26.1201 sidebar: 3085093835 is the master gate for the rail/contextual
# sidebar. Offline starts have no evaluation for the gate, which makes the app
# fall back to the legacy layout. Default the gate to enabled only when there
# is no recognized evaluation for it; an explicit server-side false stays
# false. The current cX6x.wc fallback is an empty stub, so dropping it here
# changes no other gate. E is made undefined-safe with the same byte length.
SIDEBAR_GATE_OLD = (
    b'function _(e,t){return e?.getFeatureGate(t,{disableExposureLog:!0})'
    b'.value??(0,o.wc)(t)?.value??!1}'
)
SIDEBAR_GATE_NEW = (
    b'function _(e,t,r=e?.getFeatureGate(t,{disableExposureLog:!0}))'
    b'{return E(r)?r.value:3085093835==t}'
)
SIDEBAR_E_OLD = (
    b'function E(e){return"LocalOverride"===e.details.reason||'
    b'e.details.reason?.endsWith(":Recognized")===!0}'
)
SIDEBAR_E_NEW = (
    b'function E(e){return"LocalOverride"===e?.details.reason||'
    b'!!e?.details.reason?.endsWith(":Recognized")}'
)
sidebar_gate_count = buf.count(SIDEBAR_GATE_OLD)
assert sidebar_gate_count <= 1, (
    'webview sidebar gate fallback: found %d, expected at most 1'
    % sidebar_gate_count)
legacy_gate_patched = False
if sidebar_gate_count:
    assert buf.count(SIDEBAR_E_OLD) == 1, (
        'webview sidebar gate fallback: E helper not found')
    assert b'wc:function(e){}' in buf, (
        'webview sidebar gate fallback: local gate fallback is no longer a stub')
    assert b'"3085093835"' in buf, (
        'webview sidebar gate fallback: expected gate id absent')
    assert len(SIDEBAR_GATE_NEW) <= len(SIDEBAR_GATE_OLD), (
        'webview sidebar gate fallback: replacement too long (%d > %d)'
        % (len(SIDEBAR_GATE_NEW), len(SIDEBAR_GATE_OLD)))
    idx = buf.find(SIDEBAR_GATE_OLD)
    buf[idx:idx + len(SIDEBAR_GATE_OLD)] = (
        SIDEBAR_GATE_NEW
        + b' ' * (len(SIDEBAR_GATE_OLD) - len(SIDEBAR_GATE_NEW)))
    eidx = buf.find(SIDEBAR_E_OLD)
    buf[eidx:eidx + len(SIDEBAR_E_OLD)] = (
        SIDEBAR_E_NEW
        + b' ' * (len(SIDEBAR_E_OLD) - len(SIDEBAR_E_NEW)))

    # The family has an onMount callback that reads the raw Statsig value and
    # e(i.value) directly, bypassing _. Offline this overwrites our fallback
    # with false on the first render. Route that read through _ too. if(r) is
    # equivalent to if(null!=r) here and frees bytes for the helper call.
    ONMOUNT_OLD = (
        b'if(null!=r){let i=r.getFeatureGate(n);'
        b'e(i.value),t.set(c,n,E(i))}'
    )
    ONMOUNT_NEW = (
        b'if(r){let i=r.getFeatureGate(n);'
        b'e(_(r,n,i)),t.set(c,n,E(i))}'
    )
    onmount_count = buf.count(ONMOUNT_OLD)
    assert onmount_count == 1, (
        'webview sidebar gate fallback: onMount override found %d, expected 1'
        % onmount_count)
    assert len(ONMOUNT_NEW) <= len(ONMOUNT_OLD), (
        'webview sidebar gate fallback: onMount replacement too long (%d > %d)'
        % (len(ONMOUNT_NEW), len(ONMOUNT_OLD)))
    oidx = buf.find(ONMOUNT_OLD)
    buf[oidx:oidx + len(ONMOUNT_OLD)] = (
        ONMOUNT_NEW
        + b' ' * (len(ONMOUNT_OLD) - len(ONMOUNT_NEW)))

    # Statsig fires values_updated after a background initialize/refresh. The
    # handler has a second raw e.set(..., r.value) path; without routing it
    # through _, the new sidebar appears briefly and then reverts to legacy.
    VALUES_UPDATED_OLD = (
        b'i=()=>{for(let n of e.get(l)){let r=t.getFeatureGate(n);'
        b'e.set(u,n,r.value),e.set(c,n,E(r))}}'
    )
    VALUES_UPDATED_NEW = (
        b'i=r=>{for(let n of e.get(l)){r=t.getFeatureGate(n);'
        b'e.set(u,n,_(t,n,r)),e.set(c,n,E(r))}}'
    )
    values_count = buf.count(VALUES_UPDATED_OLD)
    assert values_count == 1, (
        'webview sidebar gate fallback: values_updated overwrite found %d, expected 1'
        % values_count)
    assert len(VALUES_UPDATED_NEW) <= len(VALUES_UPDATED_OLD), (
        'webview sidebar gate fallback: values_updated replacement too long (%d > %d)'
        % (len(VALUES_UPDATED_NEW), len(VALUES_UPDATED_OLD)))
    vidx = buf.find(VALUES_UPDATED_OLD)
    buf[vidx:vidx + len(VALUES_UPDATED_OLD)] = (
        VALUES_UPDATED_NEW
        + b' ' * (len(VALUES_UPDATED_OLD) - len(VALUES_UPDATED_NEW)))
    print('webview sidebar gate fallback: missing gate now defaults on (onMount + values_updated)')
    legacy_gate_patched = True
else:
    print('webview sidebar gate fallback: source pattern not present - skipped')

# 26.1215/26.1218 re-minified the Statsig gate store (OMIV/zEAl). The helper,
# recognizer and reactive subscribers changed names, but the structure is the
# same. Patch structurally and use a private always-on sentinel gate ("x") for
# only the browser/CUA/tab/toys checks below. Explicit evaluations for real
# gates remain untouched.
MODERN_HELPER_RE = re.compile(
    rb'function ([A-Za-z_$][A-Za-z0-9_$]*)\(([A-Za-z_$][A-Za-z0-9_$]*),'
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\)\{return \2\?\.getFeatureGate\(\3,'
    rb'\{disableExposureLog:!0\}\)\.value\?\?'
    rb'(?:\(0,[A-Za-z_$][A-Za-z0-9_$]*\.[A-Za-z0-9_$]*\)|'
    rb'[A-Za-z_$][A-Za-z0-9_$]*\.[A-Za-z0-9_$]*)\(\3\)\?\.value\?\?!1\}'
)
MODERN_RECOG_RE = re.compile(
    rb'function ([A-Za-z_$][A-Za-z0-9_$]*)\(([A-Za-z_$][A-Za-z0-9_$]*)\)'
    rb'\{return"LocalOverride"===\2\.details\.reason\|\|'
    rb'\2\.details\.reason\?\.endsWith\(":Recognized"\)===!0\}'
)
MODERN_ONMOUNT_RE = re.compile(
    rb'if\(null!=([A-Za-z_$][A-Za-z0-9_$]*)\)\{let '
    rb'([A-Za-z_$][A-Za-z0-9_$]*)=\1\.getFeatureGate\(([A-Za-z_$][A-Za-z0-9_$]*)\);'
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\(\2\.value\),'
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\.set\(([A-Za-z_$][A-Za-z0-9_$]*),\3,'
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\(\2\)\)\}'
)
MODERN_VALUES_RE = re.compile(
    rb'([A-Za-z_$][A-Za-z0-9_$]*)=\(\)=>\{for\(let '
    rb'([A-Za-z_$][A-Za-z0-9_$]*) of ([A-Za-z_$][A-Za-z0-9_$]*)\.get\('
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\)\)\{let ([A-Za-z_$][A-Za-z0-9_$]*)='
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\.getFeatureGate\(\2\);'
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\.set\(([A-Za-z_$][A-Za-z0-9_$]*),\2,'
    rb'\5\.value\),\7\.set\(([A-Za-z_$][A-Za-z0-9_$]*),\2,'
    rb'([A-Za-z_$][A-Za-z0-9_$]*)\(\5\)\)\}\}'
)
MODERN_SENTINEL = b'x'
modern_gate_patched = False
if not legacy_gate_patched:
    mh = MODERN_HELPER_RE.search(buf)
    mr = MODERN_RECOG_RE.search(buf)
    mo = MODERN_ONMOUNT_RE.search(buf)
    mv = MODERN_VALUES_RE.search(buf)
    modern_hits = [mh, mr, mo, mv]
    if any(modern_hits):
        assert all(m is not None for m in modern_hits), (
            'modern Statsig gate fallback: partial structural match %s'
            % [m is not None for m in modern_hits])
        assert all(len(mx.findall(buf)) == 1 for mx in (
            MODERN_HELPER_RE, MODERN_RECOG_RE, MODERN_ONMOUNT_RE, MODERN_VALUES_RE
        )), 'modern Statsig gate fallback: duplicate structural matches'

        helper_name = mh.group(1).decode()
        helper_client = mh.group(2).decode()
        helper_gate = mh.group(3).decode()
        recog_name = mr.group(1).decode()
        recog_arg = mr.group(2).decode()
        client_var, eval_var, key_var, raw_setter, rail_store, rail_gate, rec_name = (
            x.decode() for x in mo.groups()
        )
        (
            handler_var, loop_var, client_getter, list_var, loop_eval,
            raw_client, raw_setter2, raw_gate, rec_gate, rec_name2,
        ) = (x.decode() for x in mv.groups())

        helper_new = (
            'function %s(%s,%s,r0=%s?.getFeatureGate(%s,{disableExposureLog:!0}))'
            '{return %s(r0)?r0.value:"%s"==%s}'
            % (helper_name, helper_client, helper_gate, helper_client, helper_gate,
               recog_name, MODERN_SENTINEL.decode(), helper_gate)
        ).encode()
        recog_new = (
            'function %s(%s){return %s?.details.reason==="LocalOverride"||'
            '!!%s?.details.reason?.endsWith(":Recognized")}'
            % (recog_name, recog_arg, recog_arg, recog_arg)
        ).encode()
        onmount_new = (
            'if(%s){let %s=%s.getFeatureGate(%s);%s(%s(%s,%s,%s)),'
            '%s.set(%s,%s,%s(%s))}'
            % (client_var, eval_var, client_var, key_var, raw_setter, helper_name,
               client_var, key_var, eval_var, rail_store, rail_gate, key_var,
               rec_name, eval_var)
        ).encode()
        values_new = (
            '%s=%s=>{for(let %s of %s.get(%s)){%s=%s.getFeatureGate(%s);'
            '%s.set(%s,%s,%s(%s,%s,%s)),%s.set(%s,%s,%s(%s))}}'
            % (handler_var, loop_eval, loop_var, client_getter, list_var,
               loop_eval, raw_client, loop_var, raw_setter2, raw_gate, loop_var,
               helper_name, raw_client, loop_var, loop_eval, raw_setter2, rec_gate,
               loop_var, rec_name2, loop_eval)
        ).encode()
        for old_match, new_bytes, label in (
            (mh, helper_new, 'helper'),
            (mr, recog_new, 'recognizer'),
            (mo, onmount_new, 'onMount'),
            (mv, values_new, 'values_updated'),
        ):
            old_bytes = old_match.group(0)
            assert len(new_bytes) <= len(old_bytes), (
                'modern Statsig gate fallback: %s replacement too long (%d > %d)'
                % (label, len(new_bytes), len(old_bytes)))
            buf[old_match.start():old_match.end()] = (
                new_bytes + b' ' * (len(old_bytes) - len(new_bytes)))
        modern_gate_patched = True
        print('webview modern Statsig gate fallback: helper/recognizer/onMount/values_updated patched')
    else:
        print('webview modern Statsig gate fallback: source pattern not present - skipped')

# Music visualizer / toys capability uses its own Statsig gate 1485025891.
# Reuse the sidebar gate here so offline sessions with the visualizer setting
# enabled keep the navigation-rail audio animation instead of disabling toys.
TOYS_GATE_OLD = b'toys:{statsig:["1485025891"]'
TOYS_GATE_NEW = b'toys:{statsig:["3085093835"]'
TOYS_GATE_MODERN = b'toys:{statsig:["x"]'
toys_gate_count = buf.count(TOYS_GATE_OLD)
assert toys_gate_count <= 1, (
    'webview audio visualizer gate: found %d, expected at most 1'
    % toys_gate_count)
if toys_gate_count:
    if legacy_gate_patched:
        toys_new = TOYS_GATE_NEW
    elif modern_gate_patched:
        toys_new = TOYS_GATE_MODERN
    else:
        toys_new = None
    if toys_new is None:
        print('webview audio visualizer: no offline gate helper matched - skipped')
    else:
        assert len(toys_new) <= len(TOYS_GATE_OLD), (
            'webview audio visualizer gate: replacement too long (%d > %d)'
            % (len(toys_new), len(TOYS_GATE_OLD)))
        tidx = buf.find(TOYS_GATE_OLD)
        buf[tidx:tidx + len(TOYS_GATE_OLD)] = (
            toys_new + b' ' * (len(TOYS_GATE_OLD) - len(toys_new)))
        print('webview audio visualizer: toys capability uses offline fallback')
else:
    print('webview audio visualizer: toys capability gate absent - skipped')

# 26.1201 离线浏览器/CUA：新版把内嵌浏览器、外部浏览器、电脑操作和
# browserUseTinysky 都挂在 Statsig 门后面。API-key 副本离线且没有
# Statsig 缓存时，g1 的功能上报会卡在 Statsig loading / statsig-disabled，
# 主进程收不到 electron-desktop-features-changed，cua_repl 根本不会启动，
# 模型只能回答“没有内嵌浏览器”，加号里的浏览器引用入口也会缺失。
#
# 这里把这四个 rollout 门接到已有离线回退的侧边栏主门 3085093835，
# 同时把 @/加号里“Tabs / 引用浏览器标签页”的 2521882900 门也接过去，
# 并去掉 Statsig loading 及站点接口加载对整包功能上报的阻塞。在线时
# 主门明确返回 false 仍会关闭；离线未识别时保持可用。
WEBVIEW_OFFLINE_FALLBACK_PATCHES = [
    (
        b'T=(0,d.Zj)("410262010")',
        b'T=d.Zj("3085093835")',
        'in-app browser gate',
    ),
    (
        b'E=(0,u.Zj)("410065390")',
        b'E=u.Zj("3085093835")',
        'external browser gate',
    ),
    (
        b'b=(0,h.Zj)("1506311413")',
        b'b=h.Zj("3085093835")',
        'computer use gate',
    ),
    (
        b'ee=(0,eE.Zj)("1892382740")',
        b'ee=(0,eE.Zj)("3085093835")',
        'browserUseTinysky gate',
    ),
    (
        b'"2521882900"',
        b'"3085093835"',
        'browser tab mention gate',
    ),
    (
        b'd||ef.isLoading',
        b'0||ef.isLoading',
        'Statsig loading guard in feature dispatch',
    ),
    (
        b'ej.isLoading||"loading"===H||"loading"===F.status',
        b'ej.isLoading||!1||"loading"===F.status',
        'sites loading guard in feature dispatch',
    ),
]
if legacy_gate_patched:
    fallback_counts = [buf.count(old) for old, _, _ in WEBVIEW_OFFLINE_FALLBACK_PATCHES]
    assert all(c <= 1 for c in fallback_counts), (
        'webview browser/CUA offline fallback: duplicate source patterns %s'
        % [
            (label, c)
            for (_, _, label), c in zip(WEBVIEW_OFFLINE_FALLBACK_PATCHES, fallback_counts)
            if c > 1
        ])
    if any(fallback_counts):
        assert all(c == 1 for c in fallback_counts), (
            'webview browser/CUA offline fallback: partial source match %s'
            % [
                (label, c)
                for (_, _, label), c in zip(WEBVIEW_OFFLINE_FALLBACK_PATCHES, fallback_counts)
            ])
        for old, new, label in WEBVIEW_OFFLINE_FALLBACK_PATCHES:
            assert len(new) <= len(old), (
                'webview browser/CUA offline fallback: %s replacement too long (%d > %d)'
                % (label, len(new), len(old)))
            idx = buf.find(old)
            buf[idx:idx + len(old)] = new + b' ' * (len(old) - len(new))
        print('webview browser/CUA offline fallback: browser gates and loading guards patched')
    else:
        print('webview browser/CUA offline fallback: source patterns not present - skipped')
else:
    print('webview browser/CUA offline fallback: legacy patterns not applicable - skipped')

# 26.1215/26.1218 use the structural helper patch above. Their gates live under
# different minified modules, so redirect the gate-id literals themselves to
# the sentinel ("x") understood by the patched helper.
if modern_gate_patched:
    MODERN_GATES = [
        (b'"410262010"', 'in-app browser gate'),
        (b'"410065390"', 'external browser gate'),
        (b'"1506311413"', 'computer use gate'),
        (b'"1892382740"', 'browserUseTinysky gate'),
        (b'"2521882900"', 'browser tab mention gate'),
    ]
    for old, label in MODERN_GATES:
        n = buf.count(old)
        assert n >= 1, 'modern %s: source pattern not found' % label
        new = b'"x"'
        assert len(new) <= len(old), 'modern %s: replacement too long' % label
        buf = buf.replace(old, new + b' ' * (len(old) - len(new)))
    print('webview browser/CUA/tab offline fallback: modern gate ids redirected to sentinel')

    MODERN_DISPATCH_LOADING_OLD = b'y||el.isLoading'
    MODERN_DISPATCH_LOADING_NEW = b'0||el.isLoading'
    modern_loading_count = buf.count(MODERN_DISPATCH_LOADING_OLD)
    assert modern_loading_count == 1, (
        'modern Statsig dispatch loading guard: found %d, expected 1'
        % modern_loading_count)
    assert len(MODERN_DISPATCH_LOADING_NEW) == len(MODERN_DISPATCH_LOADING_OLD)
    idx = buf.find(MODERN_DISPATCH_LOADING_OLD)
    buf[idx:idx + len(MODERN_DISPATCH_LOADING_OLD)] = MODERN_DISPATCH_LOADING_NEW
    print('webview Statsig dispatch loading guard removed')
else:
    print('webview modern gate-id fallback not applicable - skipped')

# Sky sight/computing history availability also waits on Statsig loading.
# Same expression survived the 26.1201 -> 26.1215/26.1218 minifier drift.
SKYSIGHT_LOADING_OLD = b'r||n?"loading"'
SKYSIGHT_LOADING_NEW = b'n?"loading"'
skysight_loading_count = buf.count(SKYSIGHT_LOADING_OLD)
assert skysight_loading_count <= 1, (
    'skysight Statsig loading guard: found %d, expected at most 1'
    % skysight_loading_count)
if skysight_loading_count:
    assert len(SKYSIGHT_LOADING_NEW) <= len(SKYSIGHT_LOADING_OLD)
    idx = buf.find(SKYSIGHT_LOADING_OLD)
    buf[idx:idx + len(SKYSIGHT_LOADING_OLD)] = (
        SKYSIGHT_LOADING_NEW
        + b' ' * (len(SKYSIGHT_LOADING_OLD) - len(SKYSIGHT_LOADING_NEW)))
    print('webview skysight Statsig loading guard patched')
else:
    print('webview skysight Statsig loading guard absent - skipped')

# API-key startup: CodexStatsigProvider returned a loading screen while the
# Statsig client initialized, and on a disconnected machine initializeAsync()
# waits for the network timeout (~35s locally). Render immediately while the
# client initializes in the background; only wait for a user-identity mismatch
# once initialization has completed. (!q && !z) keeps the same byte length.
STARTUP_GATE_OLD = b'q||!z){let e,t="CodexStatsigProvider.async"'
STARTUP_GATE_NEW = b'!z&!q){let e,t="CodexStatsigProvider.async"'
startup_gate_count = buf.count(STARTUP_GATE_OLD)
assert startup_gate_count <= 1, (
    'webview Statsig startup: found %d, expected at most 1'
    % startup_gate_count)
if startup_gate_count:
    assert len(STARTUP_GATE_OLD) == len(STARTUP_GATE_NEW), (
        'webview Statsig startup: replacement length mismatch')
    idx = buf.find(STARTUP_GATE_OLD)
    buf[idx:idx + len(STARTUP_GATE_OLD)] = STARTUP_GATE_NEW
    print('webview Statsig startup: render before initialization patched')
else:
    print('webview Statsig startup: source pattern not present - skipped')

def walk(node, prefix=''):
    out = []
    for name, entry in node.get('files', {}).items():
        p = (prefix + '/' + name) if prefix else name
        if 'files' in entry:
            out += walk(entry, p)
        else:
            out.append((p, entry))
    return out

base = 8 + header_size
hdr = bytes(buf[hstart:hend])
nfiles = 0
for p, e in walk(header):
    integ = e.get('integrity')
    if not integ or 'offset' not in e:
        continue
    assert integ.get('algorithm') == 'SHA256', 'webview unexpected algorithm %s' % p
    off = base + int(e['offset'])
    size = int(e['size'])
    content = bytes(buf[off:off + size])
    assert len(content) == size, 'webview short read %s' % p
    bs = int(integ['blockSize'])
    idx = list(range(0, size, bs)) or [0]
    blocks = [hashlib.sha256(content[i:i + bs]).hexdigest() for i in idx]
    whole = hashlib.sha256(content).hexdigest()
    old_unit = '"hash":"%s","blockSize":%d,"blocks":[%s]' % (
        integ['hash'], bs, ','.join('"%s"' % b for b in integ['blocks']))
    new_unit = '"hash":"%s","blockSize":%d,"blocks":[%s]' % (
        whole, bs, ','.join('"%s"' % b for b in blocks))
    assert len(old_unit) == len(new_unit), 'webview unit length %s' % p
    ob, nb = old_unit.encode(), new_unit.encode()
    assert hdr.count(ob) >= 1, 'webview unit missing %s' % p
    hdr = hdr.replace(ob, nb)
    nfiles += 1
print('webview per-file integrity recomputed: %d files' % nfiles)
json.loads(hdr.decode('utf-8'))
buf[hstart:hend] = hdr

new_hash = hashlib.sha256(bytes(buf[hstart:hend])).hexdigest()
with open(plist, 'rb') as f:
    pl = plistlib.load(f)
key = 'Resources/webview.asar'
assert key in pl['ElectronAsarIntegrity'], 'missing plist webview integrity entry'
pl['ElectronAsarIntegrity'][key]['hash'] = new_hash
with open(plist, 'wb') as f:
    plistlib.dump(pl, f)
print('webview header sha256 -> plist: %s...' % new_hash[:16])

assert len(buf) == len(raw), 'webview file size changed!'
tmp = asar + '.integrity.tmp'
with open(tmp, 'wb') as f:
    f.write(bytes(buf))
os.replace(tmp, asar)
print('webview asar rewritten, size unchanged: %d' % len(buf))
PYEOF
    then
      log "ERROR: webview.asar i18n/integrity refresh failed, removing broken copy"
      discard_staging "webview-integrity"
    fi
  else
    log "webview.asar not present (older build) - i18n patch skipped"
  fi

  if ! python3 -u - "$asar" "$plist" >>"$LOG" 2>&1 <<'PYEOF'
import struct, json, hashlib, re, plistlib, glob, os
asar, plist = __import__('sys').argv[1], __import__('sys').argv[2]
with open(asar, 'rb') as f:
    raw = f.read()
_payload_size, header_size, _header_string_size, json_size = struct.unpack('<IIII', raw[:16])
blob = raw[16:16 + json_size]
text = blob.decode('utf-8')
header, end = json.JSONDecoder().raw_decode(text)
assert end == len(blob), 'asar header length mismatch'
assert 'files' in header, 'asar header parse failed'
hstart, hend = 16, 16 + end
buf = bytearray(raw)
assert len(buf) == len(raw)

def swap(old, new, expect=(1,), name='?'):
    global buf
    n = buf.count(old)
    assert n in expect, '%s: found %d, expected %s' % (name, n, expect)
    if n:
        assert len(old) == len(new), '%s: length %d vs %d' % (name, len(old), len(new))
        buf = buf.replace(old, new)
    print('%s: %d occurrence(s) patched' % (name, n))

# 1. picker: force single-line truncate (space-padded, same length)
P1_OLD = b'g=u?`whitespace-normal`:`truncate`'
swap(P1_OLD, b'g=`truncate`' + b' ' * (len(P1_OLD) - len(b'g=`truncate`')), expect=(0, 1), name='picker cmi')
P2_OLD = b'J(`min-w-0`,P?`whitespace-normal`:`truncate`)'
P2_NEW = b'J(`min-w-0`,P?`truncate`:`truncate`)'
swap(P2_OLD, P2_NEW + b' ' * (len(P2_OLD) - len(P2_NEW)), expect=(0, 1), name='picker lz-1')
P3_OLD = b'J(`min-w-0 text-xs leading-dense text-tertiary`,F?`whitespace-normal`:`truncate`)'
P3_NEW = b'J(`min-w-0 text-xs leading-dense text-tertiary`,F?`truncate`:`truncate`)'
swap(P3_OLD, P3_NEW + b' ' * (len(P3_OLD) - len(P3_NEW)), expect=(0, 1), name='picker lz-2')

# 2. CUA: the generic node_repl launch config is also the source of cua_repl.
#    Launch the OpenAI-signed node binary through $CODEX_HOME/w.cjs, then pass
#    node_repl as its argument. This is a same-length source patch; compressing
#    Array.from(<env list>) inside the existing spread keeps every asar offset
#    stable. 26.1117 renamed the minified env-list variable (_ -> k), so match
#    structurally and feed the captured name back instead of hardcoding it.
#    The wrapper reuses ambient codexHome:t / nodePath:f / nodeReplPath:h, so
#    verify those two names are still in scope or refuse to guess.
CUA_RE = re.compile(
    rb'\{\[`mcp_servers\.\$\{s\}`\]:\{args:\[\],command:([A-Za-z_$][A-Za-z0-9_$]*),env:'
    rb'([A-Za-z_$][A-Za-z0-9_$]*),\.\.\.0===([A-Za-z_$][A-Za-z0-9_$]*)\.length\?'
    rb'\{\}:\{env_vars:Array\.from\(\3\)\},startup_timeout_sec:120\}\}'
)
cua_hits = list(CUA_RE.finditer(buf))
assert len(cua_hits) <= 1, (
    'cua signed-node wrapper: found %d, expected at most 1' % len(cua_hits))
if not cua_hits:
    print('cua signed-node wrapper: source pattern not present (older build) - skipped')
else:
    cua = cua_hits[0]
    cua_old = cua.group(0)
    cua_scope = buf[max(0, cua.start() - 8192):cua.start()]
    def cua_scope_var(label):
        vals = set(re.findall(rb'\b' + label + rb':([A-Za-z_$][A-Za-z0-9_$]*)', cua_scope))
        assert len(vals) == 1, (
            'cua signed-node wrapper: launch scope %s vars=%s'
            % (label.decode(), sorted(v.decode() for v in vals)))
        return next(iter(vals))
    cua_home_var = cua_scope_var(b'codexHome')
    cua_node_var = cua_scope_var(b'nodePath')
    cua_repl_var = cua_scope_var(b'nodeReplPath')
    assert cua.group(1) == cua_repl_var, (
        'cua signed-node wrapper: command var %s is not nodeReplPath %s'
        % (cua.group(1).decode(), cua_repl_var.decode()))
    cua_list = cua.group(3)
    cua_new = (cua_old
               .replace(b'args:[]',
                        b'args:[' + cua_home_var + b'+"/w.cjs",' + cua_repl_var + b']', 1)
               .replace(b'command:' + cua.group(1), b'command:' + cua_node_var, 1)
               .replace(b'env_vars:Array.from(' + cua_list + b')', b'env_vars:' + cua_list, 1))
    assert len(cua_old) == len(cua_new), (
        'cua signed-node wrapper: length %d vs %d' % (len(cua_old), len(cua_new)))
    buf[cua.start():cua.end()] = cua_new
    print('cua signed-node wrapper: 1 occurrence(s) patched (env list var: %s)'
          % cua_list.decode())

# 3. Offline language: the renderer loader reads enable_i18n with a false
#    fallback, while the settings picker reads the same flag with true. When
#    Statsig is unreachable, the saved zh-CN override is ignored and the UI
#    falls back to English. Flip the loader default only; one byte, same size.
I18N_QUOTED_OLD = b'get("enable_i18n",!1)'
I18N_QUOTED_NEW = b'get("enable_i18n",!0)'
I18N_BACKTICK_OLD = b'get(`enable_i18n`,!1)'
I18N_BACKTICK_NEW = b'get(`enable_i18n`,!0)'
quoted_count = buf.count(I18N_QUOTED_OLD)
backtick_count = buf.count(I18N_BACKTICK_OLD)
assert quoted_count + backtick_count <= 1, (
    'offline i18n defaults: quoted=%d backtick=%d, expected at most 1 total'
    % (quoted_count, backtick_count))
if quoted_count + backtick_count == 0:
    print('offline i18n default: source pattern not present (older build) - skipped')
elif quoted_count:
    swap(I18N_QUOTED_OLD, I18N_QUOTED_NEW, name='offline i18n default (quoted)')
else:
    swap(I18N_BACKTICK_OLD, I18N_BACKTICK_NEW, name='offline i18n default (backtick)')

# 3b. browser-complete: the desktop only parses the CUA completion marker when
#     the message phase is "commentary". Go/Responses passthrough upstreams omit
#     phase entirely, so the marker leaked as plain assistant text. Drop the gate
#     (the parser returns undefined for ordinary text) and plant a stable marker.
BROWSER_GATE_RE = re.compile(
    rb'let ([A-Za-z_$][A-Za-z0-9_$]*)=([A-Za-z_$][A-Za-z0-9_$]*)\??\.phase==="commentary"\?'
    rb'\(0,([A-Za-z_$][A-Za-z0-9_$]*)\._\)\(([A-Za-z_$][A-Za-z0-9_$]*),([A-Za-z_$][A-Za-z0-9_$]*)\):void 0;'
)
browser_hits = list(BROWSER_GATE_RE.finditer(buf))
assert len(browser_hits) <= 1, (
    'browser-complete phase gate: found %d, expected at most 1' % len(browser_hits))
if not browser_hits:
    print('browser-complete phase gate: source pattern not present (older build) - skipped')
else:
    browser = browser_hits[0]
    browser_old = browser.group(0)
    assert b'browserCompletion' in buf[browser.end():browser.end() + 400], (
        'browser-complete phase gate: browserCompletion consumer not found nearby')
    browser_new = b'let %s=(0,%s._)(%s,%s);/*browser-phase-patch*/' % (
        browser.group(1), browser.group(3), browser.group(4), browser.group(5))
    assert len(browser_new) <= len(browser_old), (
        'browser-complete phase gate: replacement too long (%d > %d)'
        % (len(browser_new), len(browser_old)))
    buf[browser.start():browser.end()] = (
        browser_new + b' ' * (len(browser_old) - len(browser_new)))
    print('browser-complete phase gate removed (parses regardless of phase)')

# 3c. fork execution-config fallback. Forking a patched/API-key conversation can leave Statsig
#     execution assignments unavailable. The desktop then throws a not-ready
#     error before the fork starts, although ordinary turns already run with the
#     app-server permission defaults. Fall back to `false` (legacy/default
#     permission selection) instead of aborting the fork. Same-length replacement.
FORK_CONFIG_OLD = (
    b'if(null==E)throw new nW.uZ('
    b'{status:"not-ready",reason:"execution-config-loading"});'
)
FORK_CONFIG_NEW = b'if(null==E)E=!1;'
swap(
    FORK_CONFIG_OLD,
    FORK_CONFIG_NEW + b' ' * (len(FORK_CONFIG_OLD) - len(FORK_CONFIG_NEW)),
    expect=(0, 1),
    name='fork execution-config fallback',
)

# The fork path reads the sidebar placement before it sends thread/fork. In an
# API-key session Desktop may not have evaluated these two sidebar settings yet,
# so readPlacement() returns not-ready and fork stops before any RPC. Treat an
# unavailable custom-section preference as "no custom placement", which is the
# correct common/default behavior. These minified copies use both operand orders.
FORK_PLACEMENT_RN_OLD = (
    b'if(void 0===r||void 0===n)return'
    b'{status:"not-ready",reason:"execution-config-loading"};'
)
FORK_PLACEMENT_RN_NEW = b'if(void 0===r||void 0===n)return{status:"ready",placement:null};'
swap(
    FORK_PLACEMENT_RN_OLD,
    FORK_PLACEMENT_RN_NEW + b' ' * (len(FORK_PLACEMENT_RN_OLD) - len(FORK_PLACEMENT_RN_NEW)),
    expect=(0, 1, 2),
    name='fork sidebar placement fallback (r/n)',
)
FORK_PLACEMENT_NR_OLD = (
    b'if(void 0===n||void 0===r)return'
    b'{status:"not-ready",reason:"execution-config-loading"};'
)
FORK_PLACEMENT_NR_NEW = b'if(void 0===n||void 0===r)return{status:"ready",placement:null};'
swap(
    FORK_PLACEMENT_NR_OLD,
    FORK_PLACEMENT_NR_NEW + b' ' * (len(FORK_PLACEMENT_NR_OLD) - len(FORK_PLACEMENT_NR_NEW)),
    expect=(0, 1),
    name='fork sidebar placement fallback (n/r)',
)

# 4. recompute per-file integrity for every archived file.
#    Electron's C++ layer FATALs when a file node lacks integrity, so entries
#    cannot be removed -- but same-size content edits keep block layout stable,
#    letting us refresh every hash in place (header length unchanged).
def walk(node, prefix=''):
    out = []
    for name, entry in node.get('files', {}).items():
        p = (prefix + '/' + name) if prefix else name
        if 'files' in entry:
            out += walk(entry, p)
        else:
            out.append((p, entry))
    return out

base = 8 + header_size
hdr = bytes(buf[hstart:hend])
nfiles = 0
for p, e in walk(header):
    integ = e.get('integrity')
    if not integ or 'offset' not in e:
        continue
    assert integ.get('algorithm') == 'SHA256', 'unexpected algorithm %s' % p
    off = base + int(e['offset'])
    size = int(e['size'])
    content = bytes(buf[off:off + size])
    assert len(content) == size, 'short read %s' % p
    bs = int(integ['blockSize'])
    idx = list(range(0, size, bs)) or [0]
    blocks = [hashlib.sha256(content[i:i + bs]).hexdigest() for i in idx]
    whole = hashlib.sha256(content).hexdigest()
    old_unit = '"hash":"%s","blockSize":%d,"blocks":[%s]' % (
        integ['hash'], bs, ','.join('"%s"' % b for b in integ['blocks']))
    new_unit = '"hash":"%s","blockSize":%d,"blocks":[%s]' % (
        whole, bs, ','.join('"%s"' % b for b in blocks))
    assert len(old_unit) == len(new_unit), 'unit length %s' % p
    ob, nb = old_unit.encode(), new_unit.encode()
    assert hdr.count(ob) >= 1, 'unit missing %s' % p
    hdr = hdr.replace(ob, nb)
    nfiles += 1
    if nfiles % 1000 == 0:
        print('... integrity recomputed %d files' % nfiles, flush=True)
print('per-file integrity recomputed: %d files' % nfiles)
json.loads(hdr.decode('utf-8'))  # still valid JSON
buf[hstart:hend] = hdr

# 5. refresh archive-level header hash in Info.plist
new_hash = hashlib.sha256(bytes(buf[hstart:hend])).hexdigest()
with open(plist, 'rb') as f:
    pl = plistlib.load(f)
pl['ElectronAsarIntegrity']['Resources/app.asar']['hash'] = new_hash
with open(plist, 'wb') as f:
    plistlib.dump(pl, f)
print('header sha256 -> plist: %s...' % new_hash[:16])

# 6. cross-check digest embedded in the framework binary (app 26.930+,
#    Electron >=154): __DATA_CONST,__asar_integrity = 32B sentinel + used +
#    version + sha256 over sorted key+algorithm+hash triples of the plist
#    dict. If the plist hash changed but this digest did not,
#    IsIntegrityDictionaryValid() fails => "Failed to get integrity" FATAL
#    (app shows as damaged / crashes on launch).
root = os.path.dirname(os.path.dirname(plist))
hasher = hashlib.sha256()
for k in sorted(pl['ElectronAsarIntegrity'].keys()):
    ent = pl['ElectronAsarIntegrity'][k]
    hasher.update(k.encode()); hasher.update(ent['algorithm'].encode()); hasher.update(ent['hash'].encode())
digest = hasher.digest()
sentinel = b'AGbevlPCksUGKNL8TSn7wGmJEuJsXb2A'
slots = 0
for fw in glob.glob(root + '/Contents/Frameworks/*.framework/Versions/Current/*'):
    if not os.path.isfile(fw):
        continue
    with open(fw, 'rb') as f:
        data = bytearray(f.read())
    pos = data.find(sentinel)
    if pos < 0 or pos + 66 > len(data):
        continue
    if data[pos + 32] == 1 and data[pos + 33] == 1:  # used=1, version=1
        data[pos + 34:pos + 66] = digest
        with open(fw, 'wb') as f:
            f.write(bytes(data))
        slots += 1
        print('framework integrity digest refreshed: %s @0x%x' % (os.path.basename(fw), pos))
if not slots:
    print('framework integrity digest slot not found (older build) - skipped')
assert len(buf) == len(raw), 'file size changed!'
tmp_asar = asar + '.integrity.tmp'
with open(tmp_asar, 'wb') as f:
    f.write(bytes(buf))
os.replace(tmp_asar, asar)
print('asar rewritten, size unchanged: %d' % len(buf))
PYEOF
  then
    log "ERROR: asar integrity refresh failed, removing broken copy"
    discard_staging "integrity"
  fi
  log "asar integrity refreshed (picker + CUA + offline i18n + per-file/header hashes)"

  # Inject CODEX_HOME so the patched copy uses the isolated data directory.
  if ! /usr/libexec/PlistBuddy -c "Print :LSEnvironment" "$plist" >/dev/null 2>&1; then
    /usr/libexec/PlistBuddy -c "Add :LSEnvironment dict" "$plist"
  fi
  /usr/libexec/PlistBuddy -c "Set :LSEnvironment:CODEX_HOME '$CODEX_HOME_DIR'" "$plist" 2>/dev/null \
    || /usr/libexec/PlistBuddy -c "Add :LSEnvironment:CODEX_HOME string '$CODEX_HOME_DIR'" "$plist"
  log "LSEnvironment CODEX_HOME -> $CODEX_HOME_DIR"

  # Unique bundle id so the official app and the patched copy can run side by side.
  /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier com.steve233.codex-patched" "$plist"
  log "CFBundleIdentifier -> com.steve233.codex-patched"

  # Disable Sparkle's automatic update checks for the patched copy.
  # 2026-12-12：只设 SUEnableAutomaticChecks 不够 —— 用户级 defaults
  # （事故里 SUAutomaticallyUpdate=1）会覆盖 Info.plist，而且 appcast 还藏在
  # CodexCLI 二进制里。这里把四个开关全关，并把 feed 固定成永不解析的地址；
  # 重建落地后再调 sparkle_defaults_off 写用户级 defaults、清更新缓存。
  for key in SUEnableAutomaticChecks SUAutomaticallyUpdate SUAllowsAutomaticUpdates; do
    /usr/libexec/PlistBuddy -c "Set :$key false" "$plist" 2>/dev/null \
      || /usr/libexec/PlistBuddy -c "Add :$key bool false" "$plist"
  done
  /usr/libexec/PlistBuddy -c "Set :SUFeedURL https://invalidx.invalid.invalid/codex-app-prod/appcast.xml" "$plist" 2>/dev/null \
    || /usr/libexec/PlistBuddy -c "Add :SUFeedURL string https://invalidx.invalid.invalid/codex-app-prod/appcast.xml" "$plist"
  log "sparkle disabled in Info.plist (auto checks off, dead feed URL)"

  # Separate Chromium userData: wrap the main executable in a tiny Mach-O
  # launcher that injects --user-data-dir=~/Library/Application Support/Codex-Patched.
  # (launchd refuses shell scripts as the main executable; CHROME_USER_DATA_DIR
  # is ignored by Electron, and a space-separated --user-data-dir arg is not
  # forwarded to child processes — use the '=' form.)
  local bindir="$STAGING/Contents/MacOS"
  mv "$bindir/ChatGPT" "$bindir/ChatGPT.bin"
  local uddir="$HOME/Library/Application Support/Codex-Patched"
  cat > "$BASE/scripts/launcher.c" << 'EOF'
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>

int main(int argc, char **argv) {
    char *home = getenv("HOME");
    if (!home) home = "";
    char ud[1100];
    char bin[1100];
    snprintf(ud, sizeof(ud), "--user-data-dir=%s/Library/Application Support/Codex-Patched", home);
    snprintf(bin, sizeof(bin), "%s/Applications/ChatGPT-Patched.app/Contents/MacOS/ChatGPT.bin", home);
    int n = argc + 3;
    char **newargv = malloc(sizeof(char*) * (n + 1));
    newargv[0] = bin;
    newargv[1] = ud;
    /* 2026-10-07：离线启动别退回英文 —— 语言是联网时从账号取的，这里把 zh-CN 钉死在启动参数里 */
    newargv[2] = "--lang=zh-CN";
    newargv[3] = "--accept-lang=zh-CN,zh;q=0.9";
    for (int i = 1; i < argc; i++) newargv[i + 3] = argv[i];
    newargv[n] = NULL;
    execv(bin, newargv);
    perror("execv");
    return 1;
}
EOF
  # 2026-09-19：没装 Xcode 命令行工具（没有 clang）的机器，用随 App 附带的预编译启动器
  # （resources/patch/launcher-universal，arm64+x86_64 通用二进制，源码见 launcher.c）。
  # 这样新电脑不需要命令行工具也能打出双开副本。
  # 同样不能只看 `command -v clang`：没装命令行工具时 /usr/bin/clang 是占位程序
  # 2026-10-03：clang 存在 ≠ 能链接成功（CommandLineTools SDK 损坏时 ld 报
  # unknown architecture 且不产出文件）。必须检查编译产物，失败就回退预编译
  # 启动器，否则主可执行文件缺失 → 系统报"应用程序可能已损坏或不完整"。
  launcher_ok=""
  if command -v clang >/dev/null 2>&1 && clang --version >/dev/null 2>&1; then
    local xc_sdk=""
    xc_sdk="$(DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcrun --sdk macosx --show-sdk-path 2>/dev/null || true)"
    [ -d "$xc_sdk" ] || xc_sdk=""
    if clang -O2 ${xc_sdk:+-isysroot "$xc_sdk"} -o "$bindir/ChatGPT" "$BASE/scripts/launcher.c" >> "$LOG" 2>&1 && [ -s "$bindir/ChatGPT" ]; then
      launcher_ok=1
      log "launcher compiled with clang"
    else
      rm -f "$bindir/ChatGPT"
      log "WARN: clang 编译启动器失败（SDK/链接问题），回退预编译启动器"
    fi
  fi
  if [ -z "$launcher_ok" ] && [ -f "$BASE/launcher-universal" ]; then
    cp "$BASE/launcher-universal" "$bindir/ChatGPT"
    chmod +x "$bindir/ChatGPT"
    launcher_ok=1
    log "使用随包附带的预编译启动器（launcher-universal）"
  fi
  if [ -z "$launcher_ok" ]; then
    # 最后兜底：把原二进制放回去，副本仍可运行，只是和官方版共用配置目录
    cp "$bindir/ChatGPT.bin" "$bindir/ChatGPT"
    chmod +x "$bindir/ChatGPT"
    log "WARN: 既没有 clang 也没有预编译启动器，副本将直接运行（未注入独立 --user-data-dir）"
  fi
  # 2026-10-03：`-x` 会放行"存在但 0 字节"的空壳（clang 链接失败就可能留下这种文件），
  # 空壳主可执行文件 = 系统报"应用程序可能已损坏或不完整"。必须按非空校验。
  [ -s "$bindir/ChatGPT" ] || { log "ERROR: launcher 缺失或为空，中止重建"; exit 1; }
  log "main executable wrapped with user-data-dir launcher ($uddir)"

  # The asar header hash in Info.plist was refreshed above (it covers the header
  # JSON, which changed when per-file integrity entries were blanked). The
  # signature still needs refreshing because bundle content changed.
  # Plan B: sign with a self-signed cert (stable TCC identity across rebuilds)
  # instead of ad-hoc (adhoc binds TCC grants to the CDHash, which breaks on
  # every rebuild -> screen recording/accessibility permissions are lost).
  security unlock-keychain -p "$SIGN_KEYCHAIN_PASS" "$SIGN_KEYCHAIN" >> "$LOG" 2>&1 || true
  log "re-signing with cert ($SIGN_IDENTITY)..."
  # Use the stable entitlements file (application-groups + automation etc.)
  # so CUAService bootstrap and appshot work after every rebuild.
  if codesign --force --deep --sign "$SIGN_IDENTITY" --keychain "$SIGN_KEYCHAIN" --entitlements "$BASE/certs/ent2.plist" "$STAGING" >> "$LOG" 2>&1; then
    log "re-signed"
  else
    log "ERROR: cert signing failed (is the keychain unlocked?), falling back to ad-hoc"
    codesign --force --deep --sign - --entitlements "$BASE/certs/ent2.plist" "$STAGING" >> "$LOG" 2>&1
    log "re-signed (ad-hoc fallback)"
  fi

  # 轻量启动确认：验签通过才删备份（B1/B2），失败走同一回滚
  if ! codesign --verify --deep --strict "$STAGING" >> "$LOG" 2>&1; then
    log "ERROR: codesign verify failed on new copy"
    discard_staging "verify"
  fi
  log "codesign verify passed"

  # `codesign --deep` 不会把 Contents/Resources 下的嵌套 .app 当代码重签/验签。
  # 2026-12-12：CodexCLI 二进制被 dd 改坏后，外层 verify 仍然通过；启动时内核
  # 以 SIGKILL (Code Signature Invalid) 杀掉 codex 子进程，桌面端报「无法加载
  # 组织设置」。所以这里单独验一遍，签名不合法就不许换入。
  local nested_app
  for nested_app in "$STAGING/Contents/Resources/codex-cli/CodexCLI.app"; do
    [ -d "$nested_app" ] || continue
    if ! codesign --verify --strict "$nested_app" >> "$LOG" 2>&1; then
      log "ERROR: nested $(basename "$nested_app") signature invalid (Resources/ not covered by --deep)"
      discard_staging "nested-signature"
    fi
  done
  log "nested CodexCLI signature verified"

  # 换入（原子）：验签通过的新包先占位，再把旧的挪到备份 —— 正式路径上不会出现半成品。
  # 换入前再确认旧副本没在运行（运行中 mv 会把正在跑的程序弄坏）。
  if patched_running; then
    log "ERROR: 副本正在运行，无法换入，放弃本次重建（旧副本仍是好的）"
    discard_staging "swap-running"
  fi
  if [ -d "$PATCHED" ]; then
    # 备份命名：marker 旧 sourceVersion > 旧包 Info.plist 版本 > 时间戳兜底，保证 mv 永不撞名
    local bak_ver bak_base
    bak_ver=$(get_marker_version)
    if [ -z "$bak_ver" ]; then
      bak_ver=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$PATCHED/Contents/Info.plist" 2>/dev/null || true)
      if [[ "$bak_ver" == *"Will Create"* ]] || [[ "$bak_ver" == *"Does Not Exist"* ]]; then bak_ver=""; fi
    fi
    if [ -z "$bak_ver" ]; then
      bak_ver="ts$(date '+%Y%m%d-%H%M%S')"
    fi
    bak_base="$(dirname "$PATCHED")/ChatGPT-Patched.bak.$bak_ver"
    PATCH_BAK="$bak_base"
    rm -rf "$PATCH_BAK"
    mv "$PATCHED" "$PATCH_BAK"
    log "backed up existing patched copy -> $PATCH_BAK"
  fi
  mv "$STAGING" "$PATCHED"
  STAGING=""
  log "swapped staged build into place -> $PATCHED"
  cleanup_backup

  printf '{"sourceVersion":"%s","patchRevision":"%s","builtAt":"%s"}\n' \
    "$version" "$PATCH_REVISION" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$MARKER"
  log "marker written: $version"
  # 重建落地后收口 Sparkle：用户级 defaults 优先级高于 Info.plist，必须按新的
  # bundle id 再关一次，并清掉上一轮已经下载好的官方更新包。
  sparkle_defaults_off
  # 2026-10-07：离线启动别退回英文 —— 种一份 Chromium locale（账号语言只在联网时可取）
  python3 - "$HOME" << 'PYEOF' || true
import json, os, sys
p = os.path.join(sys.argv[1], "Library/Application Support/Codex-Patched/Local State")
try:
    d = json.load(open(p)) if os.path.exists(p) else {}
except Exception:
    d = {}
d.setdefault("intl", {}).update({"app_locale": "zh-CN", "accept_languages": "zh-CN,zh,en-US,en"})
os.makedirs(os.path.dirname(p), exist_ok=True)
json.dump(d, open(p, "w"), ensure_ascii=False, indent=2)
PYEOF

  # 每次重建顺手维护 CLI 软链：官方再改布局，手机端 ccpocket 桥也不会断
  ensure_cli_symlink
  ensure_cua_wrapper
}

install() {
  # 2026-10-20：**版本感知**。以前这里只查 is_patched()（"asar 里有没有补丁特征"），
  # 完全不看官方版本。于是官方升级后如果 --auto-update 因"副本正在运行"被 defer，
  # 安装器回退到 --install 就会走进这个分支：日志写 "already patched, skip"、
  # 然后 open 旧副本 —— **假成功**，副本还停在旧版本，用户以为配好了。
  # 现在只要 marker 版本 ≠ 官方版本，就必须重建（运行中则明确报错，绝不静默跳过）。
  local current marker_ver marker_rev
  current=$(app_version)
  marker_ver=$(get_marker_version)
  marker_rev=$(get_marker_revision)
  if [ -n "$current" ] && [ "$current" != "unknown" ] && [ "$current" = "$marker_ver" ] \
       && [ "$marker_rev" = "$PATCH_REVISION" ] && copy_healthy; then
    log "already patched at $current (revision $PATCH_REVISION), healthy, skip"
  else
    if [ -n "$current" ] && [ "$current" != "unknown" ] && [ "$current" = "$marker_ver" ] \
         && [ "$marker_rev" != "$PATCH_REVISION" ]; then
      log "patch revision mismatch (patched=${marker_rev:-legacy}, required=$PATCH_REVISION) → rebuilding"
    elif [ -n "$current" ] && [ "$current" != "unknown" ] && [ "$current" = "$marker_ver" ] && ! copy_healthy; then
      log "副本存在但体检不通过（损坏/签名失效/启动器缺失）→ 自动重建修复"
    elif is_patched; then
      log "version mismatch (patched=$marker_ver, source=$current) → rebuilding"
    else
      log "not patched → building"
    fi
    if patched_running; then
      log "ERROR: patched copy is running, cannot rebuild (quit it and retry)"
      exit 1
    fi
    build_patched || exit 1
  fi
  ensure_cua_wrapper
  if patched_running; then
    log "patched copy already running, skip launch"
    return 0
  fi
  log "launching patched copy..."
  open "$PATCHED"
  log "launched $PATCHED"
}

auto_update() {
  SILENT=1
  local current marker_ver marker_rev
  current=$(app_version)
  marker_ver=$(get_marker_version)
  marker_rev=$(get_marker_revision)

  if [ -z "$current" ] || [ "$current" = "unknown" ]; then
    log "auto-update: cannot read source version, skip"
    exit 0
  fi
  if [ "$current" = "$marker_ver" ] && [ "$marker_rev" = "$PATCH_REVISION" ] && copy_healthy; then
    ensure_cua_wrapper
    log "auto-update: up to date ($current, revision $PATCH_REVISION), no action"
    exit 0
  fi
  if patched_running; then
    log "auto-update: update available ($current/$PATCH_REVISION vs $marker_ver/${marker_rev:-legacy}) but patched copy running, defer"
    exit 0
  fi
  log "auto-update: rebuild needed ($marker_ver/${marker_rev:-legacy} -> $current/$PATCH_REVISION)"
  if build_patched; then
    log "auto-update: rebuilt successfully at $current"
  else
    log "auto-update: rebuild FAILED, source app untouched"
    exit 1
  fi
}

uninstall() {
  log "== uninstall =="
  if patched_running; then
    log "patched copy running, killing..."
    pkill -f "$PATCHED/Contents/MacOS" 2>/dev/null || true
    sleep 1
  fi
  if [ -d "$PATCHED" ]; then
    rm -rf "$PATCHED"
    log "removed $PATCHED (official app in /Applications untouched)"
  fi
  # 不留 600MB 僵尸包
  rm -rf "$(dirname "$PATCHED")"/ChatGPT-Patched.bak.* 2>/dev/null || true
  log "removed stale backups (ChatGPT-Patched.bak.*)"
  rm -f "$MARKER"
  if [ -f "$AGENT_PLIST" ]; then
    launchctl unload "$AGENT_PLIST" 2>/dev/null || true
    rm -f "$AGENT_PLIST"
    log "launchd agent removed"
  fi
}

status() {
  local src src_ver patched_ver
  src=$(resolve_source)
  src_ver=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$src/Contents/Info.plist" 2>/dev/null || echo "unknown")
  if [[ "$src_ver" == *"Will Create"* ]] || [[ "$src_ver" == *"Does Not Exist"* ]]; then src_ver="unknown"; fi
  if [ -d "$PATCHED" ]; then
    patched_ver=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$PATCHED/Contents/Info.plist" 2>/dev/null || echo "unknown")
    if [[ "$patched_ver" == *"Will Create"* ]]; then patched_ver="unknown"; fi
    echo "source:        $src ($src_ver)"
    echo "patched copy:  $PATCHED ($patched_ver) ($(is_patched && echo patched || echo unpatched))"
  else
    echo "source:        $src ($src_ver)"
    echo "patched copy:  not built"
  fi
  echo "marker:        $(get_marker_version)"
  echo "patch revision: $(get_marker_revision) (required: $PATCH_REVISION)"
  echo "agent:         $([ -f "$AGENT_PLIST" ] && echo "plist installed" || echo "not installed")"
}

case "${1:-}" in
  --install)   install ;;
  --auto-update) auto_update ;;
  --uninstall) uninstall ;;
  --status)    status ;;
  *) echo "usage: $0 {--install|--auto-update|--uninstall|--status}"; exit 1 ;;
esac
