---
name: codex-patched-maintenance
description: 维护 ChatGPT 桌面版 DeepSeek 双开副本（ChatGPT-Patched.app）及 OpenCode 小组件生成的补丁。涵盖：官方升级重建、app.asar / webview.asar 等长补丁与完整性哈希、自签证书和 entitlements、CODEX_HOME 隔离、launchd 自动更新，以及 26.1201 的 Statsig 离线功能回退（新版侧边栏、浏览器/CUA、标签页引用、音乐律动）和断网/仅 VPN 可用类故障。Use when 用户提到 ChatGPT-Patched、副本、双开、picker-patch、重建、离线界面或浏览器消失、cua_repl、代码签名、appshot、CUAService、Zen/Go 400 或 Codex 副本维护。
---

# ChatGPT-Patched 副本维护手册

## 架构总览

```
~/Applications/ChatGPT.app                   官方版（2026-12-24 当前 26.1218.42203 / 最新 appcast 26.1218.51550；SOURCE 也兼容 /Applications/ChatGPT.app）
~/Applications/ChatGPT-Patched.app           DeepSeek 副本（同版本，补丁代际当前 20261224.1）
~/.codex-deepseek/                           副本 CODEX_HOME（会话/登录/记忆全隔离；模型数以 models.json 为准，别写死）
~/Library/Application Support/Codex-Patched/  副本 Electron userData（缓存/登录态/Statsig 缓存）
~/.codex/picker-patch/                       线上补丁脚本、证书、备份和 patch-state.json
~/Library/Project/OpenCodeGoWidget/          OpenCode 小组件仓库；patch.sh 与 skill 的工程真源
~/Library/LaunchAgents/com.steve233.codex-picker-patch.plist  launchd 自动检查更新
```

**2026-12-24 当前基线**：官方 `26.1218.42203`（appcast 最新 `26.1218.51550`），
小组件 `1.1.11.128`，`PATCH_REVISION=20261224.1`。历史章节保留当时版本号；
先读本节和 §50–53，不要把旧路径或旧闸值当现状。

副本由以下层次组成：

1. **模型可见性**：有旧 `useHiddenModels/amazonBedrock` 过滤器时等长翻转 `!== → ===`；26.1201+ 官方改用 provider-scoped `model/list`（`providerScopedModelList` 标记）时允许原生路径，不强行构造旧 pattern。
2. **app.asar**：禁用 Sparkle 更新源与开关（不要再改 `CodexCLI` 二进制）；把 26.1103+ CUA peer 鉴权所需的 OpenAI 签名 node wrapper 写进源头；离线中文默认值、浏览器收尾标记、fork 权限回退等也在这里。
3. **webview.asar（26.1201+ UI 本体）**：离线保留新版侧边栏、浏览器/CUA、标签页引用与音乐律动；Statsig 更新不能覆盖离线回退；随后重算 per-file/header/framework 完整性并签名。
4. **CODEX_HOME 隔离**：Info.plist 的 LSEnvironment 注入 `CODEX_HOME=~/.codex-deepseek`。
5. **Electron userData 隔离**：`Contents/MacOS/ChatGPT` 是 C 编译的 launcher，注入 `--user-data-dir=~/Library/Application Support/Codex-Patched`，真正主程序是 `ChatGPT.bin`。
6. **独立身份**：bundle id `com.steve233.codex-patched`，与官方 `com.openai.codex` 并存；重建后先验 bundle id + `ChatGPT.bin` + launcher，再谈 asar 特征。
7. **稳定自签**：`Codex Patched Signing` 证书 + `certs/ent2.plist`，保留 application-groups、automation、JIT、network 等必要权限。

## 关键路径清单

| 项 | 路径 |
|---|---|
| 官方本体 | `~/Applications/ChatGPT.app`（旧机可能在 `/Applications/ChatGPT.app`，`patch.sh:resolve_source` 会兜底） |
| 副本 | `~/Applications/ChatGPT-Patched.app`（主程序 `Contents/MacOS/ChatGPT.bin`，壳是 `ChatGPT`） |
| patch 脚本 | 工程：`~/Library/Project/OpenCodeGoWidget/Resources/codex/patch/patch.sh`；线上：`~/.codex/picker-patch/patch.sh` |
| 补丁标记 | `~/.codex/picker-patch/patch-state.json`（`sourceVersion` + `patchRevision` + `builtAt`） |
| 小组件 | `/Applications/OpenCode 小组件.app`（当前 1.1.11.128 / build 1111128） |
| 维护 skill | 仓库：`Resources/codex/skills/codex-patched-maintenance/SKILL.md`；运行时：`~/.codex-deepseek/skills/codex-patched-maintenance/SKILL.md` |
| 证书 | `~/.codex/picker-patch/certs/codex-sign2.{crt,key,p12}` |
| entitlements | `~/.codex/picker-patch/certs/ent2.plist` |
| 签名身份 | `Codex Patched Signing`，keychain `~/Library/Keychains/codex-signing.keychain-db`（密码 0000，p12 密码 codex123，openssl 导出需 `-legacy`） |
| 副本 CODEX_HOME | `~/.codex-deepseek/`（含 sessions、state_5.sqlite、auth.json、config.toml、models.json） |
| 副本 userData | `~/Library/Application Support/Codex-Patched/` |
| 备份 | `~/.codex/picker-patch/backup/`、`~/Applications/ChatGPT-Patched.broken.*` / `.bak.*`、`patch.sh.bak.*` |
| launchd plist | `~/Library/LaunchAgents/com.steve233.codex-picker-patch.plist` |
| 运行日志 | `~/.codex/picker-patch/patch.log`；app 日志 `~/Library/Logs/com.openai.codex/YYYY/MM/DD/codex-desktop-*.log` |

## 常用命令

```bash
~/.codex/picker-patch/patch.sh --install       # 若未 patch 则重建并启动副本
~/.codex/picker-patch/patch.sh --auto-update   # launchd 每小时调用：版本变了且副本未运行 → 重建
~/.codex/picker-patch/patch.sh --status        # 查看本体/副本版本、marker、签名/代理状态
~/.codex/picker-patch/patch.sh --uninstall     # 杀副本、删 bundle、卸 launchd（不动 CODEX_HOME）

cd ~/Library/Project/OpenCodeGoWidget
./build.sh --test                              # 全量门槛：patch 守卫、模型、用量、relay、构建等
./build.sh                                     # 构建 1.1.11.x 小组件、安装到 /Applications、生成 DMG/ZIP
```

版本标记：`~/.codex/picker-patch/patch-state.json`，必须同时核对 `sourceVersion` 与 `patchRevision`。
`is_patched()` 只看核心模型可见性，不等于所有版本专属补丁都在；看到“文件存在/已同步”还要看完整性、签名与最新日志。

## 版本升级流程（核心）

官方版每次更新后（`$HOME/Applications/ChatGPT.app` 或 `/Applications/ChatGPT.app` 版本号变化），launchd 会在副本未运行时自动重建。若自动重建失败，或需要手动升级：

1. **确认副本已退出**（`pgrep -f ChatGPT-Patched`），否则脚本拒绝重建
2. **先确认官方版本、asar 位置和补丁 source**：
   ```bash
   SRC="$HOME/Applications/ChatGPT.app"; [ -d "$SRC" ] || SRC="/Applications/ChatGPT.app"
   /usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$SRC/Contents/Info.plist"
   ls -lh "$SRC/Contents/Resources/app.asar" "$SRC/Contents/Resources/webview.asar"
   cat ~/.codex/picker-patch/patch-state.json
   ```
3. **核对模型可见性 pattern**：
   ```bash
   ASAR="$SRC/Contents/Resources/app.asar"
   grep -aboE 'useHiddenModels&&[^=!]*(["`]amazonBedrock["`][[:space:]]*!==|!==[[:space:]]*["`]amazonBedrock["`])' "$ASAR" | wc -l
   grep -aoF 'providerScopedModelList:"0.169.0-alpha.1"' "$ASAR" | wc -l
   ```
   旧正则命中必须唯一；26.1201+ 若旧过滤器消失而原生 `providerScopedModelList` 存在，允许跳过模型可见性补丁。不要把旧 26.825 `app-initial-B6Gk5KCN.js` 写法套到 26.1201。
4. **新 UI 补丁在 `webview.asar`**：26.1201 的渲染器界面、i18n、侧边栏/浏览器/Browser tab 提及、音乐律动门都在这里；`patch.sh` 对源码 pattern 必须 0→跳过、1→等长替换、≥2→拒绝。改完同步 `patch.sh`，跑 `./build.sh --test`。
5. **运行 `patch.sh --install` / 小组件点“配置”**，观察 `patch.log` 的 `marker written`、`pattern ... patched`、`asar integrity refreshed`、`codesign verify passed`；不要用带病 staging。
6. **验证**：
   ```bash
   /usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' ~/Applications/ChatGPT-Patched.app/Contents/Info.plist   # com.steve233.codex-patched
   /usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' ~/Applications/ChatGPT-Patched.app/Contents/Info.plist
   cat ~/.codex/picker-patch/patch-state.json
   codesign --verify --deep --strict ~/Applications/ChatGPT-Patched.app
   codesign --verify --strict ~/Applications/ChatGPT-Patched.app/Contents/Resources/codex-cli/CodexCLI.app
   ```
   打开副本后核对最新 `codex-desktop-*.log`：需要浏览器时应有
   `browser_use_availability_resolved available=true`、`mcp_server_startup_status_updated server=cua_repl status=ready`；
   用 CUA 不挂 VPN 验证 `cua.getState()` 能看到 `ChatGPT in-app browser`，再加号里能选到标签页引用。
7. **同步与提交**：工程改完自动提交推送；线上 `~/.codex/picker-patch/` 的修复一旦确认，必须回写仓库（`Resources/codex/patch/patch.sh`），避免下次重建被旧脚本覆盖。

**注意**：重建只删 `~/Applications/ChatGPT-Patched.app`，不动 `~/.codex-deepseek/`、聊天记录和密钥。正式路径可能是 `~/Applications` 而非 `/Applications`。

**历史备用包**：`/Library/Project/ChatGPT-26.820.zip` 是 26.825 时代回滚件，仅作历史参考；不要用它覆盖当前 26.1201 副本。

## 签名与 entitlements

- 签名身份：自签证书 `Codex Patched Signing`（RSA2048，10 年，OU=2DC432GLL2）。签名大小 1792（无 entitlements）/1855（带 ent2.plist）
- **为什么不用 ad-hoc**：ad-hoc 的 CDHash 每次重建都变，TCC 授权（屏幕录制/辅助功能）每次都要重新手动授权
- 证书信任：已加入系统信任（`security add-trusted-cert -r trustRoot -p codeSign ...`，系统域），gatekeeper 仍会 reject（无公证，预期内）
- ent2.plist 内容（重建时用 `--entitlements` 注入，缺了会导致 CUAService bootstrap failed）：
  - `com.apple.security.application-groups`: `2DC432GLL2.com.openai.codex.notifications`、`2DC432GLL2.com.openai.sky.CUAService`
  - `com.apple.security.automation.apple-events` = true
  - `com.apple.security.cs.allow-jit`、`com.apple.security.cs.allow-unsigned-executable-memory`、`com.apple.security.network.client`
- 完整官方 entitlements **不可用**：`com.apple.application-identifier=2DC432GLL2.com.openai.codex` 与副本 bundle id 冲突 → launchd spawn 失败（RBSRequestErrorDomain Code=5 / NSPOSIXErrorDomain Code=163）
- 签名前需解锁 keychain：`security unlock-keychain -p 0000 ~/Library/Keychains/codex-signing.keychain-db`

## 常见故障排查

> §1–49 是历年真实故障记录；标题里的版本号/路径是**当时现场**，用于对照同类症状，
> 不代表现在的安装位置或补丁代际。当前基线见顶部和 §50–53；执行命令前先用顶部路径探测。

### 1. CUAService bootstrap failed（智能快照/Computer Use 启动失败）
症状：日志 `RemoteHostedPIPContent CUAService bootstrap failed: Code=-10000`；trustd 报 `Entitlement ... is ignored because of invalid application signature or incorrect provisioning profile`。
根因：重签丢了 `application-groups` entitlements。
修复：用 `certs/ent2.plist` 重签（见上）。不要用完整官方 entitlements。

### 2. Appshot 无法附加智能快照（已知限制，-10000 AppleEvent）
症状：双击 Command → "无法附加智能快照"。日志：`Codex Computer Use Apple Event error -10000: Sender process is not authenticated`，`failureReason=start_request_failed:computer_use:-10000`。
根因：macOS Apple Events TCC 认证检查 **responsible process（启动链）**的 automation entitlement。副本主进程 ChatGPT.bin 是自签（无 provisioning profile），trustd 判其 entitlements 无效，即使证书被系统信任、即使 CUAService 本身是官方签名也无效。**这是自签架构的固有限制**，改信任设置、重启 tccd、手动加权限均无效。官方版正常是因为它是 Developer ID + 公证签名。
已知缓解尝试（均无效）：系统域信任设置、重启 tccd、删除重加屏幕录制/辅助功能授权。
注意：官方社区 openai/codex issue #18507/#19544/#28250 有同款错误，官方版也会偶发。

### 3. TCC 授权丢失（屏幕录制/辅助功能）
原因：重建后 CDHash 变化（若用了 ad-hoc）或签名身份变化。
修复：系统设置 → 隐私与安全性 → 屏幕录制/辅助功能，删除旧条目重新添加 `~/Applications/ChatGPT-Patched.app/Contents/MacOS/ChatGPT.bin`（或直接用证书签名避免此问题）。

### 4. 副本启动后被替换/无法打开
- 检查 `~/.codex/picker-patch/patch.log` 最后几行
- 检查签名：`codesign --verify --deep --strict ~/Applications/ChatGPT-Patched.app`
- 若 quarantine 属性：`xattr -dr com.apple.quarantine ~/Applications/ChatGPT-Patched.app`

### 5. 日志在哪看
- patch 脚本日志：`~/.codex/picker-patch/patch.log`
- app 主进程日志：`~/Library/Logs/com.openai.codex/2026/MM/DD/codex-desktop-<uuid>-<pid>-t0-i1-*.log`，搜索 `Appshot`、`computer-use-capture-handler`、`error`
- 系统侧：`log show --last 3m --predicate 'eventMessage CONTAINS "CUAService"'`
- 副本会话数据：`~/.codex-deepseek/sessions/`、`state_5.sqlite`、`~/Library/Application Support/Codex-Patched/Default/Local Storage/leveldb/`

### 6. Zen 网关 400：tools[N].function: missing field 'name'（web_search 工具）
症状：Codex 副本发消息即报 `Error from provider (Console): Upstream request failed: [invalid_request_error] Failed to deserialize the JSON body into the target type: tools[N].function: missing field name`（N 为工具序号，如 14）。
根因：models.json 中模型 `supports_search_tool=true` 时，Codex 会自动附加 `web_search` 工具（Responses API 里它是非 function 工具，`{"type":"web_search",...}` 无 `name` 字段）；opencode.ai Zen/Go 网关把所有工具统一转成 `{"type":"function","function":{...}}`，web_search 转换后 `function.name` 缺失 → 上游 serde 反序列化失败 → 整个请求 400。
- 官方 DeepSeek 直连**不受影响**（官方端点正确处理 web_search 工具）；问题只发生在 opencode.ai 网关路径（Zen 免费和 Go 付费共用网关，**Go 同样中招**）
- 参考：anomalyco/opencode issue #42090（Go deepseek-v4-pro 同款，已指派官方）、PR #40210（修复未覆盖 responses 路径）
- 修复：models.json 中对应模型条目 `supports_search_tool=false` 并**删除** `web_search_tool_type` 字段（留 true 才报错）。已修复：deepseek-v4-flash-free-zen、hy3-free-zen、mimo-v2.5-free-zen（2026-08-18）；官方 deepseek-v4-flash/pro 保持 true
- 影响：模型失去内置联网搜索（DeepSeek 系本就不可用，无实际损失）；改完重启 Codex 会话生效，无需动 proxy
- 教训：未来接入 Zen/Go 新模型时，默认 `supports_search_tool=false` + 无 `web_search_tool_type`，除非该模型在 Go 网关走原生 responses 路径（deepseek-* 已确认支持，见故障 9）

### 7. Go 订阅模型接入（2026-08-18 完成，2026-08-22 扩至 14 模型：Vision Exp）
- proxy 路由：`GO_SUFFIX="-go"`、`GO_UPSTREAM="https://opencode.ai/zen/go"`、`_rewrite_go_model()` 剥离后缀、请求分支 `go_route` 用 Go 端点 + ZEN_API_KEY（relay.py 顶部常量区）；新增 `NATIVE_RELAY_MODELS={"deepseek-v4-flash-vision-exp","deepseek-v4-flash-vision-exp-go"}`，`handle()` 中命中则跳过 `_rewrite_image_inputs` 直通原生视觉
- models.json **现有 14 个模型**（2026-08-22，无 Zen 免费：官方 deepseek-v4-flash-vision-exp/pro + Go 12 个 —— deepseek-v4-flash/pro-go、deepseek-v4-flash-vision-exp-go、mimo-v2.5/pro-go、glm-5/5.1/5.2/5.3-go、gpt-5.6-luna-go、muse-spark-1.2-contributor-go、ox-alpha-go 限时）。`supports_search_tool`：官方 Vision Exp/pro、deepseek-v4-flash/pro-go、deepseek-v4-flash-vision-exp-go、gpt-5.6-luna-go、muse-spark-1.2-contributor-go = true，其余 7 个（mimo/glm/ox-alpha）= false；`tool_mode` 全部 null
- 已删除（2026-08-18 精简）：hy3-free-zen、kimi-k2.7-code-go、kimi-k2.6-go、minimax-m2.7-go、grok-4.5-go（注：hy3-go 于 2026-08-21 按原生 responses 重新接入，见 §19，不再属删除列）
- 曾实测不可用已移除：qwen3.x 全系+minimax-m3/m2.5+kimi-k3（anthropic-only，responses wire 401 "not supported for format openai"）、mimo-v2-pro/omni（404 已下架）、kimi-k2.5（503 端点不可用）（注：gpt-5.6-luna 原 403 已于 2026-08-20 经 VPN 复测 200 并接入见 §13；hy3-preview 原 400 已于 2026-08-21 复测可用但仅作拦截见 §19）
- 推理档位：Go 网关对 reasoning.effort 全兼容（mimo 三档实测均 200），配置按 models.dev 官方能力裁剪即可
- **默认模型**：config.toml `model = "deepseek-v4.1-flash-go"`、`model_reasoning_effort = "max"`；新机安装器的默认对话与记忆模型也统一到这一项。
- **2026-08-18 全量核对**：8 个 Go 模型用带 assistant 历史消息的完整请求重放，全部 HTTP 200 且正常输出（mimo 232 字、glm-5.2 10 字+工具、glm-5.1 22 字+工具、glm-5.3 152 字、glm-5 310 字、mimo-pro 232 字、flash 148 字、pro 215 字）；官方直连 200；Zen 免费模型 429（限流，非不可用）（2026-08-21 已删 Zen 模型，当前 12 个 Go 模型均 200，见 §18/19）

### 8. Go 网关 chat 适配模型 SSE 事件缺失（mimo/glm/kimi/hy3"完成但无文本"）
症状：Codex 里选 mimo-v2.5-go（及 glm/kimi/hy3 系）发送后，UI 显示完成但**没有任何回复文本**；deepseek-v4-flash-go/pro-go 正常。
根因：Go 网关对 chat 系模型走 chat→responses 适配路径，返回的 SSE 流**缺标准 Responses 事件**：无 `response.created`/`in_progress`，`output_text.delta` 和 `function_call_arguments.delta` 无 `item_id`/`output_index`（用 curl 重放可见事件只有裸 delta+completed+ping）。Codex 客户端无法把文本挂到输出项上 → 静默丢文本。flash/pro 是原生 Responses 协议模型，事件完整，故正常。
修复：proxy 新增 `_complete_sse_frame()`（relay.py），在 `_rewrite_sse_frame`（apply_patch 桥）**之前**对每帧做协议补全：
- 流缺 `response.created` 时合成 `response.created`+`response.in_progress`（序列号自增）
- 首个 `output_text.delta` 前合成 message 的 `output_item.added`+`content_part.added`，delta 补 `item_id`/`output_index`/`content_index`
- 首个 `function_call_arguments.delta` 前合成 function_call 的 `output_item.added`（若无上游帧），delta 补 `item_id`
- `response.completed`/EOF 时合成 `output_text.done`+`content_part.done`+`output_item.done` 收尾
- 流自带 `response.created`（flash/pro/官方直连）则完全透传，零改动；任何解析异常 fail-safe 转发原帧
- 验证：curl 重放 mimo/glm/kimi 请求，事件序列已完整（created→item.added→delta(带item_id)→done→completed），flash 对照流事件数与修复前一致
- 教训：chat 适配模型在 Codex 里不可直接使用，全靠该补全层兜底；新增此类模型接入后务必重放验证事件序列

### 9. web_search 剥离仅限 Zen/Go 路由（2026-08-18，17:00 起细化）
- 故障 6 的 `_strip_web_search_tool(parsed, model, go_route)` 必须**只在 zen/go 路由调用**（`ws_changed = (zen_changed or go_changed) and _strip_web_search_tool(parsed, model, go_changed)`）；无条件调用会误伤官方 DeepSeek 直连
- **2026-08-18 细化：Go 网关已把 deepseek-v4-flash/pro 切到 DeepSeek 原生 /v1/responses（PR #40210 注释，2026-08-05 上线），原生路径接受 web_search 并真实执行**（直连 Go 网关实测：flash/pro 带 web_search 均 200，flash 实际触发 3 次 web_search_call 联网）。因此剥离条件改为**仅保留「Go 付费路由 + deepseek-* 模型」的 web_search**（`go_route and model.startswith("deepseek-")` 则跳过剥离）；Zen 免费层和 mimo/glm/kimi/hy3 等 chat 适配模型仍必须剥离（免费层和 oa-compat 转换路径仍 400）
- **已恢复搜索**：models.json 中 deepseek-v4-flash-go、deepseek-v4-pro-go 设 `supports_search_tool=true` + `web_search_tool_type="text"`（2026-08-18，备份 models.json.bak.20260818202314）；Codex 客户端会为它们附加 web_search 工具，proxy 放行 → 可联网
- 上游修复状态（截至 2026-08-18）：PR #40210（SSE 补全+剥离非 function 工具）仍 Open 未合并；PR #42231（同修复）因缺 issue 链接被 bot 自动关闭；issue #42090 已指派 fwang。**mimo/glm 等 chat 适配模型的搜索需等上游**，代理无法模拟模型侧内置搜索
- 验证方法：`curl http://127.0.0.1:19100/v1/responses` 带 `{"type":"web_search","external_web_access":true}` 工具，flash-go 应 200 且响应含 `web_search_call` 事件；mimo-go 应 200（工具被剥离）且无 `web_search_call`

