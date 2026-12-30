# OpenCode Go 套餐小组件

> 把 OpenCode Go 的额度、花费和全模型配额表，钉在 macOS 桌面和 iPhone 主屏上的原生小组件。

<p align="center">
  <a href="https://github.com/Steve233333/OpenCodeGoWidget/releases/latest">
    <img src="https://img.shields.io/github/v/release/Steve233333/OpenCodeGoWidget?label=最新版本&color=0A84FF" alt="release">
  </a>
  <img src="https://img.shields.io/badge/macOS-14.0+-black" alt="macOS 14+">
  <img src="https://img.shields.io/badge/SwiftUI-Charts%20%2B%20WidgetKit-0A84FF" alt="SwiftUI Charts WidgetKit">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT">
  <img src="https://img.shields.io/github/downloads/Steve233333/OpenCodeGoWidget/total?label=下载" alt="downloads">
</p>

<p align="center">
  <a href="https://github.com/Steve233333/OpenCodeGoWidget/releases/latest/download/OpenCodeGoWidget-1.1.11.129.dmg">
    <img src="https://img.shields.io/badge/下载-DMG%20安装包-0A84FF?style=for-the-badge&logo=apple&logoColor=white" alt="DMG">
  </a>
  &nbsp;
  <a href="https://github.com/Steve233333/OpenCodeGoWidget/releases/latest/download/OpenCodeGoWidget-1.1.11.129.zip">
    <img src="https://img.shields.io/badge/下载-ZIP%20免安装-34C759?style=for-the-badge&logo=apple&logoColor=white" alt="ZIP">
  </a>
</p>

<p align="center">
  <b>下载 → 拖入「应用程序」→ 浏览器登录自动配好 → 添加小组件</b><br/>
  <sub>Apple Silicon / Intel · 无需 Homebrew · 数据只存本机</sub>
</p>

---

## 为什么值得装

OpenCode Go 的额度分散在官网多个页面：5 小时、周、月要分别看；模型费用要进 Usage 页翻；每个模型的配额倍率更是藏在文档表里。这个工具把它们压进一块桌面小组件和一个固定尺寸的仪表盘里。

- **一眼看全局**：5 小时 / 周 / 月三档额度、剩余重置时间、近 7 天花费，小组件里直接看。
- **费用不再靠猜**：主 App 展示本月按日按模型堆叠柱状图、今日模型占比，数据来自 workspace 真实用量。
- **全模型配额表**：从官方文档同步 Go 模型配额，用 1x / 10x / 25x / 50x / 100x / 250x 相对刻度展示 5h、周、月三段请求量。
- **用量刷新有兜底**：官网某个用量接口改参数（比如 2026-10-15 的 `bucket=hour` 必 500）不会让整轮刷新停摆，金额和柱状图照常更新。
- **Key 列表只认当前官网状态**：服务账户换组、Key 被吊销或控制台登录过期时会立即撤下旧 Key；失效登录明确提示重登，不再把“临时”等旧缓存当成可用 Key。
- **模型目录自愈**：官网临时漏列不会立刻让模型消失；连续缺席满 12 小时才移除，目录文件被覆盖为空或损坏时会从 last-known-good 基线恢复。
- **配置不假成功**：安装器先落盘新 Key 再切换代理；旧服务会被精确退场，端口监听者必须确认是 agent-relay；Key 401/403 会让配置返回失败。
- **默认模型统一**：新配置默认使用 DeepSeek V4.1 Flash (Go) + Max，对话、记忆提取与记忆合并保持同一模型。
- **常驻不折腾**：原生 WidgetKit 小组件，点击图表进主 App，支持开机自启。

## 预览

| 桌面小组件 | 主仪表盘 | 全模型配额图 | 设置与导入 |
|---|---|---|---|
| <img src="docs/images/widget.png?v=20260831" width="300" alt="小组件：额度、近 7 天花费"> | <img src="docs/images/app.png?v=20260831" width="300" alt="主 App：本月花费堆叠图"> | <img src="docs/images/quota.png?v=20260831" width="300" alt="Go 全模型配额图"> | <img src="docs/images/settings.png?v=20260831" width="300" alt="设置：API Key 与 HAR 导入"> |