### 10. Go 网关 400：assistant 消息 content 数组（2026-08-18）
症状：同一会话第一条消息正常，**换新聊天后** Codex 报 `[400] Provider returned error`（mimo/glm/kimi/hy3 等 chat 适配模型）。
根因：Codex 回传的 assistant 消息 content 是**数组**（`[{"type":"output_text","text":...}]`，标准 Responses 格式）；Go 网关把这些模型转 chat 格式时，assistant content 数组无法映射到 chat schema → 整请求 400。第一个聊天里没有 assistant 历史消息所以正常；换新聊天后带上历史回复就炸。deepseek-v4-flash/pro-go 与官方直连是原生 Responses，接受数组不受影响。
定位方法：proxy 请求 dump 后二分 input——含 assistant 消息（role=assistant + content 数组）即 400；content 改字符串或 role 改 user 即 200。
修复：proxy 新增 `_normalize_assistant_content()`（relay.py），对 zen/go 路由把 assistant 消息 content 数组拼接成纯字符串（原生模型接受两种形式，无副作用）。
教训：新增 chat 适配模型时，验证用例必须包含「回传 assistant 消息」的场景（第二条消息），只测单条消息会漏掉此 bug。

### 11. 带图片聊天 mimo 400 = 故障 10 同根因（2026-08-18 排查结论）
症状：mimo-v2.5-go 在**带图片的聊天**里报 400，纯文本正常；deepseek-v4-flash-go 和 glm-5.2-go 带图片正常。
排查过程（耗时点，勿重复）：先怀疑图片聊天独有的输入结构——在重放 payload 里插入标准 `reasoning` item、`function_call`+`function_call_output` item（view_image 工具调用历史）以及两者组合，curl 重放**全部 200**，排除标准结构嫌疑；models.json 条目对比（input_modalities 均含 image、其余字段一致）也无差异。
最终结论：**仍是故障 10 的 assistant content 数组**——图片聊天轮次多、历史里必然带 assistant 消息数组，触发概率远高于纯文本；proxy 修复已部署但 Codex 客户端未重启（旧请求仍走旧构造路径），**重启 Codex 客户端后正常**，无需新代码。
教训：proxy 修复后若用户仍报错，先让用户重启 Codex 客户端再排查；图片聊天 400 不必再造新 dump，直接归因 assistant content 数组。

### 12. 官方 DeepSeek 联网历史切 Go 模型 400：web_search_call action 格式不兼容（2026-08-19 修复）
症状：用官方 DeepSeek（默认模型，supports_search_tool=true）联网搜索后，同一会话切到 Go 模型（deepseek-v4-flash-go/pro-go）即报 `[400] Provider returned error`；新开窗口正常。
根因：官方 DeepSeek 联网后历史里含 `web_search_call` item，其 `action.type="web_search"`（OpenAI 官方格式）。Go 网关 **deepseek 原生 responses 路径**只接受 `action.type ∈ {search, open_page, find_in_page}`，官方 `web_search` 触发 `input: unknown variant 'web_search'` 400。mimo/glm 等 chat 适配路径不受此限制（但 history 走 proxy 的 `_normalize_assistant_content` 修复后正常）。
定位方法：直连 Go 网关 `https://opencode.ai/zen/go/v1/responses` 重放带 `web_search_call` 的历史，二分 action 变体——`web_search`→400；`search`+`queries`（字符串数组）→200；`open_page`+url→200；空 output 或简化为单 item 不触发（需多轮完整历史才能复现）。
修复：proxy 新增 `_normalize_web_search_call(parsed)`（relay.py），对 zen/go 路由把 `action.type=="web_search"` 改写为 `{"type":"search","queries":[item.search_query 或 action.query 或 "search"]}`，output（搜索结果）原样保留；已是 search/open_page 的不动。接入调用链：`wsc_changed = (zen_changed or go_changed) and _normalize_web_search_call(parsed)`。
副作用：仅搜索词可能兜底为 "search"（搜索结果正文保留），实际影响可忽略；官方直连/纯文本不受影响。
验证：单测 4 种 case + 端到端 flash-go/mimo-go 带官方 ws 历史均 200（备份 relay.py.bak.20260819142412）。

## 回滚

- 从 git 恢复脚本：`cd ~/.codex/picker-patch && git log --oneline`，找到旧 commit 后 `git checkout <commit> -- patch.sh`
- 备份的官方原始文件：`~/.codex/picker-patch/backup/`（app.asar、Info.plist、config.toml.official-gpt-rollback）
- 卸载副本：`patch.sh --uninstall`（只删 bundle 和 launchd，不动数据）
- 官方版恢复纯 GPT：`cp ~/.codex/picker-patch/backup/config.toml.official-gpt-rollback ~/.codex/config.toml`

## 环境事实备忘

- macOS：darwin（Apple Silicon）；证书 p12 需 `-legacy`（openssl 3.x）
- **当前状态（2026-12-24）**：官方 `26.1218.42203`，小组件 `1.1.11.128`，补丁代际 `20261224.1`；实际配置后看 `patch-state.json`，不要沿用历史版本。
- `models.json`：副本 `~/.codex-deepseek/models.json`，模板 `Resources/codex/templates/models.json`；**个数会随接入变化，查 `jq '.models|length'`，不要写死**（2026-12-16 本机副本 31 条，模板 50 条是不同用途）。搜索能力看 `supports_search_tool` 与 `web_search_tool_type`，新增模型不要默认打开托管 `web_search`。
- **排序由 `priority` 字段决定，数组顺序只做同值稳定排序**；重排时 `models.json` 条目和 `priority` 一起改，先备份。当前默认模型从 `config.toml` 读，2026-12-16 为 `deepseek-v4.1-flash-go` + `max`。
- 视觉代理：launchd 常驻 `com.agent-relay`（端口 19100），另有 `codex-vpn-502-fix` 处理代理与本地网络的 502。
- 网络规则：除非用户明确指名，不要自行开 VPN 做下载、构建或验证；离线验证本身就是这些补丁的关键路径。需要 VPN 时先说明。

### 13. Go 新增 GPT-5.6 Luna / Muse Spark 1.2 Contributor（2026-08-20）
- 背景：用户要求接入便宜且原生 `openai-responses` 的 Go 模型。Luna（OpenAI，1.05M 上下文，$0.20/$1.20，`grok-4.5` 同级原生 responses）与 Muse Contributor（Meta，1M 上下文，$0.10/$0.20，数据用于改进模型）均走 `https://opencode.ai/zen/go/v1/responses`，pi.dev 确认 `sessionAffinityFormat=openai-nosession`，理论完美兼容 Codex
- 核对：Luna 初始 403 大陆封锁（需 VPN 全局 TUN），Muse 初始 403 `requires explicit opt in`（需 https://opencode.ai/workspace/wrk_01KT9VX0KZCD5SYNXH8D3EYJD8/go 同意数据采集）。Luna 经 VPN 复测 200，Muse opt in 后 200
- 接入：`models.json` 新增 `gpt-5.6-luna-go`（priority 5，context 1050000，reasoning low/medium/high/xhigh/max 五档）与 `muse-spark-1.2-contributor-go`（priority 6，context 1048576，reasoning low/medium/high/xhigh 四档，无 minimal/max），插于 `deepseek-v4-pro-go` 之后，其余 priority 顺延至 14；`config.toml` 默认模型切至 `deepseek-v4-flash-go/high`（用户指定）
- 联网：`relay.py:_strip_web_search_tool` 白名单从 `deepseek-*` 扩至 `("deepseek-","gpt-5.6-luna","muse-spark-1.2")`，`models.json` Luna/Muse 设 `supports_search_tool=true` + `web_search_tool_type="text"`
- 额度：Muse Contributor 最便宜但 Go 额度表未列；按 $0.10/$0.20 估算月约 15 万次（同 MiMo-V2.5 量级）

### 14. Go 网关 Luna/Muse 400 三连击与修复（2026-08-20，relay.py）
- **阶段1 `colon` 非法**：Luna 报 `Invalid 'input[5].id': 'rs_aaa:rs_bbb' Expected ^[a-zA-Z0-9_-]+$`。根因 Codex 回放 `rs_*:rs_*` 推理 ID 含 `:`。初修 `_sanitize_input_ids` 将 `:`→`_`，触发下一阶段
- **阶段2 `encrypted_content` 验签失败**：改 ID 后 Luna 报 `encrypted content could not be verified`，Muse 同款。根因密文与原始 ID 绑定，改 ID 即验签失败。改修：Go 路由下 `":" in id` 的 `input` 项剥离 `encrypted_content` 再改 ID
- **阶段3 `Item not found (store=false)` / `limit` 缺失**：剥离后 Luna 报 `Item rs_aaa_rs_bbb not found. store=false`，且 Luna/Muse 同报 `'required' Missing 'limit'`（工具 schema 严格校验：`properties` 含 `limit` 则 `required` 必须含 `limit`，DeepSeek 宽松但 Luna/Muse 严格）
- **最终修复（选 B：Go 全量但仅 Luna/Muse 触发）**：
  - `_sanitize_input_ids` 改为**直接丢弃** `id` 含 `:` 或 `id.startswith("rs_")` 的 `input` 整项（实为 Luna 专用，Muse/DeepSeek/mimo/glm 不产 `rs_*` 不触发；丢一条推理历史 vs 400 可接受）
  - 新增 `_fix_tool_required`：Go 路由下若工具 `parameters.properties` 含 `limit` 则补 `required` 含 `limit`（缺数组则补全 `properties` 全量）
  - 副作用：丢一条推理上下文、工具 `limit` 变必选；均仅 Go 路由，官方直连不受影响
- 教训：`rs_*` 推理密文与 `store=false` 语义在 Go 网关与 OpenAI 官方行为不一致，代理层需按模型家族区分严格度

### 15. Muse 推理档位核对（2026-08-20）
- pi.dev 官方：Muse 支持 `minimal/low/medium/high/xhigh`（`max` 不支持）；Luna 支持 `low/medium/high/xhigh/max`
- Codex 侧 `enabled-reasoning-efforts` 无 `minimal`，故 Muse 建模仅列 `low/medium/high/xhigh` 四档，Luna 五档已对齐

### 16. 跨模型长历史复用与 DeepSeek→Muse `query` 缺失（2026-08-20）
- 症状：DeepSeek 长会话（`input[670]`）切 Muse 报 `input[670].action missing required field query`。直接用 Muse 不报错，仅 DeepSeek 670 项历史→Muse 触发
- 根因：DeepSeek 历史 `web_search_call.action` 为 Go 定制 `{"type":"search","queries":[...]}`（仅 `queries` 数组），Muse 经 Go 严格校验 `query: string` 必选。`_normalize_web_search_call` 原仅 `web_search→search+queries` 单向，未补 `query`
- 修复：`relay.py:_normalize_web_search_call` 升级为**双字段兜底**——对所有 `web_search_call` 的 `action`，缺 `query` 则 `query=queries[0]`，缺 `queries` 则 `queries=[query]`，两者皆缺则 `query="search"`+`queries=["search"]`；保留 `web_search→search` 转换。Go 全量但实为跨模型历史触发，非长历史日常不触发
- 关联：同日新增拦截策略（见 §17），与本双字段修复互补：前者保跨 `search=true` 家族互通，后者保 `search=true→false` 不静默丢弃

### 17. `search=true 历史 → search=false 模型` 拦截与记忆模型切换（2026-08-20，用户选“拦截并提示”；2026-08-21 同步 ox-alpha/hy3）
- 背景：跨模型审计（14 模型）发现 `search=true(6个: 官方 DeepSeek×2 + deepseek-v4-flash/pro-go + luna/muse)` → `search=false(8个: mimo×2/GLM×4/ox-alpha/hy3)` 长历史复用必 400；用户要求**不静默丢弃 `web_search_call`，改为拦截提示新开会话**
- 实现：`relay.py` 新增 `_SEARCH_FALSE_MODELS`（`mimo-v2.5/pro, glm-5/5.1/5.2/5.3, ox-alpha/ox-alpha-free/x-preview-f-free, hy3/hy3-preview`）与 `_intercept_unsupported_history(parsed,model)`；`handle()` 中 `go_route` 时若目标为无搜索模型且历史含 `web_search_call`，直接 400 返回友好文案“Cross-model history blocked... Please start a new session... Model=xxx”（2026-08-20 初始为 `deepseek-v4-flash-free/mimo-v2.5-free`，2026-08-21 由 §18/19 替换为 ox-alpha/hy3，见 proxy 日志 `_SEARCH_FALSE_MODELS`）
- 记忆模型：`~/.codex-deepseek/config.toml` `memories.extract_model`/`consolidation_model` 由 `deepseek-v4-flash-go` → `mimo-v2.5-go`（用户指定，与默认对话模型 `deepseek-v4-flash-go` 分离）
- 副作用：仅长搜索历史切无搜索模型时硬拦截需手动新开会话，短/无搜索历史的日常切换无感；官方直连不受影响

### 18. Ox Alpha Free 限时接入与 Zen 双 ID 分叉（2026-08-21，用户指定 ox-alpha-go）
- 背景：`Ox Alpha Free` 为 stealth 限时免费模型（OpenRouter 标 `1,048,576-token context`，`glm-5.3-Vision` 猜测），`opencode.ai` 同时暴露但 **ID 分叉**：`Zen x-preview-f-free`（`https://opencode.ai/zen/v1/chat/completions`）与 `Go ox-alpha-free`（`https://opencode.ai/zen/go/v1/chat/completions`，`Go models list` 实测含 `ox-alpha-free`，`Zen ox-alpha-free → 401`，`Go x-preview-f-free → 401`）。用户要求删 2 个 Zen 套餐（`mimo/DeepSeek free` 日常 429 且 `_SEARCH_FALSE` 残留）并以 `ox-alpha-go` 友好别名接入 Go
- 核对：`Go ox-alpha-free` 直连 `200`（`reasoning_content` 正常），`reasoning_effort` 仅 `low/high/max` 合法（`medium/xhigh → 400 [1210] please use low, high, or max`），与 `deepseek-v4-flash` 同档；`supports_search_tool` 需 `false`（chat 适配路径，`web_search` 必 400，`SKILL.md:6` 同 `glm/mimo`）
- 接入：`models.json` 新增 `ox-alpha-go`（`priority 13` 置尾，`context 1048576` 对齐 OpenRouter，`reasoning low/high/max` 三档，`input_modalities text+image` 走代理视觉描述，`supports_search_tool=false` 无 `web_search_tool_type`），`glm-5.3-go` 模板；`relay.py:_rewrite_go_model` 新增 `GO_ALIASES={"ox-alpha":"ox-alpha-free"}`、`_rewrite_zen_model` 加 `ZEN_ALIASES={"ox-alpha":"x-preview-f-free"}`，`_SEARCH_FALSE_MODELS` 由 `deepseek-v4-flash-free/mimo-v2.5-free` 替换为 `ox-alpha/ox-alpha-free/x-preview-f-free`（三 ID 兜底，避免裸/Go/Zen 形态漏拦截）
- 验证：经 `127.0.0.1:19100/v1/responses` 单条 `200 OK`、SSE 含 `response.created/item_id/delta` 补全（`SKILL.md:8` 同 `glm/mimo`）、二轮带 `assistant content 数组` 合并后 `200`、`web_search` 剥离后 `200`、含 `web_search_call` 历史被 `400 Cross-model history blocked` 拦截（与 §17 同）；删除 Zen 模型后 `models.json` 13 模型日需重启 Codex 刷新选择器
- 教训：限时 free 模型跨 `Zen/Go` ID 不一致需别名层兜底；未来此类模型默认 `search=false` + `priority` 置尾，结束免费后直接删条目与别名即可

### 19. Hy3 接入（2026-08-21，原生 responses，无搜索，本地工具可用）
- 背景：用户评估 Hy3 能否像 DeepSeek 无缝适配；实测 `hy3`/`hy3-preview` 已在 `Go models list`（`https://opencode.ai/zen/go/v1/models`），按 Responses 原生接入，无需别名
- 核对：Go `https://opencode.ai/zen/go/v1/responses` 直连：`hy3` 带 `reasoning_effort` 全档 `minimal/low/medium/high/max/xhigh/ultra/none/不传` 均 `200`（无 `ox-alpha` 的 `[1210] low/high/max` 限制，比 DeepSeek 宽松），响应无显式 `reasoning` item（隐式思考）；`context 262144/max 128000/text->text/295B MoE 21B active`（OpenRouter `tencent/hy3`）；`tools:web_search` 直连必 `400 [400002] missing field name`（`_strip_web_search_tool` 需保持剥离），`function`（`apply_patch`/`echo`）直连 `200 stop_reason: tool_call` -> 本地工具可用
- 接入：`models.json` 新增 `hy3-go`（`priority 14` 置尾，`context 262144`，`reasoning low/medium/high/xhigh/max` 五档对齐 Codex `enabled-reasoning-efforts`，`supports_search_tool=false` 无 `web_search_tool_type`，`input_modalities text+image` 走代理视觉描述），复用 `ox-alpha-go` 模板；`relay.py:_SEARCH_FALSE_MODELS` 新增 `hy3/hy3-preview`（拦截含 `web_search_call` 的历史切入，复用 §17 `400 Cross-model history blocked` 文案），`_strip_web_search_tool` 保持剥离（无需白名单），`_rewrite_go_model` 无需别名（Go id 即 `hy3`），`hy3-preview` 仅作拦截不建模（偶发 `Model is unavailable`）
- 验证：经 `127.0.0.1:19100/v1/responses`（带鉴权 `sk-92e1c...`）单条 `200`（`1+1=2` 469 tokens）、`web_search` 剥离后 `200`、二轮 `assistant content 数组` 合并 `200`、`apply_patch` function `200`、含 `web_search_call` 历史被 `400 Cross-model history blocked` 拦截（与 §17/18 同）；`Go models list` 含 `hy3`/`hy3-preview`，`hy3` 单条/工具均稳，`hy3-preview` 偶发不可用故不建模
- 教训：原生 responses 模型即使无搜索也无需 SSE 补全（自带 `response.created`），与 DeepSeek/Luna/Muse 同档；无搜索模型一律 `search=false` + 进 `_SEARCH_FALSE`，搜索任务切 `deepseek-*/luna/muse` 即可

### 20. Ox Alpha / GLM-5.3 工具调用卡死：流式参数丢 `{"` 前缀（2026-08-23 修复）
症状：Codex 副本选 `ox-alpha-go`（及 `glm-5.3-go`）执行任何需要工具的任务（联网搜索、跑命令）时 UI 永远转圈"卡住"。会话 rollout 里出现上百次连续 `exec_command` 空参数/坏参数调用，每次输出都是 `failed to parse function arguments: expected value at line 1 column 1`；proxy 日志请求体每轮精确 +373 字节（一对坏 function_call+output 的序列化尺寸）无限重试。纯文本聊天完全正常。
根因：**上游 opencode.ai Go 网关的 chat→responses 流式适配器对 ox-alpha-free / glm-5.3 吞掉工具参数流的前两个字符 `{`+引号**：delta 首块为 `cmd":"` 而非 `{"cmd":"`，最终 done 帧 `cmd":"pwd"}`。Codex 收到非法 JSON → 执行报错 → 模型重试 → 死循环。**非流式模式完全正常**，mimo/hy3 走同一适配器也正常——是该两模型模板专属 bug。
影响面审查（2026-08-23 全量实测 14 模型流式 run_cmd 工具调用）：仅 `ox-alpha-go`、`glm-5.3-go` 中招；glm-5.2/5.1/5-go 已被网关切原生 responses（native_created=True）不受影响；官方 DeepSeek×2、deepseek-go×3、luna/muse 原生路径正常；mimo×2 chat 路径正常。hy3-go 正常。
修复（relay.py，备份 .bak.20260823224856）：
- 新增 `_repair_json_object_args(s)`：先 json.loads 校验（健康参数字节级透传），失败则按裸键模式 `^[A-Za-z_]\w*\s*"?\s*:` 补 `{"` 前缀 + 括号候选组合兜底，全失败返回原文
- 新增 `_fc_args_broken(args)` 判定
- 流式侧三处改写（仅无 response.created 的 chat 适配流生效，原生路径首帧短路零接触）：`close_function_call()` 合成帧用修复后参数；`response.function_call_arguments.done` 帧 arguments 修复改写；`response.output_item.done`（function_call）item.arguments 修复改写。**delta 保持逐字透传不缓冲**——codex-rs 从 output_item.done 取完整 item 执行工具，done 帧修好即可，避免缓冲延迟/并行调用分桶复杂度
- 请求侧新增 `_normalize_fc_args_history(parsed)`：zen/go 路由入站历史中解析失败的 assistant function_call 参数同款补括号（救活旧毒化会话，防模型模仿自己的坏历史复发）；挂 `(zen_changed or go_changed)` 条件链
- compat state 增加 `model` 字段（`self._last_model`）便于修复日志定位
验证：ox-alpha-go/glm-5.3-go 流式 done 帧均拼出合法 `{"cmd":"pwd"}`（日志 `repaired fc args at stream close`）；带坏参数历史的二轮请求 200 且日志 `repaired malformed function_call arguments in zen/go request history`；mimo-v2.5-go 与官方 flash 对照组响应逐字段一致零改动。
教训：①chat 适配模型的接入验证必须包含「流式工具调用」case，只测文本/单条消息会漏掉此类截断 bug；②UI"卡住"且 proxy 请求体匀速增长 = 客户端在死循环重试坏工具调用，直接查 rollout 里 function_call arguments 形态即可秒定位；③上游网关随时可能给某模型单独换适配路径（glm 家族一半原生一半 chat），每次接新模型都应全量回归工具调用。

### 21. ox-alpha-go / mimo-v2.5-go 全模型"一直超时"：Go 网关上游故障，本地无责（2026-08-25 排查）
症状：Codex 副本里 OX Alpha 与 MiMo V2.5 两模型持续超时/失败；OpenCode 客户端同款模型正常。proxy 日志可见两类失败：`RuntimeError: Upstream network error: [Errno 60] Operation timed out`（connect 75s 超时）与快速返回的 `HTTP 500 {"message":"Internal server error"}`。
定位链（勿重走）：①proxy 进程/端口/env 均正常 → ②shell 直连 `https://opencode.ai/zen/go/v1/models` 200（v4/v6 双栈均通，排除本机网络/TUN 黑洞）→ ③**用相同 payload 直连上游 POST /v1/responses 同样 500**（排除 proxy 改写层）→ 结论为 Go 网关侧故障。
2026-08-25 14:10 全量实测矩阵（直连 `opencode.ai/zen/go`，ZEN key；14:20 复测补抖动数据）：
| 上游模型 ID | /v1/responses | /v1/chat/completions |
|---|---|---|
| deepseek-v4-flash | **200** completed | 200 |
| deepseek-v4-flash-vision-exp | **200** completed | 200 |
| deepseek-v4-pro | **200**（incomplete 系 max_output_tokens 截断，非故障） | 200 |
| mimo-v2.5 | **500** | 抖动极慢：13–29s 才响应、偶发整体超时 |
| mimo-v2.5-pro | **500** | 200 |
| glm-5.3 / 5.2 / 5.1 / 5 | **全部 500**（glm-5.2 在 8-23 尚原生正常） | 全部 200 |
| ox-alpha-free | **500** | 间歇 200/503（try1=200 7.3s，try2=503 Endpoint unavailable） |
| gpt-5.6-luna（参考） | — | 500 |
| muse-spark-1.2（参考） | — | 401 ModelError |
结论：①**Go 网关 `/v1/responses` 路径对全部非 deepseek 模型系统性 500**（mimo×2/glm×4/ox-alpha 无一幸免，含已切原生 responses 的 glm-5.2），仅 deepseek 三模型原生链路存活——Codex 副本当前只有 deepseek-v4-flash/vision-exp/pro(-go) 可用；②chat 端点大体存活但质量劣化（ox-alpha 间歇 503 = 供应商不稳，mimo-v2.5 首响应 13–29s），OpenCode"能用但变慢"；③ox-alpha-free 若持续间歇 503 按 §18 教训删条目收尾；④Errno 60 connect timeout 为故障期伴随现象，非 VPN 问题。
处置：临时切 `deepseek-v4-flash-go/pro-go/vision-exp-go`；恢复探测命令 `curl -4 -sS -X POST https://opencode.ai/zen/go/v1/responses -H "Authorization: Bearer $ZEN_API_KEY" -d '{"model":"<id>","input":[{"role":"user","content":[{"type":"input_text","text":"hi"}]}],"max_output_tokens":64,"stream":false,"store":false}'`；必要时向 anomalyco/opencode 提 issue（附复现 curl）。