截图数据示例：本月 `$9.15 USD`、今日 `$0.10 USD`、5 小时 `5%`、周 `8%`、月 `25%`。

## 快速开始

### 安装

**DMG 推荐**：下载后打开，把 `OpenCodeGoWidget.app` 拖入「应用程序」。磁盘文件名用 ASCII 是为了让 WidgetKit 稳定识别；Finder、Dock 和界面里仍显示「OpenCode 小组件」。

**ZIP 免安装**：解压后直接运行。

### 配置（推荐：浏览器登录自动获取）

1. 打开应用，点右上角齿轮。
2. 点「浏览器登录自动获取」，在弹窗里登录 `opencode.ai`（推荐 GitHub 登录）：
   - 自动保存 workspace 与 Cookie —— 费用柱状图直接有数据，不用再导 HAR；
   - 自动拉取官方密钥页，把完整 Go Key 回填到 Keychain 和两个设置栏，点「使用此 Key」即完成替换。
3. DeepSeek Key（可选）：官方平台只在创建时展示一次，去 DeepSeek 控制台创建后，回到 `Codex 一键配置` 点「剪贴板填入」即可。
4. 桌面右键 → 编辑小组件 → 搜索「OpenCode Go」→ 添加中尺寸。

手动配置仍可用：粘贴 `sk-...`、粘贴 `https://opencode.ai/workspace/wrk_.../usage` 全链接、或在浏览器导出 HAR 后点「选择 HAR 文件」自动提取。所有密钥都可以在设置页里显示明文、替换或单独清除。

API Key 存在 macOS Keychain，workspace 凭据存在 App Group 本地存储，不上传到任何第三方。

## 核心功能

### 桌面小组件

- 5 小时 / 周 / 月额度进度和重置倒计时。
- 近 7 天按日堆叠花费，日期轴清晰。
- 点击图表进入主 App；点击刷新按钮立即更新。

### 主仪表盘

- 本月完整月份的按日按模型堆叠柱状图，空日不塌陷。
- 模型图例统一配色，今日模型占比单独展示。
- 固定 `620×860` 窗口，信息密度高但不乱。

### Go 配额图

- 实时同步 `opencode.ai` 官方 Go 配额文档。
- 同一行内展示 5h、周、月三段请求数，右侧给出具体数值。
- 使用相对倍率刻度，方便比较模型配额量级；限时免费模型单独标注。

### 设置与安全

- API Key 存 Keychain；workspace 凭据存 App Group。
- **密钥可管理**：显示明文、输入新值替换、单独清除（额度 Key、workspace 凭据、Codex Go/DeepSeek Key 均有独立清除入口，清除前弹确认）。
- **内嵌浏览器登录**：登录 `opencode.ai` 后自动获取 Go Key、workspace 与 Cookie，不用手填；登录凭据只存本机，可一键清除。
- HAR 导入自动解析裸 workspace ID 和认证 Cookie，不需要手动复制。
- 开机自启可开关，也可在系统设置的登录项里管理。

## 下载直链

- DMG：<https://github.com/Steve233333/OpenCodeGoWidget/releases/latest/download/OpenCodeGoWidget-1.1.11.129.dmg>
- ZIP：<https://github.com/Steve233333/OpenCodeGoWidget/releases/latest/download/OpenCodeGoWidget-1.1.11.129.zip>
- 历史版本：<https://github.com/Steve233333/OpenCodeGoWidget/releases>

首次打开如果提示「未验证开发者」，右键应用选「打开」即可。

## iOS 源码版

仓库包含独立 iOS 原生 App + Widget Extension，最低 iOS 18.0。iOS 版只需在 App 内登录 OpenCode 账号，不要求 Go API Key，支持主屏小/中号、锁屏组件、30 天历史、按 Key、按模型与配额表。

个人设备使用 Xcode Personal Team 自动签名，免费账号通常需每 7 天重新构建安装。生成和安装步骤见 [iOS/README.md](iOS/README.md)。