### 22. responses→chat 自动降级桥：网关转换层崩溃的本地兜底（2026-08-25 实施，commit b3d39c6）
背景：§21 矩阵确认 Go 网关 `/v1/responses` 对全部非 deepseek 模型系统性 500 而 chat 端点存活，用户选择本地桥接方案（而非等上游）。luna/muse 403/401 经用户确认为未挂 VPN 所致，非下线。
实现（relay.py，备份 .bak.20260825144457）：
- `RESPONSES_FALLBACK_MODELS = {mimo-v2.5/pro, glm-5/5.1/5.2/5.3, ox-alpha-free}` + `_RESPONSES_BROKEN_UNTIL` TTL 缓存（300s）
- handle() 中 go_route + `/responses` 路径 + 命中模型时：先探测 responses；`>=500` 或 TTL 内 → 关闭原响应，`_responses_request_to_chat()` 转换后 POST `/v1/chat/completions`；chat 成功则记 TTL 并经 `_send_chat_bridge()` 回写 Responses 协议，chat 也失败则返回带双状态码说明的 502（ox 上游间歇 503 时即此表现）
- 请求侧映射：instructions→system、input message→messages（assistant content 数组天然拍平=免 §10）、reasoning/web_search_call 丢弃、function_call(+output)→assistant.tool_calls/role=tool（同轮多 call 合并）、input_image→image_url 数组、扁平 tools→嵌套 function、reasoning.effort→reasoning_effort；**max_output_tokens 不透传**（防截断思考）
- 响应侧：聚合 chat SSE（content/tool_calls by index/finish_reason/usage）→ 一次性产出完整 Responses 帧序列 created→in_progress→message 链→function_call 链（delta/done）→completed(usage)；工具参数过 `_repair_json_object_args`（§20 同款保险）；非流式请求回 JSON response 对象
- 日志三态：`engaged upstream_status=X chat_status=200` / `upstream_status=0`=TTL 跳探测 / `fallback FAILED ... err=`=chat 也不可用
验证：单测（请求映射×7 场景、坏参数修复、非流式、图片、多 call 合并）+ 端到端经 proxy：mimo/glm-5.2/ox 流式文本与工具调用均 200（shell args `{"cmd":"pwd","limit":1000}`），TTL 快速路径生效，deepseek-v4-flash-go 对照组零改动
教训：①上游 chat↔responses 桥是 Go 网关最脆弱一环（§6/8/9/12/20/21 六次事故同一层），本地降级桥一次投资永久免疫此类故障，但代价是失去逐字流式（整段缓冲）且 reasoning_content 不回传；②新增 fallback 模型只需往 `RESPONSES_FALLBACK_MODELS` 加 ID（剥后缀后的上游名）；③网关恢复后桥自动回归直通路径（探测成功即清 TTL），无需人工干预。

### 24. 26.825 picker 重叠：33 个长名换行叠加（2026-08-31 修复，当时双端 26.825.51511）

症状：Codex 副本模型下拉 `33` 个 `Muse Spark 1.2 Contributor (Go)` 等长名在 `26.825.51511` 换行重叠（Kimi-2.6 处压行），`26.820.80927` 单行 `…` 不叠。

根因：`26.825` 的 `webview/assets/app-initial-B6Gk5KCN.js` 把 `26.820` 的单行样式改多行——
- `cmi:_comboboxRow`：`g=u?`whitespace-normal`:`truncate`` 条件换行（旧无此函数，`VI` 直接 `truncate`）
- `lz:Item`：`J(min-w-0,P?`whitespace-normal`:`truncate`)` + `J(min-w-0 text-xs...,F?`...)` 双处换行
- `mz.itemBase`：`rounded-lg px/py` → `flex min-h-36px items-center justify-center rounded-xl`（36px 容器撑不住两行）

`33` 个平均 18 字、最长 31 字（Muse Contributor）在 `w-65(260px)` 内必换两行后 `36px` 装不下即叠。A 验证（退 26.820 单行即不叠）已证非 models.json 数量问题。

修复（仅副本 `~/Applications/ChatGPT-Patched.app`，正本不动，`opencodex.me` 不改 asar 而用 priority 减量故不适用"33 全在"场景）：

```bash
npx --yes asar extract ~/Applications/ChatGPT-Patched.app/Contents/Resources/app.asar /tmp/fix-single
# app-initial-B6Gk5KCN.js 三处：
# g=u?`whitespace-normal`:`truncate` → g=`truncate`
# J(`min-w-0`,P?`whitespace-normal`:`truncate`) → J(`min-w-0`,`truncate`)
# J(`min-w-0 text-xs ...`,F?`whitespace-normal`:`truncate`) → J(`...,`truncate`)
# 可选：mz.itemBase 改回旧 rounded-lg（如仍叠）
npx --yes asar pack /tmp/fix-single /tmp/app-single.asar && cp /tmp/app-single.asar ~/Applications/ChatGPT-Patched.app/Contents/Resources/app.asar
security unlock-keychain -p 0000 ~/Library/Keychains/codex-signing.keychain-db
codesign --force --deep --sign "Codex Patched Signing" --keychain ~/Library/Keychains/codex-signing.keychain-db --entitlements ~/.codex/picker-patch/certs/ent2.plist ~/Applications/ChatGPT-Patched.app
rm -rf ~/Library/Application\ Support/Codex-Patched/GPUCache ~/Library/Application\ Support/Codex-Patched/CacheStorage ~/Library/Application\ Support/Codex-Patched/Code\ Cache && open ~/Applications/ChatGPT-Patched.app
```

验证：`grep -a "g=\`truncate\`" .../app.asar` 1 处、`w-65` 1 处、`models.json 33` 且 `display_name` 全长，`picker` 单行 `…` 不叠。备份 `/Library/Project/ChatGPT-26.820.zip` 可回滚。下次官方升 `26.826` 需在 `patch.sh --install` 后重做此单行补丁。

### 23. proxy 加固 P0-P5（2026-08-25，commits 1493651/1d3dc6b/81fe433，分支 feature/proxy-hardening）
对标 opencodex（github lidge-jun/opencodex）补齐五块短板：
- **P0 测试**：`tests/test_units.py`（12 单测：请求映射/SSE聚合/坏参数修复/预算截断/incremental translator）+ `tests/run_regression.py`（live e2e：deepseek 直通对照/mimo 桥流式/reasoning 可见/ox 工具调用/glm 非流式）。改 proxy 必跑：`python3 tests/run_regression.py`。教训：测试 helper 的 bytes join 混入 str、给截断参数断言 parse 成功——两个假红都是测试自身 bug，先怀疑脚手架再怀疑实现
- **P1 日志**：`_log()` 自动加 `[YYYY-MM-DD HH:MM:SS]` 前缀；每个 API 事务 finally 打一行 `txn method path model route status bridge ms`
- **P2 断流兜底**：`_send_response_sse` EOF 后若未见任何 terminal 事件 → 合成 `response.failed`（code=upstream_stream_interrupted），codex-rs 不再挂死
- **P3 流式**：新 `ChatBridgeTranslator` 类取代全缓冲——chat delta 逐块映射 output_text.delta/function_call_arguments.delta，done 帧仍过 `_sanitize_fc_args`（§20 保险）。实测 mimo 长回答正文 268 增量均匀铺满 12s（旧版单 blob）；glm 短诗 72 块/1.4s 属模型生成快，非攒批
- **P4 reasoning 可见**：chat 的 reasoning_content/reasoning delta → reasoning item（summary_part/text added/delta/done 链），实测思考 83 块从 0s 实时流出
- **P5 内存闸门**：累计文本 16MB 预算（超限 graceful 截断 incomplete）、非流式体 64MB 上限
- **P6-lite 附赠**：`_upstream_headers` 清洗 python-urllib UA（CF error 1010 实锤拦截该 UA；本地脚本经 proxy 全 403 即此因）→ 替换为 agent-relay/1.0
- 排障工具箱新增：直连 vs 经 proxy 的 delta 到达时间分布对照法（判别攒批在哪层）；readline 按 JSON 解析判 delta 类型（grep 字节串会漏转义形态）
- **搜索边车决策（2026-08-25，用户拍板：不做）**：评估过 opencodex 式方案（剥离托管 web_search → 合成 `web_search(query)` function → proxy 内部用可联网后端（候选 luna-go）跑 agentic 循环代搜，≤3 次/turn）。机制可行但①带托管搜索的调用消耗 Go 订阅额度极快（$12/5h 上限）②proxy 需从单发转发升级为有状态循环(~250 行)③§17 历史拦截需适配合成工具历史。维持现状:搜索任务手动切 deepseek/luna/muse,mimo/glm/ox 保持无搜索+§17 拦截保护

### 25. 记忆管线一劳永逸：mimo 最便宜 + 防超大 rollout 重试（2026-09-01）

症状：副本每次一打开就烧大量 `mimo-v2.5-go` 额度，`MEMORY.md 206KB≈35k tokens` 且每次重启都重试 13 个 `memory_stage1 error (EOF/expected value at line 1)`，单次 `consolidate_global` 输入 `MEMORY 35k + raw 37k + raw_memory 135k ≈70k`，用 mimo 也贵在量而非单价。`diagnose.py` 显示 `memory_stage1 error 13` 对应 3~19MB 的超大 `rollout-*.jsonl` 经 `127.0.0.1:19100` 代理时 JSON 截断（本次 19MB 的 `01a018ba` 等 13 个）。

根因：`[memories]` 的 `extract_model/consolidation_model` 选 `mimo-v2.5-go` 本身是对的（Go 表里 `$0.14/$0.28/$0.0028` 最便宜一档，仅比 `muse-spark-1.2 $0.10/$0.20/$0.002` 略高，远便宜于 `deepseek-v4-flash $0.44/$1.32`），贵在**量**：`use_memories=true` 时 35k 的 `MEMORY.md` 每轮对话都作前缀输入，且超大 rollout 反复入队重试。

处置（2026-09-01 已落地，本机为样板）：
- `config.toml` 显式 `max_rollouts_per_startup = 2`（在 `disable_on_external_context` 下一行），限流每次启动只扫 2 个新 rollout。
- 清理 `memories_1.sqlite` 中 `memory_stage1` 的 `error/running` 行 + `UPDATE stage1_outputs SET selected_for_phase2=1` + `finalize_phase2.py` 重建 `raw_memories.md`（45/45 已选，`memory_consolidate_global done`），并将 13 个超大 `rollout-*.jsonl`（3~19MB）移至 `/tmp/codex_mem_backup_<ts>/failed_rollouts/`。
- 重启后验证：`diagnose.py` 应 `memory_stage1 done 49 / error 0 / running 0`，`stage1_outputs 45 rows, 45 selected`。

长期保险：模板 `resources/templates/config.toml` 已同步加 `max_rollouts_per_startup = 2`，安装器默认 `mimo-v2.5-free-zen` 免费 + `memories=false` 默认关闭（2026-09-01 更新，commit 8672672）；对 `>8MB` 的 rollout 视为超上下文需手动总结或移走；`MEMORY.md 206KB` 的前缀成本固定 35k tokens/轮，欲再降需归档旧 Task Group。

### 26. 记忆默认关闭 + 免费模型（2026-09-01 2）

处置：安装器与 `resources/templates/config.toml` 默认 `generate_memories=false, use_memories=false, disable_on_external_context=true, extract_model=mimo-v2.5-free-zen`（之前为 `mimo-v2.5-go` 付费）；存量 `~/.codex-deepseek/config.toml` 的 `patch` 逻辑在更新时自动把 `generate/use → false, disable → true, extract → free-zen`（含 `max_rollouts_per_startup=2` 补齐），用户想开再手动改回 `true`。

### 27. MCP 搜索托管 + Muse 去搜对齐（2026-09-01 3）

背景：`models.json` 33 个中 27 个无原生 `web_search`（`mimo×3, glm×4, kimi×3, qwen×5, hy×2, grok, longcat, minimax×2, ling, nemotron×2, big-pickle`），`opencode.ai` 网关对它们 `400 missing field name`；`muse-spark-1.2-contributor-go` 曾 `true` 导致每轮 37 次 `web_search_call` + 9万 input 循环。
处置（2026-09-01 3 初版）：
- `resources/templates/models.json:1878` `muse-spark-1.2-contributor-go` `supports_search_tool true→false` 并删 `web_search_tool_type`，与 `free-zen` 对齐。
验证：`python3 -u websearch-server.py` `tools/list` 2 工具；`websearch("AI news 2026", numResults=2) → [parallel] 8 条` 已通（2026-09-01）。

### 28. 原生支持全开（2026-09-01 4，本地实测纠错）

背景：线上盲审 6/27 漏把 `muse` 与 `grok` 判 `false`。本地直打 `https://opencode.ai/zen/go/v1/responses`：`muse-spark-1.2-contributor` 带 `web_search` `200`（Meta 官博 `built-in web search grounding, $0.00825/搜`，`api.meta.ai` 原生）、`grok-4.6` 带 `web_search` `200`（`docs.x.ai/tools/web_search`，`grok-4.6 500k` 原生），`glm-5` 等 `500 Internal` 仍不通，`qwen/kimi/minimax/nemotron` `401 not supported for format openai`。
处置：`resources/templates/models.json` 与 `~/.codex-deepseek/models.json` 把 `muse-spark-1.2-contributor-free-zen/go` 与 `grok-4.6-go` 改回 `supports_search_tool=true + web_search_tool_type=text`，现 `✓ 有搜 9 个`（`deepseek×4 + vision×2 + gpt-5.6-luna-go + muse×2 + grok`），`✗ 无搜 24 个`（`glm×4, kimi×3, qwen×5, hy×2, mimo×3, minimax×2, longcat, ling, nemotron×2, big-pickle`，新加的 `qwen3.8/hy3` 等才真没有）；`relay.py:924` `_SEARCH_TRUE_PREFIXES` 加 `"grok-"`，`setup.command:7` 的 `MCP websearch` 保持仅 24 个无搜用，6→9 的 `muse/grok` 切回原生无需 MCP。
教训：不能只看 `models.json` 标 `false` 就判原生不支持，需按 `provider` 官文档（`developer.meta.com / docs.x.ai`）+ `zen/go/responses` 直打验证；新模默认 `false` 是对的，但 `muse/grok` 是老模已支持。

### 29. Union Alpha Free：Anthropic Messages 通道 + x-opencode-session 强制（2026-09-17）

背景：Go 新上限时免费 `Union Alpha Free`（网关 id `union-alpha`，限时、不计配额）。三条链路同时挂：①小组件配额表解析把它整行丢了（三个配额格写「无限制」，白名单里只有「无限」）；②Codex 侧 `model_discovery.py` 同一个病根，`union-alpha-go` 进不了 `models.json`；③就算进去了也跑不通——直打实测 `union-alpha` 只在 `/v1/messages`（Anthropic 格式）返回 `200`，`/responses` 与 `/chat/completions` 恒 `500`，而同一时刻 `qwen3.8-max / minimax-m3 / glm-5.3 / omen-alpha / hy4-preview` 全部 `200`（排除网关整体故障）。
处置：
- 小组件（1.1.9.3）：`GoQuotaRegistry` 免费白名单加「无限制/不限/不限量/free/unlimited」，缓存键升 `v3`，slug 归一 `union-alpha-free → union-alpha`，兜底名单刷到 28 行（`ox-alpha-free` 让位）；`GoQuotaChart` 删掉写死的 ox 分支、脚注改成从数据取免费行名。
- 代理新增 Anthropic Messages 通道：`MESSAGES_ALWAYS_BRIDGE = {union-alpha}` 直接走桥（不再浪费必 500 的 `/responses` 探测），新增 `_responses_request_to_messages`（instructions→system、function_call→`tool_use`、function_call_output→`tool_result`、tool→`input_schema`、连续同角色合并、`max_tokens` 必填兜底 32000）、`MessagesBridgeTranslator`（`message_start/content_block_delta/message_delta/message_stop` → Responses SSE，复用 chat 桥记账与字节预算）、`_build_messages_fallback_json`（非流式）；headers 换成 `x-api-key` + `anthropic-version: 2023-06-01`（Bearer 会 `401 Missing API key`）。
- **`x-opencode-session` 是这次捡到的线上雷**：官方开始强制该头，缺了直接 `400 MissingSessionID`，且 chat 端点也中招——实测 chat 桥（glm/mimo/qwen）在 14:01 已因此 502。代理以前从不发这个头，现在 go/zen 路由统一按「instructions+前几条消息+模型」指纹补发（同一对话稳定、不同对话不串号）。
- 两条桥都加瞬时 5xx（500/502/503/504）退避重试（只在没往客户端写字节前重试，不会重复计费）；实测 `union-alpha` 会随机回 `503 Endpoint is unavailable`，重试一次即成功。
验证（经 `127.0.0.1:19100` 真实打）：流式文本、`shell` 工具调用（`{"cmd":"pwd"}` 合法 JSON）、带 `tool_result` 的第二轮、`apply_patch` freeform（返回合法 V4A patch）、非流式、`union-alpha-go` 全部 `200`；对照组 `deepseek-v4-flash-go / mimo-v2.5-go / kimi-k3-go / qwen3.8-max-go` 仍 `200`（chat 桥恢复）；离线 66 项鲁莽用例 + 31 项单测全绿。
教训：网关每次加严（先是「Model not supported for format openai」从 500 改 401，现在是强制 session 头），只有拿对照组同刻直打才分得清「模型个别问题」和「网关整体变更」。`big-pickle`（Zen）当前上游 `401 Model is disabled`，与本改动无关。

补测（2026-09-17 2，上下文与档位对上真值）：
- **上下文 262144 / 输出 131072**：超长输入实测触发网关原文 `Prompt too long: about 360081 tokens estimated, but the maximum context length is 262144 tokens including the completion`；`max_tokens: 999999999` 实测回 `max_tokens exceeds maximum of 131072`；`models.dev` 的 `opencode-go/union-alpha` 与 `opencode/union-alpha` 两条元数据同为 `context 262144 / output 131072`，三方一致。`context_window`/`max_context_window` 已钉在 `CONTEXT_OVERRIDES`（防上游元数据漂移），`input_modalities text+image` 与 models.dev `modalities` 一致。
- **推理档位只有一档（`high`），不是漏配**：models.dev 明写 `reasoning_options: []`（`reasoning: true`，即「会思考但不可调」）；实测 `thinking: {enabled/disabled}`＋`budget_tokens` 512/1024/4096/32768/65536/90000 与 OpenAI 味的 `reasoning_effort`/`reasoning.effort` 全部被 200 接受但**行为完全一致**（同一题 4 次采样 output_tokens：默认 42.5 / disabled 41.0 / enabled 40），流式里也从不出现 `thinking` 块——即网关吞掉这些参数。故 registry 只声明 `high`，已写进 `reasoning_overrides.json` 钉住；想「快一点」只能换模型，别指望这个旋钮。
- 供应商抖动：`union-alpha` 会成片回 `503 Endpoint is unavailable`（实测连续 3 次），messages 桥的瞬时 5xx 重试次数因此从 3 次提到 4 次（退避 0.8/1.6/2.4s）。

### 30. 「另一台电脑点配置」全链路体检（2026-09-17 3）

方法：假 HOME + 假 launchctl（桩）跑**应用包里**的 `codex-oneclick-setup.command`，再跟本机逐字段比对。两条路各测一遍：干净安装（`--install`）、旧机更新（`--update`，预埋一份陈旧目录：删掉 union-alpha/hy4-preview/grok-4.6、glm-5.3-go 上下文改 99999 且档位写 medium、deepseek-v4-flash-go 档位写 low、hy3-go 上下文写 200000、塞两个假模型 ox-alpha-go / ghost-model-go、vision 文件新旧 mtime 混合）。
结论（干净安装 **完全一致**）：38 个模型、顺序一致、逐字段差异 **0**（context / max_context / input_modalities / default_reasoning_level / supports_search_tool / apply_patch_tool_type / display_name / supported_reasoning_levels）；`relay.py`、`model_discovery.py`、`reasoning_registry.json`、`reasoning_overrides.json`、`probe-new-model.sh` 五份 SHA-256 全一致；两个 launchd plist（代理 + 发现，6h/RunAtLoad）按假 HOME 路径正确落盘。
更新路径实测：新模型自动补回（union-alpha-go / grok-4.6-go / hy4-preview-go，37→40）、上下文纠回（hy3-go 200000→262144）、模态/显示名按 models.dev 纠正、陈旧代码文件按 mtime 覆盖、假模型进 prune-grace（12h 后下架）。
**本次修掉的真缺口**：目录里已存在、且覆盖层有手工实测档位的模型，同步时被 `if not (_reg.get(...))` 跳过 → 老机器上的错档位永远修不回来，而 `reasoning_registry.json` 是按目录生成的，等于**错目录反压手工覆盖层**（实测 glm-5.3-go 卡在 `['medium']`、deepseek-v4-flash-go 卡在 `['low']`，一致性检查还打印「以目录为准」）。现在抽出 `_effective_levels()`，优先级固定为**覆盖层 > models.dev > opencodex**，目录跟覆盖层不一致就纠回并打日志（`档位 xxx: [...] -> [...] (覆盖层纠回)`），一致性检查文案同步改成「覆盖层优先」。回归用例 `t_effective_levels_precedence` + `t_sync_heals_stale_levels`（用假 CODEX_HOME/CACHE_DIR 驱动整个 `sync()`）。
教训：跑任何会让 `model_discovery.sync()` 落盘的测试，必须同时 patch `CODEX_HOME`、`MODELS_JSON`、`CACHE_DIR` 及派生常量——第一次只 patch 了后两者，`sync_desktop_whitelist` 和 backup 步骤去写了真机 `~/.codex-deepseek/config.toml`，把白名单里的 `max` 抹掉了（已从备份还原，测试现已断言真机文件哈希前后一致）。

### 31. 「别的电脑小组件空白、主 App 正常」= 沙盒读不到 App Group（2026-09-17 4，1.1.9.7）

现象：某些机器小组件显示空（老版还写「未配置 ZEN_API_KEY」），主 App 一切正常。
根因：主 App **非沙盒**（`app.entitlements.plist`），小组件**沙盒**（`entitlements.plist`），唯一数据桥是 App Group 容器 `~/Library/Group Containers/2DC432GLL2.com.steve233.opencodego/widget_snapshot.json`。沙盒侧 `containerURL(forSecurityApplicationGroupIdentifier:)` 一旦返回 nil（App 没进 `/Applications`、被 Gatekeeper 重定位、ZIP 传输破坏扩展签名/entitlements、容器被清），`WidgetDataStore.load()` 就全空 → 走空态分支；那句文案是硬编码的「未配置 ZEN_API_KEY」，**跟 Key 毫无关系**，属误导。主 App 用自己的内存态 + `~/Library` 直写，所以完全无感。
排查（坏机器直接跑）：`mdfind "kMDItemCFBundleIdentifier == 'com.steve233.opencodego'"`（装了几份）、`codesign -d --entitlements - ".../OpenCodeGoWidget.appex" | grep -A2 application-groups`、`ls -la ~/Library/Group\ Containers/2DC432GLL2.com.steve233.opencodego/`、`log show --last 10m --predicate 'process == "OpenCodeGoWidget"' | grep -i deny`。已排除「App Group 名改过」这条（git 全history 只有 `2DC432GLL2.com.steve233.opencodego` 一个值）。
修复（1.1.9.7）：
- **备用通道**：非沙盒主 App 把快照也写进**小组件自己的沙盒容器** `~/Library/Containers/com.steve233.opencodego.widget/Data/Library/Application Support/OpenCodeGoWidget/widget_snapshot.json`——沙盒扩展读自己的容器永远允许，**不依赖任何 entitlement**。只在容器已存在时写，绝不自己建 `Containers` 目录。`save()` 现在三通道（App Group 文件 / 偏好域 / 小组件容器）逐一尝试并返回结果，失败主界面弹橙色告警（以前全是 `try?` 静默）。
- **空态文案分情况**：读不到共享数据 / 还没有数据 / 快照读取失败，三选一，不再一律甩 Key 的锅。
- **设置页「小组件自检」**：一键出报告（快照来源+时间、App Group 容器路径与文件是否存在、备用通道可写性、偏好域可用性）+「重写快照」按钮。
- 验证：用独立 harness（同源文件编译）实跑 `save()`，确认三通道文件全部落盘（317B 测试载荷→已由 App 刷新覆盖回真实数据）；`loadDetailed()` 正确报出 `App Group 文件`。
教训：这类「有的机器行有的不行」优先怀疑**进程沙盒身份/容器可见性**，而不是数据本身；给沙盒扩展留一条「读自己容器」的兜底通道，能一次性绕开签名、重定位、容器损坏三大类原因。

### 32. 续费换账期后「图是空的、数字还是上个月的钱」（2026-09-19，1.1.9.9）

现象：用户续费，套餐新周期 9/19 10:03 开始（`monthlyReset` 10/19）。账期标签页顶部显示 **$24.11**（上一个自然月的花费），下面柱子却是空的；切「自然月」也是 $24.11。
根因（两个叠加）：
1. **总数和柱子各算各的**：`App.swift` 顶部那个数是 `filteredDaily.reduce(0) { $0 + $1.total }` —— 把快照里**所有天**相加，跟账期/自然月开关无关；而柱子走 `MonthChartView.effectiveDates`（按窗口过滤）。窗口里没数据 → 图空；总数照旧把窗口外的天算进来 → $24.11。
2. **抓取器把「新周期还没用量」当成抓取失败**：`CostCrawler.fetchBillingCycleCosts` 先按账期窗口过滤，`if daily.isEmpty { return nil }`。新周期刚开、零用量 → nil → `WidgetSnapshotRefresher` 走「保旧」分支，把上一个月的数据当成本次结果继续用。反过来，一旦新周期有了用量（比如 9/19 用了 $0.04），窗口过滤只剩 9/19 一天，**9/1–9/17 的历史又被丢掉**，自然月视图跟着变空。
修复：
- 抽出 `Sources/ChartWindow.swift`：窗口唯一真源（账期 = 月重置日往前一月；自然月 = 数据锚点所在月），`dates/dateKeys/total` 三个入口；顶部总数改成 `ChartWindow.total(...)`，与柱子共用同一套日期。顺手把 `MonthChartView.windowDates/windowTotal` 的重复实现删掉。
- `fetchBillingCycleCosts` 不再只留账期窗口内的天：保留抓到的**整月**数据（月粒度抓取天然覆盖「当前账期 + 当前自然月」），由各视图自己按窗口过滤。这样账期看 9/19–10/18（$0.09），自然月看 9/1–9/30（$24.59），两边都完整；`if daily.isEmpty` 只在真的什么都没抓到（或整段无用量）时才返回 nil 走回退。
- 实测（真机真实数据 + 独立 harness 编译同一份源码）：修前「全部相加」= $24.59，修后账期窗口 = $0.09、自然月窗口 = $24.59；截图确认账期页顶部已是 $0.09。
顺带：`build.sh` 不再每次构建往桌面拷 DMG/ZIP（改成 `COPY_TO_DESKTOP=1` 才拷），避免几版下来桌面堆一片。
教训：**「总花费」这类数字必须和它旁边那张图共用同一个窗口函数**，否则窗口一变（换账期、跨月、切开关）就会出现「图空数字不空」这类自相矛盾的界面；另外抓取层要区分「没数据」和「抓失败」，否则正常的空周期会被当故障降级成旧数据。

### 33. 26.930 副本「可能已损坏或不完整」+ `Failed to get integrity`（2026-10-03，双缺陷叠加）

现象：官方升级到 **26.930.31730** 后自动重建的副本双击报「应用程序可能已损坏或不完整」；手工把主可执行文件补回去后，启动即崩（崩在 Electron 主进程）。崩溃报告：`~/Library/Logs/DiagnosticReports/ChatGPT.bin-2026-10-03-1422*.ips`。

根因（**两个独立缺陷叠加**，缺一不可）：

1. **clang 编译失败却继续签名收尾**：本机 CommandLineTools SDK 损坏 —— `ld: tapi error: malformed file` + `MacOSX27.0.sdk/usr/lib/libSystem.B.tbd: unknown architecture`。旧 `patch.sh` 只判断 `command -v clang` 与 `clang --version`，编译失败后不检查产物就往下走 → `Contents/MacOS/ChatGPT` 根本没生成，而 **`codesign --verify` 仍然通过**（代码签名不校验主可执行文件是否存在/非空）。
2. **26.930 起 Electron（≥154）框架摘要校验变成 fail-closed**：框架二进制 `__DATA_CONST,__asar_integrity` 段里内嵌 `32B 哨兵 AGbevlPCksUGKNL8TSn7wGmJEuJsXb2A` + `used(1)` + `version(1)` + `32B SHA256`，摘要 = plist 里 `ElectronAsarIntegrity` 按 key 排序后 `key+algorithm+hash` 的 SHA256。patch 必然改 asar 哈希 → 摘要不同步就 `IsIntegrityDictionaryValid()` 失败 → `Failed to get integrity` FATAL。旧版此处 fail-open，所以从没暴露。

排查（照抄）：

```bash
ls -l ~/Applications/ChatGPT-Patched.app/Contents/MacOS/        # 只有 ChatGPT.bin、没有 ChatGPT → 缺陷 1
grep -n "tapi error\|unknown architecture" ~/.codex/picker-patch/patch.log | tail -3
ls -lt ~/Library/Logs/DiagnosticReports | grep ChatGPT | head -3
grep -a -c "Failed to get integrity" ~/Library/Logs/DiagnosticReports/ChatGPT.bin-*.ips
```

修复（四步，**顺序不能换**）：

1. **补主可执行文件**：`cp ~/.codex/picker-patch/launcher-universal "$APP/Contents/MacOS/ChatGPT" && chmod +x "$APP/Contents/MacOS/ChatGPT"`（工程自带 arm64+x86_64 预编译启动器，机器上没装 clang 也能救）。
2. **重算框架摘要并原地写回**：从 `Contents/Info.plist` 的 `ElectronAsarIntegrity` 重算 SHA256，写进每个 `Contents/Frameworks/*.framework/Versions/Current/*` 里找到哨兵且 `used=1,version=1` 的槽位（哨兵 +34 起 32 字节）。
3. **重签**：`security unlock-keychain -p <pass> ~/Library/Keychains/codex-signing.keychain-db` → `codesign --force --deep --sign "Codex Patched Signing" --keychain … --entitlements ~/.codex/picker-patch/certs/ent2.plist "$APP"`。
4. **清缓存再启动**：删 `~/Library/Application Support/Codex-Patched/{GPUCache,CacheStorage,Code Cache}` 后 `open "$APP"`。

验证（三条都要过）：

- **独立复算摘要**逐字节一致（不要只看「能启动」）；
- `codesign --verify --deep --strict` 通过；
- 启动后 `~/Library/Logs/DiagnosticReports` 不再新增 ChatGPT 崩溃（本次 14:22–14:23 有 3 个，14:32 修复后 0 个，进程稳定驻留）。

已固化进仓库的护栏（2026-10-03 一起做，防复发）：

- `patch.sh`：clang 产物**非空**校验 → 失败自动回退 `launcher-universal` → 签名前硬校验 `[ -s "$bindir/ChatGPT" ] || exit 1`（旧的 `-x` 会放行 0 字节空壳）；新增第 4 步自动同步框架摘要；重建收尾顺手维护 `~/.local/bin/codex` 软链（26.930 把 CLI 挪到 `Contents/Resources/codex-cli/bin/codex`，悬空会断手机端 ccpocket 桥）。
- 新门禁 `scripts/test-patch-guards.sh`（4 条静态护栏 + 5 个行为用例：clang 失败必回退 / clang 可用走编译 / 启动器缺失必中止不留半成品 / 软链重指且幂等 / 无软链不主动创建），已进 `build.sh --test`。
- **纪律**：线上 `~/.codex/picker-patch/patch.sh` 的任何修复，必须当轮 `sync-from-home` 回仓库再重建 —— 安装器 `sync_newer_file` 是「内容不同就用包里的」（只留 `.bak.<ts>`），不回流就等于下次重建把修复冲掉。