## 更新日志

> 完整历史见 [CHANGELOG.md](CHANGELOG.md)。下面列出较新的版本。

### v1.1.11.128 — 适配 Codex 26.1215–26.1218 与新机 LibreSSL 证书

26.1215/26.1218 改了 `webview.asar` 压缩变量与浏览器完成标记结构，旧固定名补丁
会中途 ABORT。现在按结构匹配 Statsig helper/onMount/values_updated，并覆盖
`26.1218` 的浏览器/CUA、标签页引用、音乐律动和功能上报 loading 门。另修复
LibreSSL 下证书 `-extfile` 不兼容（改用 `-addext`），ad-hoc 回退保留 entitlements。
补丁代际 `20261224.1`。

版本 **1.1.11.128 (1111128)**。

### v1.1.11.127 — 修复浏览器标签页引用入口离线消失

把标签页建议单独依赖的 Statsig 门 `2521882900` 同样接到已有离线回退的侧边栏
主门，不挂 VPN 时加号/搜索里的已打开标签页（Tabs）也会出现并可引用；
线上明确关闭时仍生效。补丁代际 `20261215.5`。

版本 **1.1.11.127 (111127)**。

### v1.1.11.126 — 修复不带 VPN 时内嵌浏览器与 CUA 工具消失

把 Codex 26.1201 的浏览器/CUA rollout gate 接到已做离线回退的侧边栏主门，
并去掉 Statsig loading 对桌面功能上报的阻塞；不挂 VPN 启动时主进程也会
收到浏览器可用并启动 `cua_repl`，加号里的“浏览器”“电脑”插件入口随之恢复。
补丁代际 `20261215.4`；独立的标签页引用门由 `1.1.11.127` 补齐。

版本 **1.1.11.126 (111126)**。

### v1.1.11.125 — 修复新版侧边栏刷新后回退旧界面

Statsig 后台刷新完成后的 `values_updated` 回调还有一处直接写原始 gate 值，
现在也统一走离线回退，避免先显示新界面、过一会儿又变回 `legacy`。
补丁代际 `20261215.3`。

版本 **1.1.11.125 (111125)**。

### v1.1.11.124 — 剔除上游不接受的 trace_id

Codex 有时会把追踪用 `trace_id` 带进 Responses 请求；真实 Go 网关会把它当成
不支持的参数并在长会话重试时返回 400。relay 现在在发送前移除顶层和
`client_metadata` 里的 `trace_id`/`traceId`，不碰模型输入、工具参数和历史。

版本 **1.1.11.124 (111124)**。

### v1.1.11.123 — 修复离线仍回退旧侧边栏与音乐律动条消失

补齐 `OMIV` 的 `onMount` 回退，断网启动也能保留新版侧边栏；音频律动条
所需的 `toys` 能力门复用侧边栏回退门，已开启 `toys-audio-visualizer-enabled`
的机器在离线时也会恢复导航点随系统音频跳动。

版本 **1.1.11.123 (111123)**。

### v1.1.11.122 — 离线保留新版侧边栏并消除 35 秒启动阻塞

Codex 26.1201 的新版侧边栏受 Statsig 门 `3085093835` 控制，离线缓存缺失时
会退回 legacy，同时 API Key 路径会等 Statsig 网络初始化超时才渲染。补丁让
这个门在未识别时默认启用（线上明确关闭仍生效），并把初始化放到后台、先显示
主界面。

版本 **1.1.11.122 (111122)**。

### v1.1.11.121 — 修复浏览器完成标记漏出正文

Codex 26.1201 将 `::browser-complete` 解析器移入 `webview.asar`。新版补丁
会在该文件内移除 commentary phase 门禁，并重算全部完整性哈希；普通文本不受影响。

版本 **1.1.11.121 (111121)**。

### v1.1.11.120 — 小组件恢复原排序

家族分组只用于 Codex 模型选择器。模型额度小组件恢复原来的 5 小时请求量排序，
不再跟随 Codex 的家族分组。