教训：**「签名通过」≠「能启动」**。凡是「重建产物」的脚本，签名前必须校验**产物本身**（存在、非空、是 Mach-O），并把「改过 bundle 内容 → 所有嵌入摘要/哈希同步」写成脚本的硬步骤，别依赖平台默认 fail-open。

### 34. 26.1103 模型可见性 pattern 失配 → 重建 ABORTED → 副本退化成官方原版（2026-11-10）

症状：官方升到 `26.1103.60933` 后点「配置」，最后报 **「双开副本：失败」+「ERROR: ChatGPT-Patched.app 没有完成同步」**（退出码 1）。日志里关键三行：

```
检测到官方已升级（26.1027.61615 -> 26.1103.60933），副本仍在运行，尝试自动退出重建...
ERROR: pattern occurrences=0 (expected 1) for regex useHiddenModels&&[^`]*!==`amazonBedrock`, refusing to patch.
ABORTED:pattern-count
WARN: 正式路径上没有可用的副本，放一份官方原版进去（能打开，模型过滤未打补丁）
已放置官方原版副本（未打补丁）
```

**根因（单点，但后果连锁）**：26.1103 把模型可见性条件重写了——**字面量挪到运算符前面，并把模板串换成双引号**：

```js
// <= 26.1027（旧正则能吃）
o.useHiddenModels&&r!==`amazonBedrock`?o.availableModels.has(e.model):!e.hidden
// 26.1103+（旧正则吃不到：`amazonBedrock` 在 !== 左边，且是双引号）
o.useHiddenModels&&"amazonBedrock"!==a?o.availableModels.has(e.model):!e.hidden
```

连锁：正则 0 命中 → 脚本按纪律 `discard_staging`（这是对的，绝不带病签包）→ 但「保底留一个能打开的副本」逻辑把**未打补丁的官方原版**放到正式路径 → 副本能开、下拉里却没 DeepSeek 模型；同时 `patch-state.json` 仍是旧版本号，安装器新加的版本核对（§33 后那条）如实报「没有完成同步」→ 用户看到「配置失败」。

**定位方法**（本次实测最快路径）：

```bash
ASAR="$HOME/Applications/ChatGPT.app/Contents/Resources/app.asar"; [ -f "$ASAR" ] || ASAR=/Applications/ChatGPT.app/Contents/Resources/app.asar
grep -aboF 'useHiddenModels' "$ASAR" | wc -l          # 33 处（会误伤，别直接用）
for off in $(grep -aboF 'useHiddenModels' "$ASAR" | cut -d: -f1); do
  dd if="$ASAR" bs=1 skip=$((off-160)) count=420 2>/dev/null | tr -d '\000'; echo
done | grep -n 'amazonBedrock'                        # 只看带 amazonBedrock 的那处
```

真正要改的还是**唯一那一处** `useHiddenModels&&…amazonBedrock…!==`（26.1103 在 offset 321328766，`!==` 在 321328798）。另一处 `o&&!a&&"amazonBedrock"!==n`（`!isCustomModelProvider` 分支，offset ≈114361288）**不要动**：自定义 provider 走的是 `!hidden` 分支，改了反而影响官方账号的模型可见性。

**修复（已进仓库 + 门禁）**：

- `patch.sh` 顶部把两种形态收进一个正则，并新增 `PATCHED_REGEX`（体检/字节校验共用，不再各写一份）：
  ```bash
  PATTERN_REGEX='useHiddenModels&&[^=!]*(["`]amazonBedrock["`][[:space:]]*!==|!==[[:space:]]*["`]amazonBedrock["`])'
  PATCHED_REGEX='useHiddenModels&&[^=!]*(["`]amazonBedrock["`][[:space:]]*===|===[[:space:]]*["`]amazonBedrock["`])'
  ```
  `[^=!]*` 而不是 `[^`]*`：既能跨过旧形态的标识符，也不会吞掉 `!==`/`===` 造成回退误判。
- `scripts/test-patch-guards.sh` 新增 ②d：从脚本里抠出真正则，用 7 个受控样例断言「旧形态 1 / 新形态 1 / 已打补丁 0 / 体检认已打补丁 1 / 体检不误判未打补丁 0」，并检查 `is_patched` 与字节校验都引用 `$PATCHED_REGEX`（防again硬编码）。
- `relay/tests/test_installer_patch_robust.py`、`test_model_discovery_robust.py` 的正则与用例同步（新增 26.1103 形态）。

**验证链（2026-11-10 本机实测）**：`--install` → `pattern ... patched (===) at offset 321328798` → `asar integrity refreshed` → `launcher compiled with clang` → `codesign verify passed` → `marker written: 26.1103.60933` → 副本带 `--user-data-dir` 驻留、`codesign --verify --deep --strict` 通过、补丁字节 `321328766:useHiddenModels&&"amazonBedrock"===`、DiagnosticReports 无新增崩溃。

教训：**pattern 失配必须是「可诊断的失败」，不能悄悄降级成「能开但没功能」的官方原版**。看「配置失败」先看 `patch.log` 里是 `ABORTED:pattern-count` 还是签名/启动失败——前者只需更新正则，别急着重装或换 key。

### 35. 26.1103 内置浏览器 `native pipe closed before response`（2026-11-16）

症状：`cua.getState()` 能枚举 macOS App，但 `browsers: []`，错误为
`Browsers: Error: native pipe closed before response`。内置浏览器页面本身正常。日志：

```text
browser-use native pipe listening pipePath=/tmp/codex-browser-use/<uuid>.sock
browser-use native pipe rejected socket peer reason=untrusted-process-ancestry
```

根因：26.1103 新增 `browser-use-peer-authorization.node`。它检查 socket peer、parent、
grandparent 的 codesign `teamId` 与 `signingIdentifier`。官方的 `node_repl` 与 Codex CLI
都保留 OpenAI Developer ID（`2DC432GLL2`），但 patched app 的 Electron helper 是自签，
所以从 `node_repl` 往上看第二条父级就变成 self-signed，浏览器 IPC 被拒绝。这不是
CUAService bootstrap、TCC 或 application-groups 丢失；`SkyComputerUseService` 和
`Computer Use.app` 的官方签名均正常。

修复：不要关闭浏览器 IPC 鉴权。在 OpenAI 签名的 Node 与 `node_repl` 之间增加一个
保持存活的 Node wrapper，使 peer 的 parent/grandparent 均为官方签名的
`node`/`codex`：

```text
self-signed Electron
  -> OpenAI-signed codex app-server
    -> OpenAI-signed node (wrapper, stays alive)
      -> OpenAI-signed node_repl
```

工程实现：

- `scripts/cua-node-wrapper.cjs`：用 `spawn` 启动 `node_repl` 并透传 stdio/信号；**不能
  用 `exec`**，否则 wrapper 进程消失，父链又变回原来的错误结构。
- `scripts/patch-cua-mcp.py`：把
  `~/.codex-deepseek/plugins/cache/openai-bundled/unified-computer-use/<version>/.mcp.json`
  的 `cua_repl` 改为 OpenAI-signed `node → wrapper → node_repl`。
- **关键持久化**：只改上面的缓存文件不够。26.1103 每次启动都会根据 `app.asar` 里的
  `early-bootstrap.js` 重新生成 `.mcp.json`，把 wrapper 冲掉。`patch.sh` 必须在 asar 内把
  116 字节的源片段
  ```
  {[`mcp_servers.${s}`]:{args:[],command:h,env:w,...0===_.length?{}:{env_vars:Array.from(_)},startup_timeout_sec:120}}
  ```
  等长改成
  ```
  {[`mcp_servers.${s}`]:{args:[t+"/w.cjs",h],command:f,env:w,...0===_.length?{}:{env_vars:_},startup_timeout_sec:120}}
  ```
  其中 `t=CODEX_HOME`、`f=官方签名 node`、`h=node_repl`。
- `patch.sh: ensure_cua_wrapper`：重建、`--install` 和 `--auto-update` 时同步 wrapper 与缓存清单。
- `scripts/test-cua-peer-chain.js`：三层 OpenAI-signed Node 子进程链 + 原生 addon 回归测试。

单独验证授权链：

```bash
CUA_PEER_ADDON="$PATCHED/Contents/Resources/native/browser-use-peer-authorization.node" \
  "$PATCHED/Contents/Resources/cua_node/bin/node" \
  ~/.codex/picker-patch/scripts/test-cua-peer-chain.js coordinator
# 期望：{"authorized":true,"teamId":"2DC432GLL2","signingIdentifier":"node"}
```

当前运行中的 MCP server 不会热替换 `.mcp.json`；安装/修复后需重新打开 ChatGPT-Patched，
或让插件运行时重新加载，再用 `cua.getState()` 验证 `browsers` 不再为空。若只发布
`.mcp.json` 修复，重启后问题会复发——必须用 `grep -aqF 'args:[t+"/w.cjs",h],command:f'`
确认副本的 `app.asar` 本身已带源头补丁。

### 36. 离线启动回退英文：`enable_i18n` 默认值（2026-11-16）

症状：联网启动时中文正常，完全退出后不连外网再打开变成英文；`config.toml` 里
`localeOverride = "zh-CN"` 和 `Local State` 的 `intl.app_locale=zh-CN` 都还在。

根因：桌面端语言包加载器和执行选择器对同一个 Statsig layer `72216192` 使用了不同默认值：

```js
// 实际加载语言包
get("enable_i18n", false)
// 设置页选择器
get("enable_i18n", true)
```

离线时 Statsig 配置不可达，加载器取 `false`，中文语言包根本不会注入。相关公开 issue：
<https://github.com/openai/codex/issues/52471>、
<https://github.com/openai/codex/issues/24741>。

修法：在 `app.asar` 中只把语言包加载器的 `false` 改 `true`，等长 1 字节；随后照常重算
per-file integrity、asar 头哈希、框架内嵌摘要并重签。26.1103 本机实际形态是双引号：

```text
get("enable_i18n",!1)  ->  get("enable_i18n",!0)
```

旧版本/GitHub 脚本可能是反引号，所以 `patch.sh` 同时兼容两种；但两者合计必须恰好 1 处。

**体检陷阱**：设置页本身已经有一处 `enable_i18n=!0`，不能只 grep true 判断已修复；
必须同时满足“ false 为 0、true 至少为 1”。否则旧副本会被误报为完整打补丁。

离线验收：彻底退出副本、断网后重开，检查主界面是否出现中文（例如“新聊天”“设置”），
并确认 `document.documentElement.lang` 为 `zh-CN`。若仍旧英文，先确认 asar 里目标
`false` 已消失，再查签名/崩溃报告，不要反复重选语言。

### 37. 26.1117 CUA 压缩变量名漂移 → integrity 断言失败（2026-11-21）

症状：官方升到 `26.1117.31558` 后重建，模型 pattern 命中正常，随后停在：

```
Traceback (most recent call last):
  ...
AssertionError: cua signed-node wrapper: found 0, expected (1,)
ERROR: asar integrity refresh failed, removing broken copy
ABORTED:integrity
```

兜底再次把未打补丁的官方原版放到正式路径，配置自检报「没有完成同步」。

根因：CUA（浏览器 IPC）补丁原先硬编码了压缩后的环境变量数组名：

```js
// 26.1027 及以前
...0===_.length?{}:{env_vars:Array.from(_)}...
// 26.1117：同一段逻辑，压缩器把 _ 改成了 k
...0===k.length?{}:{env_vars:Array.from(k)}...
```

外层作用域没变：`PO:function({...,codexHome:t,...,nodePath:f,nodeReplPath:h,...})`，
所以 `args:[t+"/w.cjs",h]` + `command:f` 仍然成立，只有 `_`/`k` 需要自适应。

修法（`Resources/codex/patch/patch.sh` 第 2 段 CUA）：

1. 用结构正则匹配整段，捕获环境变量数组名，回填到 `0===X.length` 与 `Array.from(X)`；
2. 替换前检查匹配点前 8KB 内仍有 `codexHome:t` 和 `nodePath:f`，否则拒绝猜测；
3. 仍然要求唯一命中 + 等长替换（偏移不变，per-file integrity 才能原地重算）。

门禁：`scripts/test-patch-guards.sh` 不再比对字面量长度，而是把 patch.sh 里的 CUA 段
抽出来直接跑 5 个样本：26.1011 形态（`_`）、26.1117 形态（`k`）、作用域重命名（拒绝）、
零命中（拒绝）、重复命中（拒绝）。

验收：重建日志出现 `asar integrity refreshed`、offset 不变、`patch-state.json`
版本等于官方版本、`codesign --verify --deep --strict` 通过、进程驻留、asar 中
`args:[t+"/w.cjs",h],command:f` 恰好 1 处。

教训：asar 里的小写单字母是压缩器产物，**任何跨版本硬编码都可能一夜失效**；
结构匹配 + 作用域哨兵 + 唯一性断言，比“这版能用”的字面量稳。

### 38. 浏览器收尾标记 `::browser-complete` 原样显示（2026-11-21）

症状：用内置浏览器查完资料，助手回复只剩一行
`::browser-complete{title="..."}`，没有变成“浏览器已完成”的小卡片，用户也拿不到正文答案。

根因：桌面端只在 `agentMessage.phase === "commentary"` 时解析这个标记；Go/DeepSeek 走
chat-completions 桥，上游没有 phase 概念，桥接层原先也不补，消息以 `phase:null` 落库，
App 就把它当普通文本渲染。会话库可直接验证：

```sql
select json_extract(item_json,'$.phase'), json_extract(item_json,'$.text')
from thread_items where thread_id='...' and item_type='agentMessage';
```

修法：

1. `Resources/codex/relay/proxy/bridges_chat.py` 对以 `::browser-complete{` 开头的消息补
   `phase:"commentary"`（流式 `output_item.added`/`done` 与非流式 JSON 都覆盖）；
2. 普通消息仍然不带 phase，避免误伤最终回答的分组与 artifact 扫描；
3. `AGENTS.md` 模板新增“浏览器任务收尾”：标记只是过程评论，发完必须继续给最终回答。

核验：`Resources/codex/relay/tests/test_units.py` 的 4 个用例（流式 phase、非流式 phase、
普通消息不带 phase、冒号前缀不会被永久扣住）。旧会话里已经落库的原文不会自动改写，
新消息才生效。

补充（同日第二次）：Go 模型实际可能走**直通 Responses**（relay 日志 `bridge=None`），
根本不经过 chat 桥，phase 仍为空。所以 `patch.sh` 另加 3b 段，直接去掉 App 解析器的
`phase==="commentary"` 门禁：`JtSC` 对普通文本返回 undefined，只有整条消息是
`::browser-complete{...}` 时才会变化；补丁写入稳定标记 `browser-phase-patch`。
因为是渲染时解析，**旧会话重新打开/重启后也会变成完成卡片**。relay 的 chat 桥补丁保留，
覆盖 bridge 链路；两条路径都修才完整。

### 39. 旧版 26.1013 被新版“可选补丁零命中”误杀（2026-11-24，1.1.11.94）

症状：另一台机器官方 Codex 是 `26.1013.40934`。配置日志里模型可见性 pattern 和
Sparkle feed 都已成功命中，随后却报：

```text
ERROR: asar integrity refresh failed, removing broken copy
ABORTED:integrity
```

外层统一文案很容易误导成 per-file integrity；真正原因在内联 Python 中。当前脚本依次做
三类版本专属补丁：

1. CUA signed-node wrapper（26.1103+ 才有源码）；
2. `::browser-complete` phase 门禁（26.1117+ 才有源码）；
3. 离线语言 `enable_i18n` 默认值。

旧版 asar 这三段都不存在，但脚本全都 `assert count == 1`。第一个
`cua signed-node wrapper: found 0` 就直接中止，asar 甚至还没写回。证书生成失败并回退
ad-hoc 是次要问题，不是本次 `ABORTED:integrity` 的原因。

修法：

- 版本专属补丁改为 **0 处明确 skip / 1 处 patch / ≥2 处拒绝**；旧版不能再因“无需修复”
  而失败；
- 核心模型可见性 pattern 仍是所有版本都必须恰好 1 处，绝不降级；
- `patch-state.json` 增加 `patchRevision`。安装器判定条件升级为
  `官方版本 + 补丁代际 + copy_healthy`，所以官方版本没变、但安装器带来了新 patch.sh 时，
  旧副本也会强制重建一次；
- `is_patched` 只要求核心模型补丁，避免旧版永远因为缺少 CUA/browser/i18n marker 被判
  unpatched；完整新旧兼容由补丁代际和构建成功共同保证；
- 配置后自检不再以“目录存在”作为 ✅，而会同时核对版本号、补丁代际和 `(patched)`。

定位命令：

```bash
tail -100 ~/.codex/picker-patch/patch.log
# 看到 asar integrity 外层错误时，继续往上看第一个 AssertionError；不要先查签名
```

门禁：

- `scripts/test-patch-guards.sh` 新增最小 `26.1013` asar 端到端样本：CUA、phase、
  i18n 三处全部缺失时，必须打印三种 skip 并完成 plist 头哈希刷新；
- CUA / phase 各自覆盖新版命中、旧版跳过、作用域漂移或重复命中拒绝；
- i18n 覆盖无源码 skip、双引号/反引号命中、重复命中拒绝；
- 静态断言安装器会核对 `patchRevision`，自检不再把文件存在误报为同步完成。

教训：兼容补丁要区分“核心必修”和“版本专属”。版本专属源码不存在是正常分支，
不能和“源码存在但重复/作用域漂移”共用同一个 `assert == 1`。

### 40. API Key 副本无法分支会话：`execution-config-loading`（2026-11-26，1.1.11.95）

症状：在 `ChatGPT-Patched.app` 的任意会话（包括全新短会话）点击
`Branch conversation` 或 `Branch in new worktree`，工作树 path-allocation 和
checkout 正常，但启动会话 fork 时立即报：

```text
App-server fork is not ready: execution-config-loading
```

与旧会话、上下文满和 Git 仓库是否有 HEAD 都无关。相关问题会同时表现为
`readSettings()` 返回 `{status:"not-ready",reason:"execution-config-loading"}`。

根因：26.1117 桌面 fork 流程要求
`statsigEvaluations.readExecutionAssignments(appServerVersion)` 返回
`defaultEnableFeatures`，并读取默认模式/详情设置。API Key、自定义 provider 的副本没有
官方账号完整的 Statsig execution assignments；普通聊天走宽松路径，fork 却在
`usePermissionSelection` 为 `null` 时直接抛错。

修法（`patch.sh` 第 3c 段）：

```text
if(null==E)throw new nW.uZ({status:"not-ready",reason:"execution-config-loading"});
→
if(null==E)E=!1;
```

`E=false` 表示 fork 使用 app-server 默认权限，不强制发送权限覆盖。替换保持 83 字节
长度，随后统一重算 per-file/header/framework integrity 并重签。该片段：

- 新版恰好 1 处：应用；
- 旧版 0 处：跳过；
- 2 处及以上：拒绝，避免误改其他状态机。

`PATCH_REVISION` 升至 `20261126.1`，已有同版本副本会被强制重建一次。

验证链：

1. `test-patch-guards.sh` 的新版命中、旧版跳过、重复命中拒绝全绿；
2. 当前副本 asar 中旧 83 字节片段为 0、新 fallback 为 1，文件总大小不变；
3. 独立复算 header SHA256 与 framework `__asar_integrity` digest 一致；
4. `codesign --verify --deep --strict` 通过；
5. 重启副本后在短会话尝试 Branch，确认不再出现 `execution-config-loading`。

回滚：把 `backup/fork-fallback-<timestamp>/app.asar` 和 `Info.plist` 还原后重新签名。
注意正在运行的 Electron 进程可能使用旧 inode；asar 写入使用临时文件 + `os.replace`，
避免原地覆盖正在运行的映射。

补充（同日第二次，1.1.11.96）：1.1.11.95 只修了普通消息预检的一条路径。真实 worktree
fork 还会先调用 `readPlacement()`；API Key 会话中
`sidebarCustomSectionsEnabled` / `useAppServerCustomSections` 仍未评估，函数直接返回
`not-ready`，因此日志里**没有 `thread/fork` RPC**。三份压缩源码分别位于
app-server-host、early-bootstrap 和 webview renderer，需要把：

```text
if(void 0===r||void 0===n)return{status:"not-ready",reason:"execution-config-loading"};
if(void 0===n||void 0===r)return{status:"not-ready",reason:"execution-config-loading"};
```

回退为：

```text
return{status:"ready",placement:null}
```

本轮实测三份数量为 `2 + 1`，全部等长替换，尺寸不变；排障时以“worktree 已 ready 但
无 `thread/fork` 请求”作为 readPlacement 分支的判据。





### 41. 查看图片后 400：`input/N/output` 校验失败（2026-12-10，1.1.11.107）

症状：模型调用 `view_image` 看完截图后，下一轮在聊天里直接显示

```text
Validation failed: input/14/output: must be string; input/14/output: must be array:
input/14/output: must match a schema in anyOf
```

回合中断，模型没拿到图片。和 asar 补丁无关，换哪个 Go 模型都会中。

根因：Codex 的 `view_image` 把截图作为**内容数组**回填：

```json
{"type":"function_call_output","call_id":"call_x","output":[
  {"type":"input_image","image_url":"data:image/png;base64,...","detail":"high"}]}
```

这是新版 Responses 的写法；OpenCode Zen/Go 网关的校验器只接受
`function_call_output.output` 为**字符串**，请求在模型运行前就被 400 拒绝。
`input/N` 的 N 正好是会话 rollout 里该条 `function_call_output` 的索引，
可直接对上：

```bash
python3 - "$HOME/.codex-deepseek/sessions/.../rollout-*.jsonl" <<'PY'
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
items = [r['payload'] for r in rows if r.get('type') == 'response_item']
print([(i, p['type'], type(p.get('output')).__name__) for i, p in enumerate(items)])
PY
```

修法：`proxy/toolfix.py::_normalize_function_call_outputs`，在
`pipeline.py` 里只对 zen/go 路由调用：

1. 数组里的文本部分合并成字符串；
2. `input_image` 原样挪到紧随其后的一条 `user` 消息（`input_image` 内容），
   网关实测接受，模型仍然看得到图；
3. 字符串输出完全不动，官方 GPT 路由不受影响。

复现/验收：向本地 relay 发一条 `output` 为数组的最小请求，应返回 200，并在
`relay.err.log` 看到
`moved non-string tool output (view_image) into a user image message for zen/go`。

### 42. 模型说「网页搜索工具不可用」：假 `web_search` 漏给客户端（2026-12-10，1.1.11.108）

症状：模型回复「这个环境里网页搜索工具不可用，我改用命令行直接查 GitHub」。
会话 rollout 里能看到连续的：

```json
{"type":"function_call","name":"web_search","arguments":"{\"query\":\"...\"}"}
{"type":"function_call_output","output":"unsupported call: web_search"}
```

根因不是模型不会搜，也不是网络问题：

1. relay 给没有原生搜索的 Go 模型注入了合成的 `web_search` **函数**
   （`_inject_synthetic_web_search`）；
2. Codex 客户端只执行自己注册过的工具，没有 `web_search` 执行器；
3. relay 的边车只处理**非流式 JSON**（`pipeline.py` 里 `application/json`
   分支），而桌面端默认 `stream=true`，调用直接漏到客户端 → `unsupported call`；
4. 模型据此判断搜索不可用，改用 `exec_command` + `curl`。

判断方法：relay 日志里同时出现
`injected synthetic web_search ...` 和 `sidecar check ... stream=True`，但
**没有** `sidecar web_search detected`，就是这条路径。

修法（1.1.11.108）：

- `_inject_synthetic_web_search` 对流式请求直接返回 `False`，不再注入；
  非流式保留（那条路径的边车仍有效）；
- 主动预搜不再依赖合成工具是否存在，改为看用户文本的联网意图：
  `_looks_like_web_search`（强信号：搜索/新闻/天气/GitHub/开源/官网…；
  弱信号：查一下/项目/怎么搞…，两个以上且没有本地代码词才触发）；
- `web_search_query_from_user_text` 从 Codex 的附件前言里取
  `## My request:` 之后的真实问题，避免拿「# Files mentioned by the user」去搜；
- 搜索结果加 5 分钟内存缓存，Agent 一轮多次工具调用不会重复打 Exa；
- 搜不到时提示用 `exec_command` 的 `curl` 或 browser，不再提不存在的工具。

验收：直接向本机 relay 发一条 `stream=true`、`tools=[]` 的请求：

```bash
# 日志应出现 wants_search=True + proactive REAL search injected，
# 且不应出现 injected synthetic web_search
```

实测同一句「查一下这个模拟人唱歌的项目是什么啊，怎么搞」返回 DiffSinger /
so-vits-svc 的真实结果，模型直接给出完整回答，没有 `unsupported call`。

### 43. 切换模型后 `input/N/arguments: must be string`（2026-12-10，1.1.11.109）

症状：长对话里把模型切成 SubQ / 其他 Go 模型，整轮直接失败：

```text
Validation failed: input/200/arguments: must be string
```

重发同一句、换措辞都没用，因为失败的是**回放的历史**。

根因：Responses 协议要求 `function_call.arguments` 是 **JSON 字符串**。
Codex 的历史里可能存着对象形态（前一个模型或桥接适配器直接返回了解析后的
JSON，Codex 原样落盘）。切模型后历史整段重放，Go/Zen 校验器看到对象就拒绝。

判断方法：报错路径是 `input/<大下标>/arguments`（不是 `tools/...`），且只在
切换模型后的长会话出现；短会话/新会话正常。

修法（`toolfix.py`）：

- `_coerce_arguments_to_string`：`dict`/`list` → `json.dumps`，
  `None`/数字/布尔 → `"{}"`；
- `_normalize_fc_args_history` 先做这层类型归一，再做原有的坏 JSON 修复，
  日志会打印 `coerced non-string arguments at input/<i> (<type>)`；
- 字符串历史保持原样，函数幂等。

验收（本机直发 relay）：

```bash
# input 里塞一条 {"type":"function_call","arguments":{"cmd":"ls"},...}
# 修复前：400 Validation failed: input/1/arguments: must be string
# 修复后：200，日志出现 coerced non-string arguments at input/1 (dict)
```

### 44. 目标续跑后 `input/N: must have required property 'call_id'`（2026-12-10，1.1.11.110）

症状：长任务里回复「继续」/目标续跑时整轮失败：

```text
Validation failed: input/2044: must have required property 'call_id'
```

重发无效，因为失败的是回放历史。

根因：Codex 的「目标」机制往历史里写内部 agent 输出项：

```json
{"type":"function_call_output","name":"goal_objective",
 "namespace":"agent","output":"做完你的任务再停下来"}
```

它不是真实工具调用，所以没有 `call_id`；而 Responses 协议要求
`function_call_output.call_id` 必填，Go/Zen 校验器直接拒绝整个请求。

判断方法：报错路径是 `input/<大下标>: must have required property 'call_id'`，
且只在长会话/目标续跑时出现；rollout 里能搜到 `"name": "goal_objective"`
且该行没有 `call_id`。

修法（`toolfix.py`）：

- `_drop_call_idless_tool_items`：对
  `function_call(_output)` / `custom_tool_call(_output)` /
  `local_shell_call` / `computer_call`，只要 `call_id` 不是非空字符串，就从
  上游请求里删掉；
- 本地 Codex 会话记录不动，UI 历史不受影响；
- 日志：`dropped function_call_output at input/<i> without call_id (name=...)`；
- `mcp_call` 不处理（它用 `id` 而不是 `call_id`）。

验收（本机直发 relay）：input 里塞一条无 `call_id` 的 `function_call_output`，
修复前 400 `input/1: must have required property 'call_id'`，修复后 200。

### 45. `Missing function_call_output for call_id ...`（2026-12-11，1.1.11.111）

症状：长会话里切模型后整轮失败：

```text
Missing function_call_output for call_id 'call_96786e9a7a6149d684c2d8cb'.
```

反方向也可能出现：

```text
No matching function call for call_id 'call_xxx'.
```

根因：用户中途点「停止」时，assistant 已经发出 `function_call`，但工具没执行，
历史里没有对应的 `function_call_output`。切模型后整段历史重放，Go/Zen 要求
每个调用必须有配对输出；历史裁剪也可能留下孤立输出。

判断方法：报错带 `call_id`；rollout 里能搜到该 `call_id` 只有 function_call、
没有 function_call_output（或反过来）。与当前句子无关，重发无效。

修法（`toolfix.py::_pair_orphan_tool_calls`）：

- 没有输出的 `function_call` / `custom_tool_call` / `local_shell_call` /
  `computer_call`，紧跟着补
  `{"type":"<x>_output","call_id":...,"output":"Tool call was interrupted before producing output."}`；
- 没有对应调用的孤立输出删除；
- 只改上游请求，本地会话不动；
- 日志：`added missing function_call_output after input/<i>` /
  `dropped orphan function_call_output at input/<i>`。

验收：分别构造「只有 call」「只有 output」两条请求直发 relay；修复前分别报
`Missing function_call_output` / `No matching function call`，修复后均 200。

### 46. 重复 `call_id` 让配对修复失效（2026-12-11，1.1.11.112）

症状：1.1.11.111 已能给孤立调用补输出，但某个长线程仍稳定报：

```text
Missing function_call_output for call_id 'call_96786e9a7a6149d684c2d8cb'.
```

而且 relay 日志里**没有** `added missing function_call_output`。

根因：线程 fork / 历史重放把同一个 `call_id` 的 `function_call` 放进了请求
两次，输出只有一份。`_pair_orphan_tool_calls` 用集合判断"这个 id 有没有输出"，
看到一份就认为全部配好；上游按出现次数逐条配对，第二条就报缺输出。

判断方法：错误里的 `call_id` 在 relay 日志中找不到 `added missing`；抓最终
请求体（`RELAY_DUMP_LAST_REQUEST=1` → `~/.local/share/agent-relay/last-request.json`）
后统计该 id 出现次数，调用数 > 输出数。

修法：`_pair_orphan_tool_calls` 先按 `(type, call_id)` 去重（保留第一份），
再做补占位/删孤立；日志 `dropped duplicate function_call at input/<i>`。

验收：构造两条同 `call_id` 调用 + 一份输出，修复后 200 且日志出现
`dropped duplicate function_call`。诊断完记得删掉 env 里的
`RELAY_DUMP_LAST_REQUEST=1`。

### 47. 合成图片消息拆散并行工具输出组（2026-12-11，1.1.11.113）

症状：`Missing function_call_output for call_id ...` 持续出现，但 relay 日志里
既没有 `added missing function_call_output`，也没有 `dropped duplicate`——调用和
输出都在、数量也对。

根因：并行 `view_image` 的历史是「N 个调用 → N 份输出」。Go 网关要求工具输出是
字符串，relay 会把图片挪进合成用户消息，但**每转一条就插一条**，把连续的输出组
截断：

```text
call A,B,C → out A → [图片消息] → out B → [图片消息] → out C → ...
```

网关按「连续输出组」配对，插进来的消息让 out B/out C 变成孤儿。

判断方法：抓最终请求体（`RELAY_DUMP_LAST_REQUEST=1`），看 `function_call` 与
`function_call_output` 是否被 `message` 隔开。

修法：图片缓存到整组输出结束后再 flush 成一条消息；只有遇到非输出条目才提前
flush。实测三种形状直发上游：无插入 200；中间插入消息 400；消息放整组之后 200。

验收：三调用 + 三份图片输出，修复后 200，落盘形状为 `call x3 → output x3 → message`。

### 48. 副本自升级成官方原版后，配置「假同步」并以版本不符失败（2026-12-12，1.1.11.116）

症状：配置日志中间写着「ChatGPT-Patched.app 已同步至 26.1201.41126」，最后却报：

```text
[失败] 配置结束但 Codex 副本未同步（官方 26.1201.41126 / 副本 26.1209.22210）
[失败] 退出码 1 ❌
```

排查三步：

1. 看副本真实身份：`PlistBuddy -c 'Print :CFBundleIdentifier' ~/Applications/ChatGPT-Patched.app/Contents/Info.plist`。
   若变成 `com.openai.codex`、`Contents/MacOS` 里没有 `ChatGPT.bin`，说明副本已被
   Sparkle 换成了官方原版（版本可能比官方源还新）。
2. 看 Sparkle 痕迹：`~/Library/Caches/com.steve233.codex-patched/org.sparkle-project.Sparkle/PersistentDownloads`
   的 mtime、`defaults read com.steve233.codex-patched` 里的 `SUAutomaticallyUpdate=1`。
3. 看 `patch.log`：若只有 `auto-update: up to date ... no action`，说明旧
   `is_patched()` 命中了官方 asar 自带的 `providerScopedModelList` 标记，把官方原版
   误判成已打补丁。

根因与修法：

- appcast 地址不只在 `app.asar`，还在 `codex-cli/CodexCLI.app/Contents/MacOS/codex`
  里；两处都要等长替换成 `https://invalidx.invalid.invalid/...`；
- Info.plist 的 `SUEnableAutomaticChecks=false` 会被用户级 defaults 覆盖，必须
  重建后 `defaults write` 关闭 `SUAutomaticallyUpdate` 等四项并清空更新缓存；
- `is_patched()` 必须先校验 bundle id 与 `ChatGPT.bin`，再看 asar 特征；
- 安装器要读副本自己的 Info.plist 核对版本与 bundle id，不能只看
  `~/.codex/picker-patch/patch-state.json`。

修复动作：改完 `patch.sh` 后把 `PATCH_REVISION` 加一，直接跑
`bash Resources/codex/patch/patch.sh --auto-update` 重建；确认
`--status` 显示 `(patched)`、版本与官方一致、feed 命中数 0/0、签名验证通过。

### 49. 改 CodexCLI 二进制导致「无法加载组织设置」（2026-12-12，1.1.11.117）

症状：打开副本弹出「无法加载组织设置 / 应用已暂停，等待安全加载组织设置后才能恢复 /
网络连接、代理或防火墙可能导致无法访问」，点重试无效，但网络其实通。

排查：

1. `find ~/Library/Logs/DiagnosticReports -name 'codex-*.ips' -newermt '-10 minutes'`；
   若 `termination.namespace = CODESIGNING`、signal 是 `SIGKILL (Code Signature Invalid)`，
   说明 codex 子进程的签名被改坏了，不是网络问题。
2. 桌面日志（`~/Library/Logs/com.openai.codex/YYYY/MM/DD/codex-desktop-*.log`）里会有
   `Desktop startup policy read failed ... phase=policy-read reason=protocol`。
3. `codesign --verify --strict ~/Applications/ChatGPT-Patched.app/Contents/Resources/codex-cli/CodexCLI.app`
   会报 `invalid signature (code or signature have been modified)`，而外层
   `codesign --verify --deep --strict` 仍然通过 —— `--deep` 不覆盖 Resources 下的嵌套 app。

根因：为了堵 Sparkle，把 appcast 地址在 `CodexCLI.app/Contents/MacOS/codex` 里原地 dd
掉了。该二进制仍是 OpenAI 签名，页面哈希对不上，内核在首次执行到被改页时直接 SIGKILL。

修法：**不要改 CodexCLI 二进制**；Sparkle 收口只做 app.asar + Info.plist
（SUFeedURL 指向无效域名、三个开关 false）+ 用户 defaults + 清更新缓存。换入前单独
`codesign --verify --strict` 验 `Resources/codex-cli/CodexCLI.app`，不合法就丢暂存目录。

验收：嵌套 CLI 验签通过、启动后无新的 CODESIGNING 崩溃报告、桌面日志不再出现
`startup policy read failed`、codex 子进程存活。

### 50. 26.1201 不挂 VPN 时内嵌浏览器/CUA 消失，挂 VPN 才恢复（2026-12-15，1.1.11.126）

症状：不连 VPN 启动 `ChatGPT-Patched` 时，模型说“没有内嵌浏览器”，会话里
只有 `mcp__node_repl`、没有 `mcp__cua_repl`；右侧即使能打开内置浏览器，
加号菜单里也找不到“浏览器”和“电脑”插件。挂 VPN 重开后恢复。

根因：26.1201 把界面迁到 `Contents/Resources/webview.asar`，并把以下远程
Statsig 门接进了浏览器/CUA 功能上报：

- `410262010`：`browser_use`（in-app browser）
- `410065390`：`browser_use_external`
- `1506311413`：`computer_use`
- `1892382740`：`browserUseTinysky`

API-key 副本离线且没有 Statsig 评估缓存时，这些门取不到值；同时前端又有
Statsig loading / `statsig-disabled` 阻塞，导致 `electron-desktop-features-changed`
根本发不到主进程，主进程不启动 `cua_repl`。这不是 DeepSeek 不会用工具，
也不是 CUAService bootstrap 或 TCC 问题。

修法（1.1.11.126，补丁代际 `20261215.4`）：

- 在 `patch.sh` 的 `WEBVIEW_OFFLINE_FALLBACK_PATCHES` 中把上述四个门都指向
  已有离线回退的侧边栏主门 `3085093835`：
  `T=(0,d.Zj)("410262010") → T=d.Zj("3085093835")`、`E=(0,u.Zj)("410065390") → E=u.Zj("3085093835")`、
  `b=(0,h.Zj)("1506311413") → b=h.Zj("3085093835")`、
  `ee=(0,eE.Zj)("1892382740") → ee=(0,eE.Zj)("3085093835")`；
- 同步移除三处 loading 阻塞（`d||ef.isLoading → 0||ef.isLoading`、
  `r||n?"loading" → n?"loading"`、`ej.isLoading||"loading"===H||... → 保留 !1 分支的等价写法`），
  让离线也能完成首轮功能上报；
- 在线 Statsig 明确评估为 `false` 时仍按线上值关闭，只在“没有识别到评估”时启用。

验收：先看 `patch-state.json` 的 `patchRevision` 已是 `20261215.4` 或更高；再看
最新 `~/Library/Logs/com.openai.codex/YYYY/MM/DD/codex-desktop-*.log` 应出现：

```text
bundled_plugins_reconcile_started
browser_use_availability_resolved available=true
browser_use_runtime_paths_selected
mcp_server_startup_status_updated server=cua_repl status=ready
```

不挂 VPN、`curl chatgpt.com` 超时的情况下，用 CUA 的 `cua.getState()` 仍应看到
`ChatGPT in-app browser`，并可新建标签；加号菜单应显示“浏览器”和“电脑”。
若日志没有 `cua_repl status=ready`，先查是否仍是旧 `patchRevision`，不要用继续挂 VPN
掩盖问题。

### 51. 26.1201 离线启动回退旧界面、音乐律动消失（2026-12-15，1.1.11.122–125）

症状：断网启动副本时显示旧版宽侧边栏（`legacy`），或刚打开是新版、切出去
一会儿再回来又变回旧版；聊天窗口左侧导航点不随系统音乐跳动。启动还可能
卡约 35 秒才出现首屏。

根因：

1. 新版侧边栏主门是 `3085093835`，离线没有评估时为 `false`；`d1ji` 因此返回 `legacy`。
2. `OMIV` 的 `onMount` 和后台 `values_updated` 回调都直接读取并写入
   `getFeatureGate(n).value`，会覆盖 helper `_` 的离线回退，造成“先新后旧”。
3. 音乐律动还依赖 `toys:{statsig:["1485025891"]}`；离线没有评估时 toys 能力被禁用。
4. `CodexStatsigProvider` 离线等待 `StatsigClient.initializeAsync()` 网络超时，
   本机实测阻塞约 35 秒。

修法：

- `_` 的离线回退改为：识别到明确评估时返回原值；未识别时为
  `3085093835 == t`（只有主门默认开启）。让 `onMount`、`values_updated`
  也都走 `_`，不要把原始 `false` 回写；
- toys 门 `1485025891` 改接 `3085093835`，复用同一离线回退；
- API-key 启动路径先渲染首屏，Statsig 后台初始化；同时移除站点接口/Statsig
  loading 对功能上报的阻塞。

验证：不挂 VPN 连续启动、切到别的 App 再切回，侧边栏仍保持新版 rail；
开启 `toys-audio-visualizer-enabled` 后播放音乐仍有律动；`patch-state.json`
的补丁代际应达到包含这些修复的版本（最新 `20261215.5`）。

### 52. 26.1201 加号/@ 里“浏览器标签页引用（Tabs）”仍只在 VPN 下出现（2026-12-15，1.1.11.127）

症状：1.1.11.126 后浏览器/CUA 本身已离线可用，加号里的“浏览器”“电脑”/
插件也在；打开右侧内置浏览器和某个网页后，点加号或 `@` 搜索，本应出现
可引用的已打开标签页（界面标题 `Tabs` / `composer.atMentionList.browserTabs`），
但离线只看到文件和聊天，挂 VPN 才出现。

根因：这是**第五个独立门**，不在 §50 的四个浏览器/CUA 门里。26.1201 中
`twiV` 导出 `twiV._ = "2521882900"`，`Lmwk`（@ mention 的 browser-tabs 列表）
和 `oEH2`（候选查询 query family）都通过 Statsig `JW` 检查它；离线没有
`2521882900` 的评估，候选查询直接 `enabled:false`，标签页引用 section 不渲染。
同一个组件里的 `1833686164` / `3335252006` 是另一条 `add-browser-tabs` 菜单路径，
不要把它们当成内嵌标签页引用的实际卡点。

修法（1.1.11.127，补丁代际 `20261215.5`）：

- 在 `webview.asar` 将唯一的 `"2521882900"` 等长替换为 `"3085093835"`，
  让候选查询与 section 都复用已经做过离线回退的主门；
- `test-patch-guards.sh` 的 26.1201 fixture 加入 `twiV` 的 gate 导出与断言，
  并确认旧 id 不再出现；
- 在线主门明确为 `false` 时仍关闭，离线未识别时启用标签页引用。

验收：重新配置后 `~/.codex/picker-patch/patch-state.json` 的
`patchRevision == "20261215.5"`；不挂 VPN，打开一个有网页的内置浏览器标签，
点加号（或 `@`）搜索时出现 `Tabs` 分组/已打开标签候选，点击能插入引用；
用 CUA `cua.getState()` 确认当前会话有 `ChatGPT in-app browser` 的 tab。

### 53. 26.1201 离线功能排查速查（2026-12-16）

遇到“联网/VPN 正常、断网就少功能”时按这个顺序查，不要先重装或改 VPN：

1. `cat ~/.codex/picker-patch/patch-state.json`：`sourceVersion` 是否对应当前
   `~/Applications/ChatGPT.app`，`patchRevision` 是否是最新；旧代际必须重建。
2. `~/.codex/picker-patch/patch.log`：确认没有 `ABORTED`、`integrit`、`re-signed`
   失败；最新 app 日志搜 `browser_use_availability_resolved` 与
   `mcp_server_startup_status_updated`。
3. 确认 `webview.asar` 是当前 UI 真源（不是旧的 `app.asar`），且补丁代际支持当前
   Codex 版本；26.1201 走 `WEBVIEW_OFFLINE_FALLBACK_PATCHES`，26.1215+ 走结构化的
   `MODERN_HELPER_RE`/`MODERN_ONMOUNT_RE`/`MODERN_VALUES_RE` + sentinel `x`。
4. 看目标功能实际使用的 Statsig 常量：主侧边栏 `3085093835`、浏览器/CUA
   `410262010/410065390/1506311413/1892382740`、标签页引用 `2521882900`、
   音乐律动 `1485025891`。漏一个独立门，就会出现“功能大半好了、某入口仍要 VPN”。
5. 用 CUA 验证真界面：`cua.getState()` 只证明 browser host 在，仍要打开加号/
   `@` 看 Tabs 是否出现；再点进候选确认不是仅有菜单占位。
6. 修复后把补丁代际递增、跑 `./build.sh --test`，发新版小组件并让用户
   “退出副本 → 配置 → 重开”；不要凭旧进程热改 asar。

### 54. 26.1215/26.1218 压缩名再漂移 + LibreSSL 自签证书失败（2026-12-24，1.1.11.128）

症状：另一台新电脑升级到官方 `26.1218.42203` 后配置，日志在
`webview.asar i18n/integrity refresh failed` 中止，随后自检报「副本存在但补丁未完成」；
前面还有 `openssl 生成证书失败，将回退到 ad-hoc 签名`。Key、代理和 48 个模型都正常。

根因（两处独立问题）：

- 26.1215/26.1218 再次改变 webview 压缩变量名：Statsig helper/recognizer 分别从
  26.1201 的 `_ / E` 变成 `f / C`，再变成 `E / h`（模块 `OMIV` -> `zEAl`），
  onMount / `values_updated` 的变量也随之变化。旧补丁按固定单字母硬编码，出现
  部分门命中（`2521882900`、`r||n?"loading"`）而新浏览器门全不命中；严格全匹配
  断言失败，脚本按设计清掉 staging，留下未打补丁的官方原版。
- 26.1218 的浏览器完成标记解析也变为
  `a?.phase==="commentary"&&i._(e,t)?...`，旧的 ternary 正则无法命中。
- 新机没有 Homebrew OpenSSL 时 `/usr/bin/openssl` 是 LibreSSL 3.3.6；它支持
  `req -addext`，但不支持原先的 `req -extfile`。旧脚本因此证书生成失败，随后
  ad-hoc 回退又没有带 `ent2.plist`。
- app.asar 的 CUA 配置在 26.1218 里参数顺序换成 `nodePath:h,nodeReplPath:f`；
  旧脚本写死 `args:[t+"/w.cjs",h],command:f`，会把两个变量对调。现在从作用域
  自动捕获 `codexHome` / `nodePath` / `nodeReplPath`，26.1218 应落成
  `args:[t+"/w.cjs",f],command:h`。

修法（1.1.11.128，补丁代际 `20261224.1`）：

- 去掉 webview 固定字母假设，按结构正则捕获 helper/recognizer/onMount/
  `values_updated` 的当前变量名；26.1215+ 把浏览器/CUA、标签页、toys 门改到
  本地 sentinel `x`，并去掉 `y||el.isLoading` 与 `r||n?"loading"` 两类阻塞。
  该 sentinel 的语义是离线/在线都保持这些已启用的功能，不再跟随原 Statsig 门的值。
- 浏览器完成标记同时兼容 26.1201 ternary、26.1215 无 `(0,)` ternary、26.1218
  `&&` 三种解析形态。
- `30-signing.sh` 用重复 `-addext` 生成证书扩展（LibreSSL 3.3.6 与 OpenSSL 4.1.1
  均实测通过）；PKCS#12 先 `-legacy`、失败回落普通导出。ad-hoc 兜底签名也带
  `ent2.plist`，避免丢 application-groups / automation 等权限。
- 实测：`./build.sh --test` 全绿；在隔离 HOME 用官方 `26.1218.42203` 做完整
  `build_patched`，`webview.asar` 15,052 个文件 integrity 刷新，app.asar 重新签名，
  外层与嵌套 `CodexCLI.app` 验签均通过，marker 为
  `{"sourceVersion":"26.1218.42203","patchRevision":"20261224.1"}`。

验收：新机更新小组件到 `1.1.11.128` 后点一次「配置」；日志应完成
`webview.asar ... size unchanged`、`asar integrity refreshed`、`re-signed`、
`codesign verify passed`、`marker written: 26.1218.42203`，输出 48 个模型并
最终自检全通过（不再把未打补丁的官方原版当成成功副本）。