版本 **1.1.11.120 (111120)**。

### v1.1.11.119 — 同家族模型连续排列

Codex 选择器和模型额度列表现在都按家族分组：DeepSeek、GLM、Muse、Kimi、
MiMo、MiniMax、Qwen 等各自连续显示。家族顺序按当前最佳模型首次出现位置动态
决定，默认模型仍固定第一。

版本 **1.1.11.119 (111119)**。

### v1.1.11.118 — 长期下架模型立即退出

14 个已确认退役的 Go 模型现在通过一次性迁移立即从 Codex 选择器移除，并清掉
失效的 12 小时待剪计时。未来模型临时缺席仍受 12 小时保护。

版本 **1.1.11.118 (111118)**。

### v1.1.11.117 — 修复「无法加载组织设置」

1.1.11.116 把 appcast 地址也改进了 `Contents/Resources` 下的 CodexCLI 二进制，
但 `codesign --deep` 不会重签那里的嵌套 app，导致 codex 子进程被内核以
`SIGKILL (Code Signature Invalid)` 杀掉，桌面端读不到 startup policy，弹出
「无法加载组织设置」。现在不再碰该二进制，并在换入前单独验它的签名。

版本 **1.1.11.117 (111117)**。

### v1.1.11.116 — 修复副本自升级后「配置」误判已同步

副本被 Sparkle 自动升级成官方 26.1209 后，旧 `is_patched()` 把官方原版认成
已打补丁，配置流程跳过重建，最后版本闸门报「副本未同步」。现在身份校验改看
独立 bundle id 与 `ChatGPT.bin` 启动器；Sparkle 的 appcast 在 asar 和 CodexCLI
二进制两处都被禁用，用户级自动更新开关与更新缓存也会在重建后清掉；安装器核对
副本实际版本与 bundle id，不再只信 marker。

版本 **1.1.11.116 (111116)**。

### v1.1.11.115 — Muse Ember 进入免费区，图例按窗口显示

Muse Ember 1.1 Free 会从结构化模型接口补进配额页免费区。账期/自然月图例现在与
柱状图共用同一个日期窗口，只显示这段时间里真正用过、费用大于 0 的模型。

版本 **1.1.11.115 (111115)**。

### v1.1.11.114 — 模型发现改为以 API 为真源

`/zen/go/v1/models` 现在决定有哪些聊天模型，`console/go` 配额页只负责额度和
展示备注。decision、embedding 等非聊天类型会被过滤；接口失败或可疑缩表时禁止
剪枝。主面板图例也只显示当前窗口里真正用过的颜色模型。Muse Ember 1.1 Free
已自动进入本机 Codex 目录。

版本 **1.1.11.114 (111114)**。

### v1.1.11.113 — 修复并行图片输出被消息拆散导致的配对失败

`view_image` 的图片被挪进合成用户消息时，之前是每转一条插一条，把并行调用的
「调用组 → 输出组」从中间截断，网关认为后面的输出没有配对。现在图片统一缓存，
等整组输出结束后再合成一条消息。

版本 **1.1.11.113 (111113)**。

### v1.1.11.112 — 修复重复 `call_id` 导致的 `Missing function_call_output`

线程 fork 会把同一个 `call_id` 的调用重放两次、输出只有一份；relay 之前用
集合判断是否配对，漏掉了重复的那条。现在先按 `(type, call_id)` 去重再配对。

版本 **1.1.11.112 (111112)**。

### v1.1.11.111 — 修复 `Missing function_call_output`

中途点「停止」会留下没有结果的工具调用；切模型后历史重放，Go/Zen 要求每个
调用都有配对输出，于是整轮 400。relay 现在会给孤立调用补占位输出、把孤立
输出剔除，本地记录不动。

版本 **1.1.11.111 (111111)**。

### v1.1.11.110 — 修复 `must have required property 'call_id'`

目标续跑的长会话会重放 Codex 内部 `goal_objective` 输出项，它没有 `call_id`，
Go/Zen 校验器会整轮 400。relay 现在会把这些无 `call_id` 的工具项从上游请求
里剔除（本地记录不动），日志会标注下标和 name。

版本 **1.1.11.110 (111110)**。

### v1.1.11.109 — 修复切换模型后 `arguments: must be string`

长对话切到 SubQ 等 Go 模型时报
`Validation failed: input/N/arguments: must be string`。原因是历史里的
`function_call.arguments` 可能是 JSON 对象而不是字符串；relay 现在会统一
转成字符串再回放（`null`/数字退化成 `{}`），不再整轮 400。

版本 **1.1.11.109 (111109)**。

### v1.1.11.108 — 修复「网页搜索工具不可用」

流式请求不再给 Codex 注入它无法执行的合成 `web_search` 工具；改为识别
联网意图后由 relay 预搜，把真实结果注入上下文。搜索失败时提示用
`curl` / browser，并给结果加 5 分钟缓存，多轮工具调用不会重复搜。

版本 **1.1.11.108 (111108)**。

### v1.1.11.107 — 修复查看图片后请求 400

`view_image` 把截图作为内容数组回填，Go/Zen 网关只接受字符串，导致下一轮报
`Validation failed: input/N/output`。relay 现在把文本合并成字符串、图片挪到紧随
其后的用户消息里，模型仍能看到截图；已失败的会话点重试即可恢复。

版本 **1.1.11.107 (111107)**。

### v1.1.11.106 — 修正 Step 5「限时加量」误标为限免

官方 Step 5 当前是限时提高额度，不是免费。本版改为按是否真正不限量来区分标签：
付费 Step 5 显示「限时加量」，免费模型才显示「限免」，限区免费模型显示
「限区限免」。离线数据也同步到 Go 1,700 次 / Go Plus 5,110 次。

版本 **1.1.11.106 (111106)**。

### v1.1.11.105 — 修复 Codex 26.1201 副本离线中文

26.1201 将渲染层搬进 `webview.asar`，旧补丁找不到离线语言开关。
本版改为在 `webview.asar` 打开 `enable_i18n` 缺省值，按精确 JSON 长度解析，
并重算全部 14,503 个文件哈希、归档头和框架摘要。重建后中文界面在网络不可用时
也能保持，签名校验通过。更新后需要完全退出并重新打开副本一次。

版本 **1.1.11.105 (111105)**。

### v1.1.11.104 — 同步音乐可视化开关

Codex 26.1201 新增“会话导航竖条跟随系统播放音频”效果，但开关保存在各自
`CODEX_HOME`。本版模板与更新器会把
`toys-audio-visualizer-enabled = true` 同步到 Codex 副本，重启后生效。

版本 **1.1.11.104 (111104)**。

### v1.1.11.103 — 兼容 Codex 26.1201

官方 Codex 26.1201 移除了旧的 `useHiddenModels` 模型过滤，并改为
provider-scoped `model/list`。本版识别该原生能力后跳过已不存在的旧补丁，
同时补上零命中计数在 `pipefail` 下的退出保护。

版本 **1.1.11.103 (111103)**。

### v1.1.11.102 — 接入 SubQ Savant 1.4 Free

新增 `subq-savant-1.4-free-go`：4M 上下文、文本与图片输入、
`low/high/max` 三档推理，默认 `high`，走原生 Responses。
同批同步了 Console 新增的 GLM-5.4 与 MiniMax M4，并补齐配额表、
模型目录、推理档位和色彩回退。

版本 **1.1.11.102 (1102)**。

### v1.1.11.101 — 修复 Iceman 工具历史

Iceman Contributor Free 执行工具后，原生 Responses 历史会被转成空
assistant content。本版改为 chat-completions 桥，后续继承工具历史的请求可继续使用。

版本 **1.1.11.101 (1101)**。

### v1.1.11.100 — 标题生成固定使用主模型

Codex 的自动标题请求使用模型目录的 `isDefault`，不是当前会话选择。本版把
`config.toml` 顶层 `model` 固定为目录第一优先级，避免标题生成继续消耗 Kimi K3，
并在每次自动同步后保持这一顺序。

版本 **1.1.11.100 (1100)**。

### v1.1.11.99 — 修复 Beam Contributor 工具历史

Beam 原生 Responses 路径会把工具调用历史转成空 assistant content。本版改为
chat-completions 桥，并正确保留子智能体任务、tool_calls 和 tool 输出。

版本 **1.1.11.99 (199)**。

### v1.1.11.98 — 修复 Beam Contributor verbosity

`Beam Contributor` 现在只接受 `medium` verbosity。本版在模型目录隐藏
verbosity 选项，并在代理出站前统一改成 `medium`，旧会话也会自动被纠正。

版本 **1.1.11.98 (198)**。

### v1.1.11.97 — 免费模型转付费迁移

官网把 `Hy4 Flash Free`、`LongCat-2.5-Free`、`Beam-Free` 等条目改成付费或新 ID
后，Codex 副本里的旧名字会直接失败。本版改为解析 Console 当前的
`data-model` 表，自动迁移旧 ID 到新模型；已彻底下架的 Crouton / Space Bunny
免费项会从选择器移除，旧会话仍会通过别名继续工作。

当前真正免费的只有 `Beam Contributor`（限区）与 `Iceman Contributor Free`。

版本 **1.1.11.97 (197)**。

### v1.1.11.96 — 补齐 API Key 副本 fork 配置

修复分支在 `readPlacement()` 处因侧栏偏好尚未加载而提前返回 `not-ready` 的第二条路径。

版本 **1.1.11.96 (196)**。

### v1.1.11.95 — 修复 API Key 副本无法分支会话

`execution-config-loading` 时回退到 app-server 默认权限，不再阻断 worktree 会话分支；
补丁会同步重算完整性并重签。

版本 **1.1.11.95 (195)**。

### v1.1.11.94 — 修复旧版 Codex 副本重建

`26.1013` 等旧版没有新版 CUA、browser-complete、离线语言源码时，不再把“无需补丁”
误判成完整性失败；新增补丁代际，同官方版本也会自动重建一次到新脚本。

版本 **1.1.11.94 (194)**。

### v1.1.11.93 — 浏览器完成标记：补齐 Go 直通链路

Go Responses 直通没有 `phase` 时，浏览器完成标记也能正常渲染成卡片。

版本 **1.1.11.93 (193)**。

### v1.1.11.92 — 浏览器完成标记不再原样显示

chat 桥补 `phase:"commentary"`；旧会话重开也会重新渲染完成卡片。

版本 **1.1.11.92 (192)**。

### v1.1.11.89 — 恢复 macOS 配额倍率可读性

配额条改为“最低模型 = 1×”的相对对数刻度，并直接显示 `×N`、5 小时请求和月额度。

版本 **1.1.11.89 (129)**。

### v1.1.11.86 — Go / Go Plus 配额与真实月额度

模型配额改为同步官方 Console：Go / Go Plus 分别显示 5 小时估算请求和真实月额度，
GLM-5.3 当前为 Go `$500`、Plus `$1000`。macOS 与 iOS 同步更新。

版本 **1.1.11.86 (126)**，iOS **1.0.18 (19)**。

### v1.1.11.85 — 修复副本断网启动回退英文

把 Codex 语言包加载器的 `enable_i18n` 默认值从 `false` 改为 `true`，并继续同步
asar 完整性、框架摘要和签名。断网启动也会读取本机 `zh-CN` 语言包。

版本 **1.1.11.85 (125)**。

### v1.1.11.84 — 适配 Hy4 Flash Free

新增 `hy4-flash-free-go`：文本+图片、1,048,576 上下文、`none/high` 两档，
支持工具调用。模型目录模板、代理档位表、桌面白名单和 Widget 兜底列表已同步。

版本 **1.1.11.84 (124)**。

### v1.1.11.83 — 把内置浏览器修复固化进 app.asar

`1.1.11.82` 只修了运行时 `.mcp.json`，新版 Codex 每次启动会重新生成缓存并冲掉
wrapper。本版直接在 `app.asar` 的源配置里接入 OpenAI 签名 Node wrapper，启动后生成的
`cua_repl` 配置不会再次失效。

版本 **1.1.11.83 (123)**。

### v1.1.11.82 — 修复 26.1103 升级后副本内置浏览器失效

新版浏览器 IPC 会校验进程签名祖先。通过 OpenAI 签名的 Node wrapper 隔开自签 Electron
与 `node_repl`，保持原生鉴权开启；安装器和重建流程会自动同步这套 wrapper。

版本 **1.1.11.82 (122)**。

### v1.1.11.81 — 代理交接不再依赖固定备用端口

旧代理占用 19100 时，新代理先要在固定的 19217 自检；该端口若被其他软件占用，
就会保留旧服务并退出。现在会在 `19117–19216` 自动找空闲端口，再安全停旧、切新。

版本 **1.1.11.81 (121)**。



## 本地构建

```bash
git clone https://github.com/Steve233333/OpenCodeGoWidget.git
cd OpenCodeGoWidget
./build.sh --test   # 只跑测试门槛（约 1 分钟）：配额/密钥解析 + 用量管线 + 代理全量测试
./build.sh          # 测试门槛 + 打包安装（版本号取自 ./VERSION）
```

版本号只有一个真源：改 `./VERSION`（例如 `1.1.11.25`）即可，`CFBundleVersion` 由它推导；以前每次发版要手改 build.sh 里 4 处，已经收敛。

构建产物输出到：

```text
/Applications/OpenCodeGoWidget.app
dist/OpenCodeGoWidget-<版本>.dmg
dist/OpenCodeGoWidget-<版本>.zip
dist/OpenCodeGoWidget.app
dist/release/OpenCodeGoWidget-<版本>.dmg   # 发版用（ASCII 名）
```

依赖只需要 Xcode Command Line Tools 和 macOS 14+ SDK。脚本会优先寻找本机可用签名身份，找不到时使用 ad-hoc 签名；构建前会跑 drift 检查（仓库 vs 本机代理文件一致）和上面那套测试门槛。

## 常见问题

**小组件搜不到？**  
确认 `/Applications/OpenCodeGoWidget.app` 的磁盘文件名是 ASCII。v1.1.11.128 及以前把中文显示名直接用作包文件名，macOS 27 会误判 appex 不在宿主包内并拒绝启动。升级到 v1.1.11.129 后，运行 `killall extensionkitservice; killall chronod`，再由桌面「编辑小组件」搜索 `OpenCode` 重新添加。旧版自动更新器会把新包写回原中文路径，因此第一次迁移请手动删除旧 `OpenCode 小组件.app`，再拖入新版 `OpenCodeGoWidget.app`；后续自动更新无需重装。

**费用图一直是空？**  
说明 workspace 数据没配置成功。点「浏览器登录自动获取」登录一次即可；也可以回到设置重新粘贴 workspace 全链接，或重新选择 HAR 文件保存。

**怎么替换或删除已经保存的 Key？**  
设置页每个密钥位都有独立入口：填新值保存 = 替换；红色「清除」按钮 = 删除（有确认弹窗）。也可以点「浏览器登录自动获取」重新拉取官网密钥。

**API Key 会泄露吗？**  
不会上传到第三方。Key 只存在本机 Keychain，网络请求只发往 `opencode.ai`。

**怎么关闭开机启动？**  
应用设置里关闭「开机自动启动」，或在系统设置 → 通用 → 登录项里移除。

**为什么应用叫「OpenCode 小组件」，界面里又叫「OpenCode Go」？**  
应用包名用于桌面识别，界面和小组件标题保留产品功能名「OpenCode Go」。

## 隐私

- 本地存储：Keychain、App Group `2DC432GLL2.com.steve233.opencodego`。
- 网络请求：仅访问 `opencode.ai` 的 usage、models、docs 相关接口。
- 无遥测、无广告、无第三方统计。

## 许可

MIT License。这是社区项目，与 OpenCode 官方无关。

---

<p align="center"><sub>SwiftUI · Charts · WidgetKit · macOS 14+</sub></p>
