# 更新日志

> 每个版本都写了：改了什么、为什么改、实测数据。最新的在最上面。

### v1.1.11.129 — 修复 macOS 27 小组件搜不到、桌面磁贴消失

**现象**：主 App 正常运行、共享快照也有最新数据，但「编辑小组件」搜索
`OpenCode Go` 完全没有结果；已有桌面磁贴更新后也会消失。`pluginkit` 能看到
扩展，`chronod` 也会尝试启动它，但系统始终不显示可添加的组件。

**根因**：磁盘上的宿主包名为中文 `OpenCode 小组件.app`。macOS 27 的
ExtensionKit 在启动扩展前做“appex 是否位于宿主包内”的路径校验时，把这个路径
误判成不在宿主内：

```text
extensionkitservice: extension at [/Applications/OpenCode 小组件.app/Contents/PlugIns/OpenCodeGoWidget.appex] is not inside its containing app
RunningBoardServices: Client not authorized
ChronoCore: query failed ... Unknown extension process
```

`client not authorized` 因而与数据、App Group、刷新时间和签名完整性无关。
同一份已安装二进制只把包目录改成 ASCII 的 `OpenCodeGoWidget.app` 后，系统
小组件库立即出现小/中尺寸，扩展进程成功启动，桌面也正常显示额度和费用。

**修法**：

- 磁盘包名恢复为 ASCII `OpenCodeGoWidget.app`，DMG/ZIP 中的宿主文件名同步；
  Finder、Dock、设置页仍通过 `CFBundleDisplayName` / `CFBundleName` 显示
  「OpenCode 小组件」。
- 安装时先撤销旧中文路径的插件与 LaunchServices 登记，再移除旧副本，避免两个
  同 bundle id 的宿主并存。
- 注册后同时清掉 `extensionkitservice` 与 `chronod` 的旧解析缓存。
- 新增宿主包名回归门禁，锁定“磁盘 ASCII、显示名中文、保留旧路径迁移”。

**验证**：`codesign --verify --deep --strict` 通过；系统小组件库搜索
`OpenCode` 能看到小尺寸和中尺寸；扩展由 `chronod` 成功拉起；桌面实际渲染出
5 小时 / 周 / 月额度与更新时间。

版本 **1.1.11.129 (1111129)**。

### v1.1.11.128 — 适配 Codex 26.1215–26.1218，并修复新机自签证书生成

**现象**：新电脑安装到官方 Codex `26.1218.42203` 时，Key、模型和本地代理都正常，
但最后在 `webview.asar i18n/integrity refresh failed` 中断；脚本把一份未打补丁的
官方原版放进副本路径，自检随后报「副本已存在但补丁未完成」。日志前面还有
`openssl 生成证书失败，将回退到 ad-hoc 签名`。

**根因**：

- 26.1215 / 26.1218 连续换了 `webview.asar` 里的压缩变量名。Statsig helper/recognizer
  从旧名字变成 `f/C`、再变成 `E/h`，模块也从 `OMIV` 变成 `zEAl`；旧补丁仍按固定
  变量名找源码，出现部分命中、部分零命中（例如 `2521882900` 还在），触发严格全匹配
  断言后清理暂存副本。浏览器/CUA、标签页引用和音乐律动的离线兜底因此没写完。
- 26.1218 的浏览器完成标记解析改成
  `a?.phase==="commentary"&&i._(e,t)?...`，旧的 `? ... :void 0` 正则也不匹配。
- macOS 新机没有 Homebrew OpenSSL 时，`/usr/bin/openssl` 是 LibreSSL 3.3；它支持
  `req -addext` 但不支持脚本原来的 `req -extfile`，所以自签证书生成失败。
- 原 ad-hoc 回退签名也没带 `ent2.plist` entitlements，会导致 CUAService/应用组等
  权限不完整。

**修法**：

- `patch.sh` 改为结构正则：不再依赖 `OMIV` 里的单个字母，自动捕获
  helper、recognizer、onMount 和 `values_updated` 的当前变量名并把回退串好；
  新增 26.1215/26.1218 源码护栏与端到端完整性 fixture。
- 现代版浏览器/CUA、标签页引用和 toys 门改用离线 sentinel `x`；去除 Statsig
  loading 对功能上报和 skysight 可用性检查的阻塞。26.1201 旧代际仍沿用已验证的
  `3085093835` 主门逻辑。
- 浏览器完成标记正则同时兼容三种已见形态，不再依赖变量名。
- `30-signing.sh` 改用连续 `-addext` 生成证书扩展（实测 LibreSSL 3.3.6 与
  OpenSSL 4.1.1 都成功）；PKCS#12 仍先试 `-legacy`，失败自动不加密旧格式兜底。
- ad-hoc 回退也显式附带 `ent2.plist`。
- 补丁代际升至 `20261224.1`。

版本 **1.1.11.128 (1111128)**。

### v1.1.11.127 — 修复浏览器标签页引用入口离线消失

**现象**：挂 VPN 时，在输入框加号或 `@` 的搜索列表里能看到已打开的浏览器
标签页并引用；不挂 VPN 时只有文件和聊天，找不到这个引用入口。
`1.1.11.126` 后浏览器/CUA 本身已恢复，加号里的“浏览器”和“电脑”也在，
但标签页引用仍要挂 VPN。

**根因**：标签页建议的可用门还单独查 Statsig `2521882900`
（`twiV._`）。离线启动没有它的评估缓存，候选查询直接关闭；VPN 联网后
拿到线上值才出现。这一处不在 `20261215.4` 修的四组浏览器/CUA 门里。

**修法**：在 `webview.asar` 把 `2521882900` 同样接到已有离线回退的侧边栏
主门 `3085093835`，离线未识别时允许标签页引用，线上明确返回 `false`
时仍会关闭。补丁代际升至 `20261215.5`。

版本 **1.1.11.127 (111127)**。

### v1.1.11.126 — 修复不带 VPN 时内嵌浏览器与浏览器引用入口消失

**现象**：不连 VPN 启动副本时，模型会说“没有可用的 Codex 内嵌浏览器工具”；
挂上 VPN 重开副本后马上恢复。

**根因**：26.1201 把 `browserUseTinysky`、`inAppBrowserUse`、`externalBrowserUse`
和 `computerUse` 都挂在 Statsig 远程评估上。API-key 副本离线且没有 Statsig
缓存时，前端的功能上报又被 Statsig loading / `statsig-disabled` 拦住，主进程
始终收不到 `electron-desktop-features-changed`，`cua_repl` MCP 就不会启动；
会话里只剩通用 `mcp__node_repl`，所以模型只能退而使用外部 Chrome。

**修法**：在 `webview.asar` 把这四个浏览器/CUA rollout gate 接到已有离线回退的
侧边栏主门 `3085093835`；同时移除 Statsig loading 和站点接口加载对整包功能
上报的阻塞。离线未识别时浏览器/CUA 保持开启，主进程会正常启动 `cua_repl`；
在线明确返回 `false` 时仍服从主门关闭。补丁代际升至 `20261215.4`。
（加号里独立的标签页引用门 `2521882900` 由 `1.1.11.127` 补齐。）

版本 **1.1.11.126**。

### v1.1.11.125 — 修复新版侧边栏刷新后回退旧界面

**现象**：启动副本时是新界面，过一会儿或切回 App 又变回旧版宽侧边栏；
开启的导航点音乐律动也一起消失。

**根因**：`OMIV` 里除了 `onMount`，Statsig `values_updated` 回调还有第二处
`e.set(u,n,r.value)`，在后台初始化/刷新完成后直接用原始值覆盖 gate。
`20261215.2` 只修了前两处，所以界面先新后旧。

**修法**：`values_updated` 的写入也统一改走 `_` 回退函数；补丁代际升至
`20261215.3`。在线明确返回 `false` 仍服从线上，离线未识别时保持新版布局。

版本 **1.1.11.125**。

### v1.1.11.124 — 剔除上游不接受的 trace_id

**现象**：某些长会话在 429 后重试时，会收到
`Invalid request: unsupported parameter trace_id: ...`。真实 Go 网关复现为：
同一个请求带顶层 `trace_id` 返回 400，不带则 200。

**修法**：在 relay 请求准备阶段移除顶层及 `client_metadata` 里的
`trace_id`/`traceId`。这是 Codex 的追踪元数据，不属于模型输入、工具参数或
会话历史；官方直连、Go/Zen、chat/messages 桥和原生 Responses 都统一处理。

新增 helper 与 pipeline 回归测试。版本 **1.1.11.124**。

### v1.1.11.123 — 修复离线仍回退旧侧边栏与音乐律动条消失

**现象**：`1.1.11.122` 配置后启动确实变快了，但断网启动仍是旧版宽侧边栏，
聊天窗口左侧的导航点也不会再随系统音乐跳动。

**根因**：

- `1.1.11.122` 只改了 feature-gate helper `_` 的默认回退，但 `OMIV` 的
  `onMount` 会直接读取 `client.getFeatureGate(n).value` 并写入信号值，绕过 `_`。
  断网时 `ab.chatgpt.com` 不可达，原始值是 `false`，于是 `onMount` 又把
  `3085093835` 覆盖回 `false`，`d1ji` 继续返回 `legacy`。
- 音乐律动条还受能力门 `toys:{statsig:["1485025891"]}` 控制；离线时没有
  Statsig 评估，`toys` 能力被禁用，所以即使配置里的
  `toys-audio-visualizer-enabled=true` 也不会启动。

**修法**：

- 把 `onMount` 的原始 gate 读取也接到 `_`，确保 `3085093835` 在未识别时
  默认启用；线上明确返回 `false` 仍生效。
- 将副本的 `toys` 能力门改为复用已回退的 `3085093835`，让已开启的音频
  律动设置继续生效。
- 补丁代际升至 `20261215.2`，保留 `1.1.11.122` 的离线中文、浏览器收尾、
  fork、CUA wrapper、integrity 与后台 Statsig 启动修复。

版本 **1.1.11.123**。

### v1.1.11.122 — 离线保留新版侧边栏并消除 35 秒启动阻塞

**现象**：`ChatGPT-Patched.app` 联网启动时是新版侧边栏，断网启动会退回
`legacy` 旧版界面；并且不联网启动会卡约 35 秒才显示主界面。

**根因**：

- 新版侧边栏总开关是 Statsig 门 `3085093835`。本机离线缓存还停在 8 月，
  没有这个门，`d1ji` 的布局选择因此返回 `legacy`；联网拿到新配置后才会
  显示新版 rail / contextual sidebar。
- 副本走 API Key 路径。`CodexStatsigProvider` 在 `StatsigClient`
  `initializeAsync()` 完成前一直显示加载页；断网时这个请求要等网络超时，
  本机日志实测从 React root 请求到路由挂载耗时 `35,347 ms`。

**修法**：

- 在 `webview.asar` 给门 `3085093835` 增加“未识别时默认开启”的回退；
  线上明确评估为 `false` 时仍服从线上，不强行改写。
- 同处把 gate helper `E` 改成可空安全，保持原有返回布尔语义和字节长度。
- API Key 启动路径改为先渲染首屏、Statsig 在后台初始化；只有初始化结束
  后仍存在用户身份不一致时才等待同步，不再阻塞整个界面。
- 同一次重建继续重算 webview 全部 per-file integrity、归档头哈希和框架
  内嵌摘要；补丁代际升至 `20261215.1`。

补丁护栏新增上述源码桩与端到端断言。版本 **1.1.11.122**。

同时修复测试隔离漏洞：安装器鲁莽测试此前部分用例没有隔离 `HOME`，跑
`build.sh` 时会误触真机 `~/.codex-deepseek`、重写 `config.toml` 并重启模型
发现任务。现在所有安装器用例强制使用临时 `HOME`，`ONECLICK_TEST_ISOLATED=1`
会跳过证书修复、launchd 挂载和联网同步；`run_all_robust.py` 也会在任一子组
失败时返回非 0，避免测试假绿。

### v1.1.11.121 — 修复 `::browser-complete` 原样漏进正文

**现象**：浏览器任务结束后，助手正文只剩一行
`::browser-complete{title="..."}`，没有变成完成卡片。

**根因**：Codex 26.1201 把该标记的解析器从 `app.asar` 搬到了
`webview.asar`。旧补丁仍只在 `app.asar` 找 `phase==="commentary"` 门禁，
因此新位置 2 处 phase 代码和 1 处标记解析器都没有被处理。

**修法**：

- 在 `webview.asar` 中移除完成标记解析器的 commentary phase 门禁；
- 普通文本仍由原解析器返回 undefined，不会误把普通回复变成卡片；
- 写入稳定标记 `browser-phase-patch`；
- 同一次重建重算 webview 14,503 个 per-file integrity、头哈希和框架摘要；
- 补丁代际升至 `20261213.1`，同版本旧副本会强制重建一次。

真实官方 26.1201 临时目录完整重建验证：标记 1 处、旧门禁 0 处，
14503 个文件哈希、Info.plist 和 `codesign --verify --deep --strict` 全部通过。

版本 **1.1.11.121**。

### v1.1.11.120 — 小组件恢复原排序，仅 Codex 按家族分组

**现象**：1.1.11.119 把“模型额度”小组件列表也按家族重排了，但用户只希望
Codex 模型选择器成组显示，小组件应保持原来的请求量顺序。

**修法**：

- 保留 Codex `models.json` 的家族分组和纯顺序写回；
- 撤回 Console 配额解析、免费区、离线和 Chart View 层的家族重排；
- 配额缓存恢复 v5，避免无意义地重新迁移；
- 小组件继续按 5 小时请求数排列，Codex 选择器继续按家族连续排列。

版本 **1.1.11.120**。

### v1.1.11.119 — 同家族模型连续排列

**现象**：Codex 选择器和“模型额度”列表按请求量/接口顺序排列，导致
DeepSeek、GLM、Kimi、Qwen 等同家族模型被其他模型穿插，列表很乱。

**修法**：

- Codex 模型目录按家族分组后再写回 priority；
- 家族顺序由该家族当前最好的模型首次出现位置决定，不硬编码易过期的总排名；
- 家族内部继续沿用原来的请求量/接口顺序；
- 用户配置的默认模型仍然固定在最前面；
- Console 配额列表、旧 Docs 兼容列表、免费模型补入和离线回退使用同一套分组；
- 配额缓存升至 v6，升级后不会继续读取旧的穿插顺序；
- 纯顺序变化现在也会触发 `models.json` 写回，不会被“无增删”提前返回跳过。

本机同步后 DeepSeek、GLM、Muse、Kimi、MiMo、MiniMax、Qwen 等均已连续归组。
发现器单测 43 项、配额解析与分组回归全部通过。

版本 **1.1.11.119**。

### v1.1.11.118 — 已长期下架的模型立即退出 Codex 目录

**现象**：切到结构化 API 真源后，14 个已经下架很久的 Go 模型重新出现在 Codex
选择器，并且 12 小时观察期从迁移那一刻重新开始。

**根因**：首次切换真源时，last-known-good 历史基线把这些旧条目补回目录；
剪枝系统能确认“当前 API 未列出”，但不知道它们早已下架，于是重新计算 12 小时
宽限期。

**修法**：

- 将已确认长期退役的 14 个 ID 加入一次性退役迁移，直接移除；
- 同步清理它们在 `prune_pending.json` 的计时；
- 未列入退役表的未来模型仍保留完整 12 小时防误删保护；
- 退役模型只从选择器目录移除，不删除本地会话或历史用量。

实测本机目录从 46 个收敛到 32 个，14 个退役 ID 与 pending 记录均为空；
发现器单测 41 项全绿。

版本 **1.1.11.118**。

### v1.1.11.117 — 不再改 CodexCLI 二进制，修复「无法加载组织设置」

**现象**：1.1.11.116 修好副本自升级后，打开副本直接弹出：

```text
无法加载组织设置
应用已暂停，等待安全加载组织设置后才能恢复。网络连接、代理或防火墙可能导致无法访问。
```

点「重试」无效，但网络本身是通的（`chatgpt.com` / `api.openai.com` 都能到）。

**根因**：1.1.11.116 为了堵 Sparkle，把 appcast 地址在
`codex-cli/CodexCLI.app/Contents/MacOS/codex` 里也原地 `dd` 掉了。这个二进制在
`Contents/Resources/` 下，`codesign --deep` **不会**把它当嵌套代码重签：
外层 `codesign --verify --deep --strict` 通过，但二进制的页面哈希已经和 OpenAI
的原签名对不上。桌面端启动时会拉起 codex 子进程读 startup policy，内核直接以
`SIGKILL (Code Signature Invalid)` 杀掉它：

- 桌面日志：`Desktop startup policy read failed ... phase=policy-read reason=protocol`
- 崩溃报告：`codex-2026-12-12-154926.ips`，`termination namespace=CODESIGNING`

**修法**：

- 不再改 CodexCLI 二进制；Sparkle 收口只做 `app.asar` + Info.plist + 用户
  defaults + 清更新缓存；
- 换入前**单独验** `Contents/Resources/codex-cli/CodexCLI.app` 的签名，
  `--deep` 覆盖不到的地方也要过，不合法就丢弃暂存目录；
- 补丁代际升到 `20261212.2`。

**验证**：重建后嵌套 CodexCLI `codesign --verify --strict` 通过；启动副本不再
生成 `CODESIGNING` 崩溃报告，startup policy 正常读取。

版本 **1.1.11.117**。

### v1.1.11.116 — 副本自升级成官方原版后，「配置」误判已同步

**现象**：12/12 点「配置（更新）」跑完，最后仍然失败退出：

```text
[失败] 配置结束但 Codex 副本未同步（官方 26.1201.41126 / 副本 26.1209.22210）
[失败] 退出码 1 ❌
```

但配置过程里明明打印了「ChatGPT-Patched.app 已同步至 26.1201.41126」。

**根因（三层）**：

1. **副本把自己升级成了官方版**。补丁只在 `app.asar` 里把 Sparkle 的 appcast
   地址换成无效域名；同一个地址还硬编码在 `codex-cli/CodexCLI.app` 的二进制里，
   用户级 defaults 的 `SUAutomaticallyUpdate=1` 又覆盖了 Info.plist 的
   `SUEnableAutomaticChecks=false`。于是 Sparkle 在 12/12 11:37 下载、11:45
   装上了官方 26.1209，补丁、启动器、CODEX_HOME 全部丢失。
2. **旧 `is_patched()` 把官方原版认成了自己人**。26.1201+ 官方 asar 本身就带
   `providerScopedModelList` 标记，旧逻辑只查这个标记 → 判定「已打补丁」，
   `--auto-update` 直接跳过重建（日志：`up to date ... no action`）。
3. **安装器只看 `patch-state.json`**。marker 还停在上一次成功构建的 26.1201，
   日志就写成「已同步至 26.1201」，没有核对副本自己的 Info.plist。

**修法**：

- `is_patched()` 先做**结构性身份校验**：bundle id 必须是
  `com.steve233.codex-patched`、必须有 `ChatGPT.bin` 启动器，再谈 asar 补丁特征；
- Sparkle 收口四处：`app.asar` 与 `CodexCLI` 二进制里的 appcast 地址都换成
  **等长**的 `https://invalidx.invalid.invalid/...`（RFC 2606 保留域名，永远
  解析失败）；Info.plist 写死 `SUFeedURL` 和三个自动更新开关；重建落地后再按
  bundle id 写用户级 defaults、删 `SULastCheckTime` / 已见版本、清空 Sparkle
  更新缓存；
- 安装器改为核对副本**实际的** `CFBundleShortVersionString` 与
  `CFBundleIdentifier`，marker 匹配不再单独作为成功依据；
- 补丁代际升到 `20261212.1`，已有副本会在下次配置时强制重建一次。

**验证**：重建后副本 26.1201.41126、bundle id `com.steve233.codex-patched`、
`ChatGPT.bin` 存在、asar/CLI 里 appcast 命中数 0/0、三个 SU 开关均为 false、
`codesign --verify --deep --strict` 通过。

版本 **1.1.11.116**。

### v1.1.11.115 — Muse Ember 补进免费区，图例严格跟随图表窗口

**现象**：Muse Ember 1.1 Free 已进入 Codex 模型目录，但第一张“模型配额列表”
仍然没有它；切到账期或自然月后，图例又列出大量当前图表窗口没用过的模型。

**根因**：

- 配额列表仍只读 `console/go`，而官网配额页比 `/zen/go/v1/models` 更新慢；
- 图例基于完整 30 天快照计算，柱状图却按当前账期/自然月窗口绘制，两边口径不同。

**修法**：

- Console 配额继续作为付费额度来源；`/zen/go/v1/models` 中尚未进入配额页的
  限时免费聊天模型自动补进免费区；
- 过滤 decision、embedding 和付费模型，避免把没有额度数据的付费模型误画成 ∞；
- 配额缓存升到 v5，升级后强制重新拉取；
- 内置回退数据加入 `Muse Ember 1.1 Free`，离线也能显示；
- 图例改用 `ChartWindow.dateKeys(...)`，与柱状图共用同一账期/自然月窗口；
- 只显示该窗口中费用大于 0 的模型，配额表外仍合并为灰色「其他」。

版本 **1.1.11.115**。

### v1.1.11.114 — 模型发现改为以结构化 API 为真源

**现象**：官方 `console/go` 配额表仍是 31 个模型，但
`/zen/go/v1/models` 已经返回 Muse Ember 1.1 Free 等新聊天模型。旧发现器把配额页
当成员真源，`/v1/models` 只写缓存，导致真实可用的新模型永远进不了 Codex。

**修法**（对照 OpenMinis/OpenMinis 的模型刷新架构）：

- `/zen/go/v1/models` 成为模型成员权威；
- 只接收 `type=chat`，`decision` / `embedding` 等 6 个非聊天条目全部过滤；
- 接口当轮声明的上下文、模态、推理档位优先，`models.dev` 只补缺失字段；
- `console/go` 降级为配额/备注和首次安装兜底，不再决定模型是否存在；
- 结构化接口抓取失败、返回空表或可疑缩表到不足现有目录一半时，完全禁用剪枝；
- 模型连续从结构化接口缺席满 12 小时才移除，原有 last-known-good 自愈保留；
- 加入 Muse Ember Free 的五档推理覆盖，并补端到端回归。
- 主面板图例只显示当前账期/自然月里真正产生费用的模型，不再把整个配额目录
  铺成几十行色块；配额表外仍统一折叠为灰色「其他」。

真实同步结果：配额页 31 个，结构化接口过滤 3 个 decision + 3 个 embedding 后
得到 32 个聊天模型；本机新增 `muse-ember-1.1-free-go`，没有非聊天模型进入
Codex。发现器单测 40 项全绿。

版本 **1.1.11.114**。

### v1.1.11.113 — 图片消息插进并行工具输出中间，拆散了配对组

**现象**：1.1.11.112 之后仍然报同一条错：

```text
Missing function_call_output for call_id 'call_96786e9a7a6149d684c2d8cb'.
```

而且 relay 日志里既没有 `added missing function_call_output`，也没有
`dropped duplicate` —— 说明调用和输出其实都在，数量也对。

**根因**：并行调用 `view_image` 时，历史是「三个调用 → 三份输出」。Go 网关
只接受**字符串**形式的工具输出，relay 早就会把带图片的输出转成
`[image attached in the next message]`，再把图片挪到一条合成的用户消息里。
但它是**每转一条就插一条消息**，于是请求变成：

```text
call A, call B, call C, out A, [图片消息], out B, [图片消息], out C, [图片消息]
```

网关把「连续的工具输出」当成一组来配对，中间插进一条用户消息就认为这组
到此结束，于是 `out B`、`out C` 全成了「没有配对」的孤儿，报的正是第一个
受影响的 `call_id`。

实测（直发上游，同样的历史）：

| 形状 | 结果 |
|---|---|
| 三调用 + 三输出，无插入 | 200 |
| 三调用 + 三输出，中间插一条文本/图片消息 | **400** `Missing function_call_output for call_id 'c2'` |
| 三调用 + 三输出，图片消息放在整组之后 | 200 |

**修法**：图片先缓存，等这组工具输出**全部结束**后再合成**一条**用户消息；
遇到任何非输出条目才 flush。语义不变，配对组保持连续。

**验证**：构造三调用 + 三份图片输出，修复前 400、修复后 200；落盘请求里
形状为 `call x3 → output x3 → message(images x3)`。

版本 **1.1.11.113**。

### v1.1.11.112 — 同一 `call_id` 重复出现导致「Missing function_call_output」

**现象**：1.1.11.111 之后，同一个会话仍然报：

```text
Missing function_call_output for call_id 'call_96786e9a7a6149d684c2d8cb'.
```

但会话记录里明明有这条调用对应的输出。

**根因**：线程 fork / 历史重放会把**同一个 `call_id` 的 `function_call`
写进请求两次**，而输出只有一份。relay 之前用集合判断「这个 id 有没有输出」，
看到一份就认为全部配对；上游是按出现次数逐条配对，于是第二条报了缺输出。
所以日志里看不到任何 `added missing function_call_output` —— relay 以为它是
配好的。

**修法**：

- 配对前先按 `(type, call_id)` 去重，同类型同 id 只保留第一份；
- 去重后再做「补占位输出 / 删孤立输出」；
- 日志记录 `dropped duplicate function_call at input/<下标> (call_id=...)`。

**诊断开关**：新增 `RELAY_DUMP_LAST_REQUEST=1`，会把最终发给上游的请求体
写到 `~/.local/share/agent-relay/last-request.json`，用于定位这类只在特定
历史里出现的问题。默认关闭，排完即撤。

**验证**：构造同一 `call_id` 两条调用、一份输出的请求直发本机 relay，
修复后 HTTP 200，日志出现 `dropped duplicate function_call at input/2`。

版本 **1.1.11.112**。

### v1.1.11.111 — 修复 `Missing function_call_output for call_id ...`

**现象**：模型切到 SubQ 后整轮失败：

```text
Missing function_call_output for call_id 'call_96786e9a7a6149d684c2d8cb'.
```

这一轮之前你按过「停止」（用时 1 秒），所以问题不在新模型。

**根因**：用户中途停止时，assistant 可能已经把 `function_call` 发出来了，
但工具还没来得及执行、结果没写回历史。切模型后整段历史被重放，Go/Zen 要求
**每个调用必须有配对的输出**，于是整轮被拒。反过来也一样：只剩输出、调用被
历史裁剪掉时会报 `No matching function call for call_id ...`。

**修法**：

- 扫描回放历史，给没有输出的 `function_call` / `custom_tool_call` /
  `local_shell_call` / `computer_call` 紧跟着补一条如实的占位输出：
  `Tool call was interrupted before producing output.`；
- 找不到对应调用的孤立输出直接从上游请求里删掉；
- 只改发给上游的请求，本地会话记录不动；
- 日志记录下标和 `call_id`，例如
  `added missing function_call_output after input/1 (call_id=...)`。

**验证**：两种历史各构造一条请求直发本机 relay：

- 只有调用没有输出：修复前 `400 Missing function_call_output for call_id ...`，
  修复后 `200`；
- 只有输出没有调用：修复前 `400 No matching function call for call_id ...`，
  修复后 `200`。

版本 **1.1.11.111**。

### v1.1.11.110 — 修复 `input/N: must have required property 'call_id'`

**现象**：在长任务/目标续跑里回复「继续」时，整轮连续两次失败：

```text
Validation failed: input/2044: must have required property 'call_id'
```

模型没有开始执行，重发也一样 —— 又是**重放历史**里的坏项。

**根因**：Codex 的「目标」机制会往会话历史里写内部 agent 输出：

```json
{"type": "function_call_output", "name": "goal_objective",
 "namespace": "agent", "output": "做完你的任务再停下来"}
```

这种项本来就没有真实工具调用，所以**没有 `call_id`**。但 Responses 协议里
`function_call_output.call_id` 是必填字段，Go/Zen 校验器看到就拒绝整个请求。
历史越长越容易撞上，与当前这句话无关。

**修法**：

- 在 zen/go 路由上扫描回放历史，凡是
  `function_call` / `function_call_output` / `custom_tool_call` /
  `custom_tool_call_output` / `local_shell_call` / `computer_call` 缺少有效
  `call_id` 的项，从**上游请求**里剔除（本地会话记录不动，UI 不受影响）；
- 这些项没有对应的调用可挂，删掉不丢信息；
- 日志记录 `input/<下标>` 与 `name`，例如
  `dropped function_call_output at input/1 without call_id (name='goal_objective')`；
- `mcp_call` 不在处理范围（它用的是 `id`，不是 `call_id`）。

**验证**：构造一条 `goal_objective` 无 `call_id` 的请求直发本机 relay：

- 修复前：`400 Validation failed: input/1: must have required property 'call_id'`
- 修复后：`200`，模型正常回答，日志出现 `dropped function_call_output ...`

版本 **1.1.11.110**。

### v1.1.11.109 — 修复切换模型后 `input/N/arguments: must be string`

**现象**：在长对话里切到 SubQ Savant 1.4（Go）后，整轮直接失败：

```text
Validation failed: input/200/arguments: must be string
```

模型根本没开始回答，换一句话、重试都没用，因为失败的是**回放的历史**，不是
这一句输入。

**根因**：Responses 协议里 `function_call.arguments` 必须是 **JSON 字符串**。
但 Codex 的历史里可能存着已被解析成对象的 `arguments`（前一个模型/适配器
直接回了 JSON 对象，Codex 原样落盘）。切换模型后整段历史被重放，Go/Zen 的
校验器看到对象就整单拒绝。

relay 原本已经有 `_normalize_fc_args_history`，但它只处理**字符串**里的坏
JSON（截断、缺 `{"`、整数字段变成浮点），遇到非字符串直接 `continue`，
于是对象形态一路漏到上游。

**修法**：

- 历史里任何 `arguments` 只要不是字符串，就统一转成 JSON 字符串：
  `dict`/`list` 走 `json.dumps`，`None`/数字/布尔退化成 `"{}"`；
- 转换时记录 `input/<下标>` 和原类型，下次再遇到能直接定位是哪一条；
- 字符串形态的历史保持原样，不产生多余改动（幂等）。

**验证**：构造一条 `arguments` 为对象的请求直发本机 relay，修复前稳定
复现 `Validation failed: input/1/arguments: must be string`；修复后同一请求
HTTP 200，日志出现
`coerced non-string arguments at input/1 (dict) to JSON string`，模型正常回答。

版本 **1.1.11.109**。

### v1.1.11.108 — 流式不再注入假 `web_search`，搜索意图改走预搜

**现象**：模型回复「这个环境里网页搜索工具不可用，我改用命令行直接查 GitHub」。
会话记录里能看到它先调用了两次 `web_search`，拿到的结果都是
`unsupported call: web_search`。

**根因**：relay 给没有原生搜索的 Go 模型注入了一个合成的 `web_search`
**函数**，但 Codex 客户端只认识自己注册过的工具（shell / apply_patch /
view_image / browser 等），没有 `web_search` 执行器。relay 的边车只处理
**非流式 JSON**；ChatGPT 桌面端默认 `stream=true`，合成调用直接漏到客户端，
于是被回 `unsupported call`。模型据此判断搜索工具不可用，才改用 `curl`。

**修法**：

- 流式请求不再注入合成 `web_search`（客户端无法执行）；非流式保留边车；
- 主动预搜的触发条件从「请求里有没有合成工具」改为「用户是不是在问需要联网
  的内容」，并扩展意图词（查一下 / 项目 / 怎么搞 / GitHub / 开源 / 新闻 /
  天气等），同时排除本地代码类问题（函数、文件、报错、编译等）；
- 带附件的消息从 `## My request:` 之后提取真实问题作为查询；
- 搜索结果加 5 分钟内存缓存，Agent 一轮里多次工具调用不会重复搜索；
- 搜索失败时提示用 `exec_command` 的 `curl` 或 browser，不再提不存在的
  `web_search` 工具。

**验证**：用「查一下这个模拟人唱歌的项目是什么啊，怎么搞」经本机 relay
实测，搜到 DiffSinger / so-vits-svc，模型直接给出完整中文回答，没有再调用
假工具。

版本 **1.1.11.108**。

### v1.1.11.107 — 修复查看图片后请求 400（`input/N/output` 校验失败）

**现象**：让 Codex 看一张截图（`view_image`）后，下一轮直接报

```text
Validation failed: input/14/output: must be string; input/14/output: must be array:
input/14/output: must match a schema in anyOf
```

整个回合中断，模型没有拿到图片，也无法继续回答。

**根因**：Codex 的 `view_image` 把截图作为**内容数组**回填到
`function_call_output.output`（`[{type: "input_image", image_url: "data:..."}]`），
这是新版 Responses 的写法；但 OpenCode Zen/Go 网关的校验器只接受**字符串**，
请求在进入模型之前就被 400 拒绝。`input/14` 正好对应会话里的那条
`view_image` 结果。

**修法**：relay 在发往 zen/go 前做一层等价改写：

- `function_call_output` / `custom_tool_call_output` 的数组输出合并成字符串；
- 图片部分挪到紧随其后的一条 `user` 消息（`input_image`），网关实测接受；
- 字符串输出原样不动；只在 zen/go 路由执行。

这样模型仍然能看到截图，历史也能正常重放；已失败的会话点重试即可恢复。

版本 **1.1.11.114**。

### v1.1.11.106 — 修正 Step 5「限时加量」误标为限免

**现象**：Go 配额图把 Step 5 的 `Limited time` 备注显示成「限免」，看起来像
免费模型，但官方实际只是限时提高使用额度。

**根因**：`GoQuota.badge` 对所有 `Limited time` 一律返回「限免」，没有区分
模型是否有付费请求额度。

**修法**：

- 付费模型显示「限时加量」，不再使用「限免」；
- 免费模型仍显示「限免」；限区 + 限时免费显示「限区限免」；
- 离线兜底快照同步官方当前 Step 5 数据：Go 1,700 次 / $60，
  Go Plus 5,110 次 / $180，并带 `Limited time` 备注；
- 回归覆盖 Step 5、Iceman、SubQ、Beam，以及真实 Console 页面。

版本 **1.1.11.106**。

### v1.1.11.105 — 修复 Codex 26.1201 副本离线中文

**现象**：官方 Codex 升级到 26.1201 后，`ChatGPT-Patched.app` 在离线或
网络不可用时退回英文；语言偏好和 `zh-CN` 启动参数本身仍然存在。

**根因**：26.1201 把渲染层从 `app.asar` 拆到了
`Contents/Resources/webview.asar`。离线语言加载器
`get("enable_i18n",!1)` 已经不在 `app.asar`，旧补丁因此安全跳过，但副本也就
不会打开中文；同时 `webview.asar` 的 14,503 个 per-file integrity 需要一起刷新。

**修法**：

- 重建前在 `webview.asar` 把唯一一处 `enable_i18n` 缺省值从 `false`
  改为 `true`，保持文件长度不变；
- 按 ASAR 头部的精确 JSON 长度解析，兼容 JSON 后紧跟 PNG 等二进制载荷；
- 重算 `webview.asar` 全部 14,503 个文件的 per-file SHA-256、归档头哈希，
  同步更新 `ElectronAsarIntegrity`，再刷新框架摘要；
- 新增带二进制载荷的 26.1201 端到端回归，防止“测试通过、真实重建失败”；
- 补丁代际升至 `20261208.1`，同版本旧 marker 会强制重建一次。

真实官方 `ChatGPT.app` 临时目录完整重建验证通过：`webview.asar` 的
`!1` 从 1 处变为 0 处、`!0` 从 3 处变为 4 处，14503 个文件哈希与
`Info.plist` 头哈希一致，`codesign --verify --deep --strict` 通过。

版本 **1.1.11.105**。

### v1.1.11.104 — 同步 Codex 音乐可视化开关

**现象**：官方 Codex 26.1201 的会话导航竖条会随系统播放音乐跳动，Codex
副本没有同样效果。

**根因**：官方 `~/.codex/config.toml` 中已有
`[desktop] toys-audio-visualizer-enabled = true`，但副本使用独立
`~/.codex-deepseek/config.toml`。该设置默认关闭，升级安装器此前只保留
彩带开关，没有同步这个新键。

**修法**：

- 新装模板加入 `toys-audio-visualizer-enabled = true`；
- 更新器在已有配置的 `[desktop]` 段自动补齐或纠正该键；
- 本机副本配置已立即补齐，重启后生效；
- 配置生成测试新增该键断言。

如果重启后 macOS 首次询问“系统音频录制”，需要允许 Codex 副本；它使用独立
Bundle ID，因此不会复用官方版的 TCC 记录。

版本 **1.1.11.104**。

### v1.1.11.103 — 兼容 Codex 26.1201 模型目录

**现象**：官方 Codex 升级到 `26.1201.41126` 后，小组件点「配置」报
`pattern occurrences=0 (expected 1)`，旧副本仍停在 `26.1120.50957`。

**根因**：26.1201 移除了旧的 `useHiddenModels` / `availableModels` 过滤，
改为 provider-scoped `model/list`。新版 Codex CLI `0.174.0-alpha.17`
在相同 `CODEX_HOME` 下直接返回全部 32 个模型，SubQ 等自定义模型
均 `hidden=false`，因此旧核心补丁已经没有对应源码。

**修法**：

- 仅在 `providerScopedModelList:"0.169.0-alpha.1"` 原生标记存在，并且
  `useHiddenModels` 已完全消失时，安全跳过模型可见性补丁；
- 若新旧结构同时存在、旧结构重复或版本标记缺失，仍按原规则拒绝；
- 修复两个 `grep | wc` 零命中在 `set -o pipefail` 下导致脚本静默退出的问题；
- 补丁代际升至 `20261207.1`，强制同版本旧 marker 重建一次。

预演使用新版官方 App 在临时目录完成完整重建：模型过滤安全跳过、
Sparkle 禁用、CUA wrapper、778 个文件的 per-file integrity、框架摘要、
自签与 `codesign --verify --deep --strict` 全部通过。真实 Codex
`model/list` 返回 32 个模型，包含 `subq-savant-1.4-free-go`。

版本 **1.1.11.103**。

### v1.1.11.102 — 接入 SubQ Savant 1.4 Free

**新增模型**：Console 当前新增 `SubQ Savant 1.4 Free`，官方 ID 为
`subq-savant-1.4-free`，Codex 目录 slug 为 `subq-savant-1.4-free-go`。

实测元数据与协议：

- 上下文 4,194,304，API 默认推理档位为 `high`；
- 支持 `low/high/max`、流式输出、工具调用和图片输入；
- 原生 `/responses` 的非流式、流式、工具调用及跨模型历史续聊均返回 200，
  不需要切 chat-completions 桥；
- 官方还声明 PDF，但 Codex 的 `input_modalities` 白名单不接受 PDF，目录只声明
  `text/image`，避免整个目录被判无效。

同批同步 Console 新增的两个付费模型：`glm-5.4`（Go 198 请求 / $15）
与 `minimax-m4`（Go 790 请求 / $15）。模型模板、档位覆盖表、代理档位表、
桌面与 iOS 配额回退、配色和在线目录测试都补齐到当前 32 个 Go 模型。

模型发现新增 SubQ 专用模板选择，并为非首档默认值增加显式覆盖；旧机器目录里
若把 SubQ 默认档位写成 `low`，下一轮同步会自动纠正为 `high`。

门槛：模型发现 35 项、策略基线 3 项、代理鲁棒性 73 项、50 款模板与档位一致性、
Console 配额解析全部通过。

版本 **1.1.11.102**。

### v1.1.11.101 — 修复 Iceman 工具历史 422

**现象**：Iceman Contributor Free 首条消息正常，但使用浏览器或命令工具后，
继续对话稳定报 `messages[n].content` 422。

**根因**：与 Beam 相同，Iceman 的原生 Responses 转换器把工具调用历史生成成
空的 assistant content，随后被严格的请求校验器拒绝。

**修法**：Iceman 家族固定走 `chat-completions` 桥，工具调用使用
`content:null + tool_calls`，同时保留子智能体消息和工具输出。

实测同样的 `function_call + function_call_output` 历史从 422 变为 200。

版本 **1.1.11.101**。

### v1.1.11.100 — 标题生成不再偷用 Kimi K3 额度

**现象**：当前会话选择 DeepSeek，但新建会话时会额外消耗 Kimi K3 额度。

**根因**：Codex 的隐藏 `feature=thread_title` 请求不读取当前会话模型，
而是使用 `model/list` 中 `isDefault=true` 的模型。Console 排序让
`kimi-k3-go` 成为目录第一项，于是每次自动生成标题都调用 Kimi K3。
12 月 2–4 日实测 7 次标题请求全部命中 Kimi，共约 98,771 tokens。

**修法**：

- 模型发现读取 `config.toml` 顶层 `model`，把它固定为目录第 1 优先级；
- 每次 6 小时同步后都重新钉住，官网模型排名变化也不会改变默认标题模型；
- 新装模板也默认把 DeepSeek V4.1 Flash 1017 放在第 0 优先级。

验证：刷新后 `model/list` 返回
`deepseek-v4.1-flash-go isDefault=true`、`kimi-k3-go isDefault=false`。
手动选择 Kimi 仍然正常。

版本 **1.1.11.100**。

### v1.1.11.99 — 修复 Beam Contributor 工具历史 400

**现象**：Beam Contributor 执行完命令后继续对话时报：
`Invalid value for 'messages[7].content' ...`

**根因**：Beam 的原生 `/responses` 转换器会把
`function_call + function_call_output` 历史转成 `assistant.content=[]`，
而它自己的校验器只接受字符串、非空数组或 assistant 的 `null`。

**修法**：

- Beam 家族改走官方推荐的 `/chat/completions` 桥；
- 桥接历史把 tool-call assistant 明确写成 `content:null + tool_calls`；
- 子智能体的 `agent_message` 不再被当作未知条目丢弃，会转成用户任务输入。

实测带 `agent_message`、函数调用和函数输出的同形历史从 400 变为 200。

版本 **1.1.11.99**。

### v1.1.11.98 — 修复 Beam Contributor 只接受 medium verbosity

**现象**：在 Codex 里选择 `Beam Contributor (Go)` 后，任何消息都会报：
`Unsupported value: 'verbosity' only supports medium with this model.`

**根因**：该模型从 `Beam-Free` 迁移时沿用了旧模板的
`default_verbosity=low` 和 `support_verbosity=true`。上游只接受
`text.verbosity=medium`，Low/High 都会在生成前被拒绝。

**修法**：

- `models.json` 中隐藏 Beam 的 verbosity 控件并把默认值改为 `medium`；
- 模型发现每轮会纠正旧机器上的这两个字段；
- 代理层增加按模型的 verbosity 强制归一化，已打开的旧会话即使缓存了
  `low`，出站请求也会改成 `medium`，无需删除会话。

实测 `low` 原样发送返回 400；归一成 `medium` 后返回 200，模型正文正常。

版本 **1.1.11.98**。

### v1.1.11.97 — 修复免费模型转付费后仍显示旧 ID

**现象**：`Hy4 Flash Free (Go)`、`LongCat-2.5-Free (Go)` 等条目仍出现在
Codex 与小组件里，但官网已将其改成付费 ID，旧名字请求必然失败。

**根因**：模型发现仍在优先解析旧的文档表；官网 Console 已切到双套餐
`tr[data-model]` 表。旧的 `-free` slug 在 12 小时保护期内继续留在目录，
没有跟随上游改名。

**修法**：

- 模型发现改为优先读取 `https://opencode.ai/console/go` 的稳定
  `data-model` 字段，本次实测得到当前 29 个 Go 模型；
- 自动迁移 `Hy4 Flash Free → Hy4 Flash`、`LongCat-2.5-Free → LongCat-2.5`、
  `LongCat-2.0 → LongCat-2.5`、`Beam-Free → Beam Contributor`、
  `Step-5-Preview → Step 5`，旧会话请求继续可用；
- `Crouton Alpha Free`、`Space-Bunny Free` 等已无替代品的历史免费项直接移除；
- 小组件模型、配额和颜色兜底整表刷新到 2026-12-02 Console 快照；
- 当前免费项只剩 `Beam Contributor`（限区）和 `Iceman Contributor Free`。
  实测 Iceman 返回 200；Beam 在当前中国大陆出口返回 `RegionError`，不是模型 ID 写错。

版本 **1.1.11.97**。

### v1.1.11.96 — 补齐 API Key 副本 fork 的第二条配置路径

**现象**：1.1.11.95 已经替换了 `usePermissionSelection` 的
`execution-config-loading` 抛错，但重启后分支仍相同失败，且日志中没有发出
`thread/fork` RPC。

**根因**：fork 在发 RPC 前还会调用 `readPlacement()`。API Key 会话尚未评估
`sidebarCustomSectionsEnabled` 与 `useAppServerCustomSections` 时，它直接返回
`{status:"not-ready",reason:"execution-config-loading"}`，父级把该结果包装成
`AppServerForkNotReadyError`。因此 1.1.11.95 修的是另一条普通消息队列路径。

**修法**：在 app-server-host、early-bootstrap 和 renderer 的三份压缩副本中，
把“侧栏偏好未加载”回退为 `{status:"ready",placement:null}`，即不使用自定义分区。
三处均为等长替换，随后统一重算 per-file/header/framework integrity 并重签。

版本 **1.1.11.96**。

### v1.1.11.95 — 修复 API Key 副本无法分支会话

**现象**：在 `ChatGPT-Patched.app` 中点击「Branch conversation」或
「Branch in new worktree」时，工作树创建成功，但随后报
`App-server fork is not ready: execution-config-loading`。短会话和长会话都会复现，
因此与聊天历史、上下文大小或 Git 仓库内容无关。

**根因**：26.1117 桌面的 fork 流程要求 app-server 先取得 Statsig
`execution assignments` 和权限刷新设置。API Key/自定义 provider 副本拿不到这些官方
账号配置时，该值为 `null`，客户端在真正复制会话之前直接抛 `not-ready`。普通聊天不经过
这条严格分支，所以主界面仍能正常使用。

**修法**：在 `app.asar` 中加入等长兼容补丁：fork 配置尚未就绪时回退到
`usePermissionSelection=false`，即使用 app-server 默认权限，不中止工作树分支。
补丁只在固定片段恰好存在一处时应用，旧版不存在则跳过，重复命中则拒绝。
随后照常重算 per-file/header/framework integrity 并重签。

**门禁**：`test-patch-guards.sh` 新增 fork 片段的新版命中、旧版跳过、重复命中拒绝用例；
26.1013 端到端样本同时覆盖这处可选补丁缺失。版本补丁代际升至 `20261126.1`，
同官方版本也会强制升级副本一次。

版本 **1.1.11.95**。

### v1.1.11.94 — 旧版 Codex 重建不再被“新补丁不存在”误杀

**现象**：另一台 macOS 27 机器上，官方 Codex 仍是 `26.1013.40934`。点「配置」后模型
可见性补丁和 Sparkle 补丁都已命中，却在随后报
`ERROR: asar integrity refresh failed` / `ABORTED:integrity`，最后把未打补丁的官方原版
放到 `~/Applications/ChatGPT-Patched.app`。配置后自检还先说“副本存在 ✅”，再报
“没有完成同步”，前后矛盾。

**根因**：完整重建脚本按当前新版要求强制寻找三处后续才出现的源码：

- `26.1103+` 的 CUA 签名父链包装；
- `26.1117+` 的 `::browser-complete` phase 门禁；
- 新版离线语言 `enable_i18n` 默认值。

旧版 asar 里这些代码本来就不存在，`found 0, expected 1` 被外层统一包装成
“完整性刷新失败”。实际失败发生在写入 asar 之前，模型补丁本身没有问题；证书生成失败后的
ad-hoc 回退只是次要影响，不是中止原因。

**修法**：

- CUA、browser-complete、离线语言改成 **0 处明确跳过、1 处补丁、2 处及以上拒绝**；
  模型可见性仍是所有支持版本都必须恰好 1 处的核心补丁；
- `patch-state.json` 新增 `patchRevision`，安装器同时核对官方版本、补丁代际、启动器、
  签名和核心 asar 特征；官方版本没变但补丁逻辑更新时也会重建一次；
- 配置后自检不再只看目录是否存在，而是核对完整补丁代际后才显示 ✅。

**门禁**：新增旧版 `26.1013` 端到端样本，三处新补丁全部缺失时完整性刷新必须成功；
同时覆盖 CUA/phase/i18n 的新版命中、旧版跳过、重复命中拒绝，以及旧 marker 强制重建。

版本 **1.1.11.94**。

### v1.1.11.93 — 浏览器完成标记：补齐 Go 直通链路

**现象**：v1.1.11.92 之后仍有 `::browser-complete{...}` 原样显示。

**根因**：Go 模型走的是直通 Responses（relay 日志 `bridge=None`），不经过 chat 桥，
上游消息没有 `phase`；App 的解析器只认 `phase === "commentary"`。

**修法**：`patch.sh` 直接去掉 App 解析器的 phase 门禁（`JtSC` 对普通文本返回 undefined，
不影响其他消息），并把稳定标记 `browser-phase-patch` 写进体检；旧会话重新渲染时也会
变成“浏览器已完成”卡片。relay 的 chat 桥补丁保留，覆盖另一条链路。

版本 **1.1.11.93**。

### v1.1.11.92 — 浏览器完成标记不再原样显示

**现象**：用内置浏览器（CUA）查完资料，回复里只剩一行
`::browser-complete{title="..."}`，没有渲染成“浏览器已完成”卡片，也没有正文答案。

**根因**：桌面端只在 `agentMessage.phase === "commentary"` 时解析这个标记；Go/DeepSeek 走
chat-completions 桥，上游没有 phase 概念，桥接层也没补，消息以 `phase:null` 落库后就被
当成普通文本显示。模型这次还把标记当成了最终回答。

**修法**：桥接层对以 `::browser-complete{` 开头的消息补 `phase:"commentary"`（流式 + 非流式
都覆盖）；`AGENTS.md` 增加规则，要求发完标记后继续给最终回答。

版本 **1.1.11.92**。

### v1.1.11.91 — 修复档位表重算的并发写失败

**现象**：配置时偶发 `WARN: 档位表重算失败`，`~/.local/share/agent-relay/discovery.err.log`
里反复出现 `FileNotFoundError: .../models.tmp -> .../models.json`。

**根因**：`model_discovery.py` 固定写同一个 `models.tmp`；ensure-relay 与安装器同时触发时，
先完成的进程把 tmp rename 走，另一个 `replace()` 必然找不到文件。

**修法**：三个原子写点（`models.json` / `reasoning_registry.json` / `config.toml`）统一改用
`tempfile.mkstemp` 唯一临时文件；新增 4 进程并发写回归测试。

版本 **1.1.11.91**。

### v1.1.11.90 — 修复官方 26.1117 升级后副本重建中止

**现象**：官方升到 26.1117.31558 后点「配置」，模型补丁命中正常，但 asar 完整性重算抛出
`AssertionError: cua signed-node wrapper: found 0, expected (1,)`，随后 `ABORTED:integrity`；
兜底把未打补丁的官方原版放到 `~/Applications/ChatGPT-Patched.app`，下拉里没有 DeepSeek 模型。

**根因**：CUA 浏览器 IPC 补丁硬编码了压缩变量名 `_`，26.1117 的压缩器把它改成了 `k`。

**修法**：改成结构匹配并回填捕获到的变量名；新增 `codexHome:t` / `nodePath:f` 作用域哨兵；
门禁新增 5 个行为样本（`_`、`k`、作用域漂移、零命中、重复命中）。

版本 **1.1.11.90**。

### v1.1.11.89 — 恢复 macOS 配额倍率可读性

**现象**：所有模型条都被压到图表中后段，无法一眼看出一个模型比另一个多多少。

**修法**：

- 以当前套餐的最小估算请求为 `1×`，使用对数刻度，不再从 0 线性压缩；
- 每行显示实际相对倍数，例如 GLM-5.3 是 Kimi K3 的约 `67×`；
- 增加 1× / 10× / 100× 标尺；
- 请求数和月额度保留在同一行右侧。

版本 **1.1.11.89 (129)**，仅修改 macOS。

### v1.1.11.88 — 缩小 macOS 套餐切换按钮

**现象**：macOS 配额页的 Go / Go Plus 分段按钮高度和横向留白偏大，与标题、列表密度不协调。

**修法**：仅 macOS 使用 `.controlSize(.small)`，宽度由 150 调整为 128；iOS 不变。

版本 **1.1.11.88 (128)**。

### v1.1.11.87 / iOS 1.0.19 — 清理套餐 Picker 省略号

**现象**：Go 模型额度标题和 Go/Go Plus 按钮之间有一列竖排小点，看起来像多余分隔线。

**根因**：SwiftUI 的 Segment Picker 仍带有视觉标签“套餐”；固定宽度后标签被压成省略号。

**修法**：桌面和 iOS 都加 `.labelsHidden()`，保留无障碍标题但不再绘制标签。

版本 **1.1.11.87 (127)**，iOS **1.0.19 (20)**。

### v1.1.11.86 / iOS 1.0.18 — Go / Go Plus 双套餐配额

**现象**：Widget 里 GLM-5.3 只显示每月约 `1,080` 次，但官方 Console 当前允许 Go
`$500/月`，与实际额度不符。

**根因**：旧实现继续解析已经下线的 Docs 静态请求表，并长期使用历史缓存；官方实际真源已迁移到：

- `https://opencode.ai/console/go`：按 `go` / `go-plus` 给出 5 小时估算请求与月度美元额度；
- `https://opencode.ai/inference/go/v1/models`：给出模型价格及其他元数据。

**修法**：

- 新增 `GoPlan`（Go / Go Plus），选择会持久化，并联动整张模型表。
- `GoQuota` 改成保存 `requests5hByPlan` 和 `monthlyUSDByPlan`，不再混用请求数和美元额度。
- 桌面和 iOS 都增加套餐分段控件；行内同时显示 `次/5h` 与 `$/月`。
- 缓存升级到 `v4`，一次性撤掉旧的 1,080 次缓存。
- 兜底表更新到 2026-11-18 Console 快照；离线首装也不会退回旧表。

**实测**：

- 真实 Console 解析到 32 个模型。
- GLM-5.3：Go `6,600 次 / 5h`、`$500/月`；Plus `13,200 次 / 5h`、`$1,000/月`。
- GLM-5.3-Flash：Go `$60`、Plus `$180`，证明不能统一按 2x 推算。
- iOS App、Widget、测试 target 全部编译通过。

版本 **1.1.11.86 (126)**，iOS **1.0.18 (19)**。

### v1.1.11.85 — 修复副本断网启动回退英文

**现象**：Codex `26.1103.60933` 联网启动时是中文，完全退出后断网再打开就回退英文；
`localeOverride = "zh-CN"` 与 `Local State` 的 `app_locale=zh-CN` 都没有丢失。

**根因**：语言包加载器读取 Statsig layer `72216192` 的 `enable_i18n` 时默认 `false`，
而设置页对同一值默认 `true`。离线取不到在线配置时，设置页仍显示中文选项，但加载器不会加载
本机语言包。对应公开 issue：
<https://github.com/openai/codex/issues/52471>、
<https://github.com/openai/codex/issues/24741>。

**修法**：

- 在 `app.asar` 里将语言包加载器的 `get("enable_i18n",!1)` 等长改成
  `get("enable_i18n",!0)`。
- 同时兼容旧版本/GitHub 脚本里的反引号写法；两种写法合计必须恰好出现一次。
- asar 修改继续走现有完整性重算、框架内嵌摘要刷新和稳定证书重签，不绕过 Electron 校验。
- `is_patched()` 不能只搜 true：设置页本来就有另一处 true，必须同时确认加载器 false 已归零。
- 门禁新增双引号/反引号等长检查、体检误判检查和目标 JS 语法检查。

**验证**：本机 `app.asar` 目标片段为双引号且恰好 1 处；替换后目标 JS 通过
`node --check`，`false` 计数 `1→0`。重建后需在不连外网的冷启动中确认主界面显示中文。

版本 **1.1.11.85 (125)**。

### v1.1.11.84 — 适配 Hy4 Flash Free

**新增模型**：OpenCode Go `hy4-flash-free`，本地 slug 为 `hy4-flash-free-go`。

- 元数据：输入 `text + image`、1,048,576 上下文、输出上限 65,536；支持工具调用。
- 推理档位：`none / high`，默认 `none`；代理与桌面白名单同步。
- 模板不再让 generic MiMo 模板带错 `audio` 模态；`hy4` 家族优先复用 Hy4 Preview 模板。
- 增加 `INPUT_MODALITY_OVERRIDES`，models.dev 暂时缺数据时也不会退回错误模态。
- Widget 配额兜底和模型回退列表加入 `Hy4 Flash Free`。

**验证**：本机 agent-relay 的 Responses 请求返回 `200` 和正文 `OK`；
function tool 测试返回合法 `function_call`；模型发现鲁棒测试 25/25 通过。

版本 **1.1.11.84 (124)**。

### v1.1.11.83 — 把 CUA wrapper 固化进 app.asar

**现象**：安装 `1.1.11.82` 并重开副本后，`cua.getState()` 仍返回
`Browsers: Error: native pipe closed before response`，`browsers` 保持为空。

**根因**：82 修改的是
`~/.codex-deepseek/plugins/cache/openai-bundled/unified-computer-use/<版本>/.mcp.json`，
但新版 Codex 每次启动都会根据 `app.asar` 里的运行时代码重新生成这份清单。重启后
`cua_repl` 又变回 `node_repl` 直启，wrapper 被覆盖。

**修法**：

- 在 `app.asar` 内的通用 `node_repl` 启动配置源头做等长替换：
  `node 包装器 → node_repl`，每次启动生成的新清单也会自动带上 wrapper。
- wrapper 改放到固定的 `~/.codex-deepseek/w.cjs`；`patch.sh` 重建时先安装它。
- `is_patched()` 现在同时认模型可见性补丁和 CUA 源头补丁；只装了 82 的副本会被判定
  不健康，点击配置会重建，而不是假报“已是最新”。
- 门禁增加 asar 替换等长检查、源头 marker 检查和 CJS wrapper 的 stdio 行为测试。

**验证**：`scripts/test-patch-guards.sh` 全绿；app.asar 中的替换前后均为 116 字节，
修改后的 `early-bootstrap.js` 通过 `node --check`；CJS wrapper 能启动目标并透传 stdin/stdout。

版本 **1.1.11.83 (123)**。

### v1.1.11.82 — 修复 26.1103 升级后副本内置浏览器失效

**现象**：Codex 更新到 `26.1103.60933` 后，副本仍能打开，但内置浏览器工具返回
`Browsers: Error: native pipe closed before response`。

**根因**：新版新增 `browser-use-peer-authorization.node`，会检查 native pipe peer 的父级和祖父级代码签名。OpenAI 签名的 `node_repl` 原本直接挂在自签 Electron helper 下，第二层父级变为 self-signed，因此被判定为 `untrusted-process-ancestry` 并拒绝；不是账号、代理或浏览器页面坏了。

**修法**：

- 保持 IPC 鉴权开启，不改官方原生安全模块。
- 在 OpenAI 签名的 Node 与 `node_repl` 之间增加保持存活的 wrapper，形成 `official node -> wrapper -> node_repl` 签名祖先链。
- `patch.sh` 在重建、`--install` 和 `--auto-update` 时自动安装 wrapper 并更新 CUA `.mcp.json`。
- 安装器会把 `cua-node-wrapper.mjs`、`patch-cua-mcp.py` 和 peer-chain 测试一起打包到 `picker-patch/scripts/`。
- 门禁新增资源完整性、安装接线和真实签名祖先链测试。

**验证**：原生 addon 实测返回
`{"authorized":true,"teamId":"2DC432GLL2","signingIdentifier":"node"}`；重开副本后应能重新枚举 `browsers`。

版本 **1.1.11.82 (122)**。

> 修正：82 只修了运行时缓存，重启后会被新版 Codex 重新生成，因此单独使用 82
> 无法持久恢复内置浏览器；请升级到 83。

### iOS 1.0.17 — 修复重新登录后混用旧账号数据

**现象**：iOS 重新登录新账号后，旧账号的历史花费、Key 或额度仍然显示；新账号登录后无法正常刷新。

**根因**：

- 登录页可能先停在 `/console`，拿不到 workspace hint；旧实现这时继承内存里的上一个 workspace，导致新会话继续请求旧账号。
- App Group 里的 `workspaceID` 变化时只撤下 Key 列表，没有清掉 `dailyCosts`、按 Key/模型统计和历史回填标记；增量合并因此继续保留旧账号数据。
- 退出登录只清 Key，旧用量仍留在主界面和磁贴快照中。

**修法**：

- 新登录的 workspace 初始值不再继承旧账号，必须先由 `/console/api/orgs` 验证。
- 控制台组织/工作区 ID 变化时，清空用量快照、Key 目录、选中 Key、账号/组织身份缓存。
- 退出登录同时清掉账号历史数据，确保主界面和 Widget 不会再展示上一个账号。
- 多个组织中优先使用登录 URL 对应的 `org_`，没有 hint 时才取第一个。

**验证**：新增 `org_` URL、组织选择和多组织优先级测试；`iOS/check.sh` 构建 App、Widget 与测试 target，并用 Xcode 沙盒验证 App Group 读写边界。

版本 **iOS 1.0.17 (18)**。

### v1.1.11.81 — 代理交接不再依赖固定备用端口

**现象**：另一台机器升级到 `1.1.11.80` 后，旧 `com.agent-vision-toolkit.proxy` 仍在运行，配置和修复仍然失败；日志显示新代码已同步，但没有走到停旧服务这一步。

**根因**：旧代理占用 19100 时，新代理需要先在 `19100+17`（固定 19217）临时启动并自检，成功后才停旧服务。如果 19217 已被其他软件占用，新实例启动失败，脚本按安全设计保留旧服务并退出，所以看起来像“修复完全没生效”。

**修法**：备用交接端口改为在 `19117–19216` 范围内逐个检查，选择第一个真正没有 TCP 监听者的端口；找不到才放弃交接。新增门禁用例锁定动态端口逻辑和“静默旧 label 清理”顺序。

**验证**：代理生命周期全部用例通过；全量 `./build.sh --test` 通过后构建 `1.1.11.81`。

版本 **1.1.11.81 (121)**。

### v1.1.11.80 — 修复旧代理 label 残留导致「修复」无效

**现象**：老机器点「配置」后自检一直报 `com.agent-vision-toolkit.proxy` 仍在 launchd 里；点「修复本地代理」也没用，Codex 持续显示 `Reconnecting… waiting for network`，看护最后报 `ensure-relay.sh 超时（120 秒）`。

**根因**：旧代理任务已经加载，但进程没有监听 19100。`ensure-relay.sh` 原逻辑只在“端口有响应但监听者不是 agent-relay”时调用 `stop_legacy_job`；端口静默时直接跳过清理，于是旧 label 永久残留。同时手动「修复」没有传 `--force-restart`，如果 agent-relay 已占着端口，脚本会直接判定“已在运行”并退出，旧 label 仍然清不掉。

**修法**：

- 旧 label 已加载或旧 plist 存在时，只要 19100 没响应、或已确认由当前 agent-relay 监听，就先精确退场旧任务；端口被未知进程占用时仍保留“备用端口自检后再接管”的安全顺序。
- 手动「修复本地代理」改为 `--force-restart`，确保重新写 plist、挂载并验证监听者，而不是提前返回。
- `scripts/test-ensure-relay.sh` 新增真实 launchd 用例：加载一个静默旧 label，断言修复后旧任务消失且新代理正常监听。

**验证**：代理生命周期新增用例通过；全量 `./build.sh --test` 通过后构建 `1.1.11.80`。

版本 **1.1.11.80 (120)**。

### v1.1.11.79 — 适配 OpenCode 组织级控制台（org_）

**现象**：登录新控制台账号后，小组件显示登录成功但额度、费用和 Key 都不更新；重新登录、清除 Cookie、切换网络都无效。

**根因**：OpenCode 已把控制台从 workspace ID（`wrk_...`）迁到组织 ID（`org_...`）。`GET /console/api/orgs` 现在只返回 `org_...`，而小组件仍硬编码只接受 `wrk_...`，于是 `workspaceID` 最终为空。刷新逻辑在 `NetworkManager.swift:80` 看到空 ID 后直接跳过请求；Key 目录也会判定为缺少工作区。

**修法**：

- API 返回、登录 URL、设置页手填和 HAR 导入统一接受 `org_...` 与旧 `wrk_...`。
- 所有控制台请求继续用同一个值作为 `x-org-id`；额度、Service Accounts、`cost-by-day` 和 `request-logs` 均已实测 200。
- 新增 `cachedScopeID`，首次记录或组织变化时清掉旧用量缓存，避免同一账号切换组织后历史数据串在一起。

**验证**：离线回归覆盖 `/console/org_.../settings`、裸 `org_...`、`/console/api/orgs` 的 `org_/wrk_` 混合返回、旧 workspace URL、HAR/手填入口；随后跑全量门槛、安装并回放真实账号请求。

版本 **1.1.11.79 (119)**。

### v1.1.11.78 — LongCat 2.5 Free 接入与五档推理

**变更**：接入当前的 `longcat-2.5-free`，Codex 副本按原生 Responses 路由使用；旧的 `longcat-2.5-preview-free` 不再出现在模型列表，只保留内部兼容别名，已有请求仍可平滑映射到新 ID。

**推理档位**：Codex 安装包开放 `low / medium / high / xhigh / max` 五档，默认 `low`；本机 ZCode 的同一模型规则也同步为五档，映射仍为 `reasoning_effort`。Codex 代理会把未支持的别名就近收敛，不会出现档位静默失效。

**兼容与边界**：保留 1M 上下文、图片输入和现有模型目录保护；旧 Preview 不再注册为可见模型，避免官网名称变化后重复出现。Swift 界面与本轮变更无关，重点是更新安装包内的模型模板和代理 registry。

**验证**：专项策略测试 3/3、代理鲁棒性测试 71/71、50 个模型的档位一致性检查通过；全量 `./build.sh --test` 全绿后构建 `1.1.11.78` DMG/ZIP。

版本 **1.1.11.78 (118)**。

### v1.1.11.77 — 修复官方 26.1103 升级后的“配置失败”

**根因**：官方把模型可见性条件改成旧正则不匹配的新形态，补丁命中数为 0，安装器只能留下未打补丁的原版副本；`patch-state` 对不上后，点“配置”显示没有完成同步。

**修法**：`patch.sh` 同时匹配新旧两种形态，并用 `PATCHED_REGEX` 统一体检、字节校验和重建判定；安装包内置的是修复版，回退会被门禁拦住。另移除上游已下架的 `minimax-m3.1-flash-free-go`。

版本 **1.1.11.77 (117)**。

### iOS 1.0.0 — 原生 iPhone App + Widget（源码）

- 新增 `iOS/` XcodeGen 工程：`OpenCodeGoIOS` App 与 `OpenCodeGoWidgetIOSExtension`。
- 只使用 OpenCode 控制台账号会话，不要求 Go API Key；会话存 iOS Keychain。
- 支持 5 小时/周/月额度、30 天历史、按 Key、按模型、配额表。
- Widget 支持主屏小/中号与锁屏矩形样式。
- 主 App 使用机会性 `BGAppRefreshTask`；Widget Extension 只读取 App Group 快照。
- 最低 iOS 18.0，个人 Personal Team 自动签名；不改变 macOS `1.1.11.76` 版本与 Release。
- 验证：iOS App、Widget、测试 target 均通过 `xcodebuild` arm64 编译；共享用量管线全量测试通过。

### v1.1.11.76 — 本地代理探活与上游路由修复

**现象**：Codex 周期性显示「Reconnecting… waiting for network」；小组件横幅报「代理没起来 (rc=-9)：ensure-relay.sh 超时（120 秒）」，点「修复」也无效；请求间歇性 502，relay 日志是 `[Errno 8]`（DNS）或 `[Errno 60]`（连接超时）。

**根因**：

- `ensure-relay.sh` 的 `probe()` 和 App 的 `proxyResponds()` 都用 `GET /v1/models` 探活，但 relay 没有本地处理，把它转发到了上游。上游不可达时探活超时，看护误判 relay 已死并反复重启；3 个候选解释器 × 约 40 秒正好超过 App 的 120 秒上限，修复被 SIGTERM 后显示 rc=-9。
- 上游请求固定使用 `ProxyHandler({})` 强制直连。SakuraCat 系统代理模式（`tun=false`）下只有本机代理端口能到境外上游，直连得到 Errno 8/60，relay 再翻成 502。
- 功能自检拿到 `000`（无 HTTP 响应）时落到 `*)` 返回 1，调用方写 `last_result=failed` 并在下一轮跳过该解释器，把一次网络抖动放大成「Key 被拒绝」。

**修法**：

- relay 本地响应 `GET /v1/models`（401），不再转发；探活只证明 HTTP 活着，上游是否可用交给功能自检。
- 新增 `upstream_opener_chain()`：每次请求重读系统代理，优先系统代理、失败回退直连；没有系统代理时只直连，兼容 TUN。
- `ensure-relay.sh` 把 `000`/空响应归类为「上游暂不可达」（保留代理，不再误报 Key 无效），功能自检超时 30→45 秒。

**验证**：全量 171/171 通过（新增 opener 链回归）；备用端口探活 401、真实 `deepseek-v4.1-flash-go` 请求 200（2.5s）；正式服务 `--check-only` 返回 0、`/v1/models` 401（约 1ms）、功能自检 200（2.57s）。

版本 **1.1.11.76 (116)**。

### v1.1.11.75 — 新装默认统一为 DeepSeek V4.1 Flash Max

**变更**：Codex 新配置的默认对话模型统一为 `deepseek-v4.1-flash-go`，推理档位为 `max`；记忆提取与合并模型也跟随同一模型，不再默认落到 MiMo。

**兼容**：优先选择 DeepSeek V4.1 Flash (Go)；如果当前机器没有该模型（例如只有官方 DeepSeek 直连 Key），按 DeepSeek Flash/Pro 的真实可用列表依次回退，避免生成不存在的模型 slug。

**验证**：config 生成用例断言 `model = "deepseek-v4.1-flash-go"`、`model_reasoning_effort = "max"`、`extract_model` / `consolidation_model` 同源；全量 `./build.sh --test` 通过后构建、安装并发版。

版本 **1.1.11.75 (115)**。

### v1.1.11.74 — 已吊销的“临时”不再留在 Key 下拉框

**现象**：官网 Service Accounts 里，Legacy 账号已经是 7 把 Key / 0 把 Active；方泽恩账号是 2 把 Key / 2 把 Active。但小组件下拉框仍显示 Legacy 下的“临时、方泽恩、丁雁”三把旧 Key，看起来像还在使用。

**根因**：

- 官网接口实际已经把 Legacy 的 7 把 Key 全部标成 `revoked`，最近请求日志也只使用方泽恩账号的新 Key；旧 Key 没有在计费。
- 小组件保存的 `__Host-console_session` 已过期。17:22 自动刷新请求 `service-accounts` 得到 **401**，旧逻辑把失败和“没有 Key”混成空数组，随后静默回退旧 `availableKeys`，所以已吊销的“临时”一直不消失。

**修法**：

- Key 目录增加 `live / loginRequired / noActiveKeys / temporaryFailure` 状态；只有本次官网 200 响应里的 active、未吊销、未过期 Key 才能进入下拉框。
- 401/403 立即撤下旧 Key、清掉失效控制台会话和已选 Key，并显示“控制台登录已失效”和“重新登录”按钮。
- 429/5xx/断网只在同一会话下沿用上次已验证列表；会话改变后不得显示旧账号 Key。
- CookieSync 记住被 401 拒绝的会话指纹，避免每 5 分钟从 WebKit 磁盘把同一个失效会话重新灌回来；检测到新会话后自动解除。
- 升级时一次性撤下旧版未经状态验证的 Key 缓存；历史花费仍保留在“所有密钥”视图。

**验证**：真实响应 fixture（Legacy 7 把 revoked + 方泽恩 2 把 active）只解析出 2 把；401/403、零有效 Key、临时故障、会话切换、已选 Key 清理均有离线回归。全量 `./build.sh --test` 通过后构建安装、验签并发布 Release。

版本 **1.1.11.74 (114)**。

### v1.1.11.73 — 点「配置」不再出错：副本体检 + 自动修复 + 永远留一个能打开的副本

**目标**：升级之后**不论怎么折腾，只要点一下「配置」，都不再报错，副本一定能用**。

**加的三道保险**：

1. **副本体检**：`install()` 先体检（副本存在 + 启动器非空 + `codesign` 验签通过）再决定跳过还是重建。以前只看 asar 里有没有补丁特征 —— 一个"看着打过补丁、签名已失效"的坏副本会被判成好的直接跳过，于是永远坏着、每次点配置都报错。现在**坏副本点配置就自动重建**。
2. **重建失败也给能用的副本**：万一官方刚更新、补丁还没适配（pattern 对不上），不再让正式路径空着 —— 放一份**官方原版**进去（能打开，只是模型过滤没打补丁），退出码 `2`，App 显示**黄色降级提示**而不是红色失败。
3. **面板体检提示**：设置页后台跑 `codesign` 验签（2 秒，不卡 UI），副本坏了就显示「⚠️ 副本体检不通过……点下面的『配置』即可自动重建修复」，而不是让人对着一个打不开的副本发懵。

**验证**：

- 沙盒里造一个"看着打过补丁、签名已失效"的副本 → 点配置 → **自动重建** → 验签通过、补丁特征在。
- 沙盒完整重建 / 中途 kill / 字节校验失败三条路径都验过：正式路径上的好副本始终不受影响。
- `scripts/test-patch-guards.sh` 护栏 18 → 22 项，全绿。

版本 **1.1.11.73 (113)**。

### v1.1.11.72 — 重建副本改成原子换入，不再出现「已损坏」

**现象**：另一台电脑点「配置」后弹出 **「ChatGPT-Patched 已损坏，无法打开」**，同时设置页里显示「上次配置失败 (1)」，日志是：

```
[14:14:07] 已启动 PID 6756
[14:14:07] ERROR: 已有配置任务在运行中 (PID=5811 START=2026-10-22 14:11:46)，请等待它完成或取消后再试。本次未做任何更改。
```

**根因（两个，都不是配置失败）**：

1. 那条「失败 (1)」来自 **14:14:07 的第二次点击**：14:11:46 那次任务还在跑，互斥锁挡住了第二次点击 —— 锁是防护，但以前把"被挡住"显示成红色失败，用户会以为配置坏了。
2. 「已损坏」来自 **重建进行到一半时去双击了副本**：旧流程是"先把正式路径上的旧副本 mv 成备份 → cp 官方版到正式路径 → 原地改 asar / 编启动器 / 重签"，这一两分钟里 `ChatGPT-Patched.app` 是个半成品（asar 已改、签名没重做），macOS 打开它就报「已损坏」。如果这时任务被取消或关机，半成品还会留在正式路径上，之后一直开不了。

**修法**：

- `patch.sh` 改成**原子重建**：先在暂存目录 `ChatGPT-Patched.new.<时间戳>` 里建好、验签通过，再换入正式路径。正式路径上从此**永远是「旧的好的」或「新的好的」**，没有半成品窗口；失败或中途被杀只丢暂存目录，旧副本纹丝不动。
- 字节校验改为针对**暂存目录那份** asar（沿用全局 `is_patched()` 会去查正式路径 → 永远失败，这是本次改动自己引入又当场抓住的一个坑）。
- 换入前再确认旧副本没在运行（运行中 mv 会把正在跑的程序弄坏）。
- App 侧把"已有配置任务在运行中"从红色失败改成 **[跳过] 另一个配置任务正在运行，不是失败**，并保留用户刚填的 Go Key。
- **配置面板现在认得"正在跑"**：运行状态原本是 `@StateObject` 私有的（退出面板/重开 App 就没有了），现在改成读磁盘上的锁文件（PID + 开始时间）+ 脚本日志尾部 —— 面板一打开就知道有没有配置在跑、进度到哪了，并**禁用「配置」按钮**，不会再出现"点了没反应→再点一次→报失败"。
- 上次配置的退出码落盘，重开界面仍能看到「上次配置成功/失败」。

**验证**：

- 沙盒 HOME 跑**完整重建**：暂存目录构建 → 打补丁 → 完整性重算 → 签名 → 验签通过 → 换入 → 标记写入，全程通过。
- **中途 kill 重建进程**后：正式路径上的旧副本验签仍通过、asar 补丁特征仍在（半成品只留在暂存目录，下次构建自动清理）。
- 失败路径实测：字节校验失败时暂存目录被清理、正式路径旧副本未受影响。
- `scripts/test-patch-guards.sh` 新增 5 条原子重建护栏（暂存构建 / 验签后换入 / 失败只丢暂存 / 字节校验针对暂存 / 换入在验签之后），门禁 18 项全绿。

版本 **1.1.11.72 (112)**。

### v1.1.11.71 — 长会话不再被 429 打断（Codex 侧也补上 ZCode 那套重试）

**现象**：Codex 里的长会话跑一段时间就报 `exceeded retry limit, last status: 429 Too Many Requests`；**同一个账号、同一段长会话在 ZCode 里完全正常**。

**根因**：

- OpenCode Go 网关在上游供应商限流时回 429（正文是 `server_error`），而且是**瞬时**的：实测同一个 Key、同样大小、相隔 3 秒的请求一个 200 一个 429。
- 代理的原生 `/responses` 路径把 429 **原样回给客户端**（只对连接层错误重试）；Codex 客户端收到后又立刻把同一份 1~3MB 的长会话历史重发一遍 → 继续 429 → 报错退出。
- ZCode 走 19110 media guard，那边对 429 重试 5 次、退避 1.5/3/4.5/6 秒，所以 ZCode 看不到这个错 —— 差别只在于**谁负责重试**。
- 连带伤害：429 还会把模型记进 `NATIVE_PROBES`「原生已坏」，之后所有请求改走 chat 桥，而 chat 桥此时同样被限流 → 一串 `502 chat-fallback-failed`。

**修法**：

- 原生路径补 429/5xx 退避重试（429 最多 4 次、5xx 1 次，遵守 `Retry-After` 且封顶 20 秒），**重试发生在还没往客户端写任何字节之前** —— 429/5xx 意味着上游没生成也没计费，重试安全。
- 429 不再切 chat 桥，也不再污染 `NATIVE_PROBES`，避免后续请求被误导去走同样被限流的桥。
- 把 ZCode guard 那套「图片缩到长边 1600 / JPEG q82 + 裁旧文本」搬进代理：请求超过 2MB 默认先瘦身（老图缩放、最近 12 条不动、超过 8KB 的旧文本裁到 2KB），从源头降低触发限流的概率；45MB 的保命逻辑（丢图/丢工具输出）保持不变。

**验证**：

- 代理混沌 60 → 71 例，新增 12 条离线回归（429 重试次数、429 不切桥、不污染探测缓存、Retry-After 封顶、瘦身只动老内容等）。
- 新增 1 条本地端到端：假上游先回 429、再回 429、再回 200，走**真实 HTTP**：上游被打 3 次，客户端拿到 200。
- 影子端口实测 20.5MB 长会话请求：代理内部 34.5MB → 瘦身到阈值内，上游 200。
- 全量门槛 170 例全绿；漂移检查（仓库 ↔ 本机运行副本）全绿。

（首发后即修：丢弃老图时必须**整块换成文本块**，只把 `image_url` 写成占位文字会让上游回 400 —— 已在同版本内修正并重新发布。）

版本 **1.1.11.71 (111)**。

### v1.1.11.70 — 联网搜索换 hosted MCP，推理档位与模型目录不再漂移

**现象**：

- LongCat 2.5 Preview Free、MiniMax M3.1 Flash Free 等免费模型联网时，答案正文里漏出 `<anthropic:function_calls>` 这类工具标记；MiniMax 明明已经拿到搜索结果，却回答“我无法进行实时网络搜索”。
- MiniMax M3.1 Flash Free 在 Codex 选择器里是五档（low/medium/high/xhigh/max），但代理真正读取的档位表里只有 `high` —— 换机器或重建小组件后会退档。
- 模型目录模板停在 9 月 27 日：Step 5 Preview、Beam Free、MiniMax M3.1 Flash Free、Claude Haiku 5.5、Gemini 4 Argon Contributor 这 5 个新模型只存在于本机目录，新装机器拿不到。

**根因**：

- 联网旁路只走 DeepSeek 代搜。网关把 DeepSeek 的工具调用当作正文回填，于是“工具标记”和“无法联网”这类无效结果一起进了用户可见文本。
- 代理读的 `reasoning_registry.json` 由目录生成，但仓库里那份没有随目录更新（运行时那份是新的、仓库那份是旧的），两边长期漂移。
- 模板 `models.json` 与真实目录脱节，`test-model-registry-sync.sh` 只校验“模板 ↔ 档位表”，查不出模板本身缺模型。

**修法**：

- 联网旁路改成 **Exa / Parallel hosted MCP 直搜优先，DeepSeek 代搜兜底**；结果统一清洗 Anthropic 工具标记，并拒绝“无法联网/无结果”这类无效回填。
- 档位表与本机真源对齐：MiniMax M3.1 Flash Free 五档、MiMo v2.5/v2.6 三档、补回 Step 5 Preview。
- 模板补 5 个新模型并修正 3 个 MiMo 档位（45 → 50 个模型），原条目一个不删。
- 档位门禁增加新模型实测档位断言；新增 3 条离线回归（标记清洗 / 拒绝无效结果 / MCP 响应解析），代理混沌 57 → 60 例。

**验证**：

- 隔离端口 19101 实测：LongCat 流式 200（9.4s）、MiniMax M3.1 Flash Free 200（5.5s），正文无工具标记。
- Exa hosted MCP 实测返回带标题 / URL / 发布时间的真实结果；MCP 响应 JSON、SSE 两种形态解析都过。
- 漂移检查（仓库 ↔ 本机运行副本）全绿；`build.sh --test` 全绿。

版本 **1.1.11.70 (110)**。

### v1.1.11.69 — 登录后自动填入 workspace 与控制台会话

**现象**：用户登录 opencode.ai 后，设置页的 workspace 仍为空；手动把 `st_...` 填进“auth Cookie”后状态显示“已配置”，但费用图和按 Key 视图仍不刷新。

**根因**：新控制台已改为只认 `__Host-console_session`（`st_...`），`auth` 不再是必需项。旧代码却仍把 `auth` 当必需 Cookie，并把单框里粘贴的 `st_...` 原样写进 `authCookie`；登录回调也只保存了 session、没保存 workspace，形成“有会话、无工作区”的半截状态。

**修法**：

- 登录成功即可判定已登录：`auth` 或 `consoleSession` 任一存在即可，不再要求旧 `auth`。
- 登录后调用 `GET /console/api/orgs` 自动取得第一个 `wrk_...`；刷新/启动时也会自动补齐。
- 单框按值归类：`st_...` 写入 `consoleSession`、`Fe26...` 写入 `authCookie`、完整 Cookie 头自动拆分、workspace URL 自动提取 `wrk_...`。
- 启动时迁移历史上误存进 `authCookie` 的 `st_...`；状态文案和输入框改为“控制台会话”。
- 新增凭据归类与 workspace 列表解析回归，进入 `build.sh --test`。

**验证**：实测同一 `st_...` 会话访问 `go/status`、`service-accounts`、`usage/cost-by-day` 均 200；本机 `/responses` 200；全量门槛与 Release 资产 sha256 校验见发版结果。

版本 **1.1.11.69 (109)**。

### v1.1.11.68 — 修「下载包包含外部路径引用」误拒（66 无法升级到 67）

**现象**：另一台电脑停在 1.1.11.66，检查更新提示
`下载包包含外部路径引用（agent-vision-toolkit/vision_proxy.py），已放弃安装`，无法升级到 67。

**根因**：66 新增的更新包安全校验把任意包含该相对路径的脚本都当成“外部路径”。
而 `ensure-relay.sh` 里这句是**合法的旧服务收口兜底**（只杀本机 `$HOME` 下的旧进程），
结果旧版更新器把正常新包拒了。

**修法**：

- 更新器只拦截真正的开发工作区绝对路径（`$HOME/Desktop/`、`/Library/Project/`），不再按相对段或旧服务名判断。
- `ensure-relay.sh` 把旧服务目录与入口拆成变量拼接，既保留旧服务收口，也让仍停留在 66 的机器不会再次误判。
- 新增 `scripts/test-release-safety.sh` 进入门槛：锁定“更新器不误拦旧服务收口”与“包内无 contiguous legacy path”。

**验证**：三项安全断言通过；本机构建、签名、真实请求与 Release 资产回拉校验见发布结果。

版本 **1.1.11.68 (108)**。

### v1.1.11.67 — 修「更新时 config.toml 写入失败或为空」的提前退出

**现象**：另一台机器（`/Users/qiqi`）点「配置」后，`models.json` 已生成 43 个模型，随后立刻报
`ERROR: config.toml 写入失败或为空`，配置中断、退出码 1。

**根因**：1.1.11.66 新增的“写后校验”放错了位置——被放在生成 `config.toml` 的步骤**之前**。
更新模式里只要旧 `config.toml` 缺失或为空，校验就先失败，根本没有走到生成逻辑（`models.json` 已生成，
所以日志看起来像卡在配置阶段）。

**修法**：

- 校验移回生成之后；缺失/空 config 会从模板生成完整配置，已有配置继续保留并只更新模型、base_url 与凭据。
- 写入改为同目录临时文件 + `fsync` + `os.replace` 原子替换，失败不会留下半截配置。
- Python 的真实异常（权限、模板、编码等）会写进安装器日志，不再只报“为空”。
- 新增离线回归 `scripts/test-config-generation.sh`：覆盖配置缺失、配置为空、已有配置三种更新路径，进了 `build.sh --test` 门槛。

**验证**：三条隔离路径全部通过；本机全量门槛与 Release 资产 sha256 回拉校验见发版结果。

版本 **1.1.11.67 (107)**。

### v1.1.11.66 — 全面审计：配置不再假成功、旧服务彻底退场、更新链自验

**现象**：点一次「配置」后 Codex 报 `401 This API key has expired`；手动换 Key 后恢复，
但 19100 实际仍由 9 月的旧 `agent-vision-toolkit` 服务占着，新版 `agent-relay` 没有接管。

**根因（四层叠加）**：

1. 迁移步骤在 Key 落盘**之前**执行，自检读到的仍是上一把 Key；401 后自动回滚到旧服务。
2. 迁移脚本用旧 env 覆盖新 env、用旧日志覆盖新日志，导致“新 Key 已写入”也可能被冲掉。
3. `ensure-relay` 启动后只验端口，不验监听者；健康检查和看护也只看端口，旧进程被当成健康。
4. 安装器即使代理/副本失败仍以 0 退出，界面显示“配置成功”；静默更新的版本判断把
   “必须等于目标版本”写成了“不能比目标更新”，正确安装包会被拒绝。

**修法**：

- **顺序**：90-proxy 先把本次 Key 写入新 env，再迁移旧身份；85 预检只报告，不提前停旧服务。
- **不覆盖用户数据**：迁移只在目标缺失时复制日志/缓存；新 env 一律不覆盖；成功后写迁移 marker，重复配置幂等。
- **无缝切换**：端口被旧服务占用时，先在备用端口启动新实例并探活，通过后才停旧服务并切回 19100；
  未知进程占端口则明确失败，绝不杀陌生进程。
- **监听者校验**：`ensure-relay`、健康检查、看护、主 App 状态统一要求监听命令包含
  `~/.local/share/agent-relay/relay.py`；旧 `com.agent-vision-toolkit.proxy` 会被精确退场并保留 plist 备份。
- **上游 Key 探针**：配置/手动静默自检发一条 8-token 请求；401/403 判失败，5xx 只提示上游临时故障，
  不再把网关抖动误报成 Key 失效。安装器关键项失败返回非 0，App 还会二次核对代理与副本状态。
- **安装器安全**：不再每次配置都覆盖 `AGENTS.md`；纯 DeepSeek 模式不会被“代理未启动”误判；
  备份目标已存在时不覆盖；默认模型/记忆模型只从真实可用列表挑。
- **更新链**：版本比较收敛到 `AppVersioning`（新增离线用例）；下载包必须**等于** Release 目标版本、
  bundle id 正确、`codesign --verify --deep --strict` 通过；解压/验签有超时；替换脚本失败会用旧版回滚并
  保留 `.bak-<旧版本>`。旧 ZIP 误拒（永远装不上同一个新版）已修。
- **模型档位**：`reasoning_registry.json` 与 `models.json` 对齐（MiMo 2.6 两档只保留 high；
  移除不在 Go 列表的旧 Zen 项），配置末尾立即 `--sync-derived` 重算代理档位与桌面滑杆。
- **密钥缓存**：`auth.json` 支持新版嵌套 `{"opencode-go":{"key":...}}`；env 的当前 Key 优先于
  App Group 旧缓存；Keychain 保存失败不再留下“界面已换、实际仍旧”的假象。
- **稳健性**：健康检查只读代理日志尾部 512KB（原来整文件读，几十 MB 会卡界面）；控制台 429/503
  自动退避重试一次；自然月窗口按最大日期与北京日界对齐（修复“多/少一天”）；月度重置兜底改按日历加月。

**验证**：

- `./build.sh --test` 全绿（含新增版本判定、auth.json 解析、迁移顺序/不覆盖、备用端口切换、
  安装器安全、自然月窗口等用例；漂移检查也通过）。
- 本机真机：旧服务退场，`launchctl` 只剩 `com.agent-relay`；19100 监听者为
  `~/.local/share/agent-relay/relay.py`；`/v1/responses` 实测 200。
- 发布资产回拉后对比 sha256。

版本 **1.1.11.66 (106)**。

### v1.1.11.65 — 老机器「配置了没效果」：升级前自愈 + 端口占用识别

**现象**：一台很早以前配置过的机器，更新了很多个版本后点「配置」不出效果（旧机器不方便现场排查）。

**查到的两个真实断点**：

1. **改名迁移从来没被调用过**。10/06 把 `agent-vision-toolkit` 改名成 `agent-relay`，
   `migrate-to-agent-relay.sh` 写好了（含自动回滚），但搜遍安装流程——**零个调用方**。
   老机器上旧 label `com.agent-vision-toolkit.proxy` 可能还活着并**继续占着 19100**。
2. **"端口有响应"被当成健康**。`ensure-relay.sh` 的探活只看 `curl` 有没有响应：
   旧进程占着端口 → 判定"代理已在运行" → 直接 `exit 0` → 安装器刚同步的新代码**根本没被加载**。
   这就是"文件都更新了、配置也提示成功、跑的还是老逻辑"的机制。

**修法**：

- 新增 `setup/steps/85-preflight-heal.sh`（在 Key 读取之后、代理安装之前跑）：幂等地
  ①停掉改名前的旧 `launchctl` 任务并摘下 plist（备份 `.bak-legacy`）
  ②旧安装目录还没迁移过 → 调用迁移脚本
  ③体检 19100 的占用者，认出非预期进程就报警
  ④统计 `/Applications` 里的旧版备份（只报告，不删，留作回退）。
  **只清运行时状态，绝不删用户数据**（会话 / 配置 / Key 全不动）。
- `ensure-relay.sh` 的探活加一道 `port_owned_by_relay`：端口通但进程不是从 relay 目录起的
  → 判定"不是我们的"并**强制接管**，不再静默跳过。

**验证**：
- 新增回归用例 ⑥：先用一个真 socket 占住端口并回 401（模拟旧任务），再跑 `ensure-relay.sh`
  → 必须输出「不是 agent-relay 的进程」并强制接管。修复前这条会误判"已在运行"。
- 真机复跑同场景：正确识别外来占用 ✅。
- 本机跑预检脚本：识别出"19100 由代理占用（正常）"与"5 个旧版备份"，无副作用。
- 全量门槛全绿（含代理生命周期 8 项）。

**给那台机器的操作**：装这个版本 → 点一次「配置」即可。不需要重装系统或清数据；
预检会在代理启动前把旧任务收敛掉。

版本 **1.1.11.65 (105)**。

### v1.1.11.64 — 修「App 更新了、磁贴不刷新」（LaunchServices 死记录）

**现象**：装完新版 App，主面板数据是新的，桌面磁贴却停在上一次的时间（截图实拍：App 显示 15:44，磁贴还挂在 15:39），不重启电脑就一直不动。

**根因（chronod 日志实拍）**：

```
reload: failed with error WidgetArchiver.ValidationError.bundleStubNotSupported
  "Bundle version did not match; LaunchServices DB may need to be rebuilt"
→ Reload failed; next attempt due at 16:50:16     ← 重试被推到一小时之后
```

打包过程会把 app 复制到 `build/staging`、`build/staging/dmg`、`dist/` 各一份，
系统为这些**临时路径**也建了 LaunchServices 登记；构建结束目录被清掉，登记就成了
**死记录**（指向已经不存在的旧副本）。chronod 渲染磁贴时解析到这些死记录 → 判定
"版本不匹配" → 拒绝刷新并把重试推后一小时。所以"只要重装 App 就会这样"，
而重启电脑能好（chronod 重来、丢掉旧解析）。

**修法**：构建流程收尾时重新登记 `/Applications` 里的真身，并重启 `chronod`
让它丢掉旧解析缓存（`lsregister -u` 对"路径已不存在"的记录无效，这是唯一能清掉死记录的办法）。
构建中间产物那几处也顺手撤销登记，减少死记录产生。

**验证**：修复前后对比 chronod 日志 ——

```
修复前：reload: failed … bundleStubNotSupported → next attempt due at 16:50
修复后：Task [19] Reload success
        Task [28] Reload success
        Task [32] Reload success
```

连续三次渲染成功；磁贴数据文件本身就是新的（`widget_snapshot.json` 时间戳与主 App 一致），
之前只是被系统拒绝渲染。

**同版另两项**（1.1.11.63 的内容一并带上）：
- 磁贴时间线不再"一出生就过期"：以前下次刷新算「快照时间 +2 分钟」，快照一旧就落在过去
  → `timelineExhausted` → 被丢进预算队列。现在只按「现在 + 15 分钟」算，永远指向未来。
- 5 分钟刷新循环从**主窗口视图**搬到 App 级 `UsageScheduler`：关窗口也继续刷，
  并在系统唤醒时补一轮（以前关窗口就停、只有重启电脑才恢复）。

版本 **1.1.11.64 (104)**。

### v1.1.11.63 — 修「磁贴小组件不重启电脑就不刷新」

**现象**：桌面上的磁贴小组件停住不动，必须重启电脑才恢复刷新。

**根因（chronod 日志实拍）**：

```
Not checking cache (timelineExhausted)
entry count: 1
date range: 15:34:48 … 15:34:48     ← 起点=终点，时间线一出生就过期
```

小组件把下次刷新时刻算成「快照时间 + 2 分钟」。**快照越旧，这个时间越落在过去** ——
交给 WidgetKit 时已经是"已耗尽（timelineExhausted）"，系统就把它丢进预算队列往后拖，
表现就是卡死、只有重启电脑（chronod 重来）才恢复。偏偏"数据已经旧了"正是最该刷新的场景，
逻辑正好反过来了。

**修法**：刷新时刻只看「当前时间 + 固定间隔」，永远指向未来（`WidgetTimeline.nextRefreshDate`）；
间隔从 2 分钟调到 15 分钟 —— WidgetKit 每天只给几十次刷新，2 分钟一次会被限流成更长的间隔，
15 分钟既够及时又不烧光预算；主 App 在跑时另有推送（`reloadTimelines`），这只是它没跑时的兜底。
新增离线用例 ⑱ 把"刷新时刻必须永远在未来、不许一出生就判已耗尽"钉死（含边界）。

**附带修掉一个更严重的**：5 分钟刷新循环原来挂在**主窗口视图**上，关窗口就停、
只有重启电脑（App 自启并开出窗口）才恢复 —— 这是"必须重启电脑"的另一半原因。
现在循环搬到 App 级 `UsageScheduler`（和代理看护同一模式），跟窗口生死无关，
并在系统唤醒时补一轮；窗口那边的定时器只负责把新快照读回界面，不再重复打接口。

版本 **1.1.11.63 (103)**。

### v1.1.11.62 — 柱状图不再"爆表" + 把两行常驻说明收进 ⓘ

**① 爆表**：柱状图 Y 轴上限被**写死成 $6**（`min(max(top, 2.5), 6.0)`）——
单日超过 $6 的柱子直接冲出图外（10/15 实际 $7.05，就是截图里那根顶到天花的柱子）。
金额本来就会随用量增长，不该有固定天花板。

现在规则收敛到数据层 `ChartAxis`（离线门禁可测）：下限 $2.5（小用量别拉太高）、
上限 = `maxDaily × 1.2` 向上取整到 0.5 的倍数（永远留白）、**没有上限**。
实测映射：$4 → 轴 $5；$7.05 → 轴 $8.5；$120 → 轴 $144。新增用例 ⑰ 把"不许有天花板"钉死。

**② 常驻文案**：图表下面永远挂着两行长文——

```
明细已补齐；28 天官方没有请求日志（保留期外/未记录），只能看总额
各 Key 相加之和不等于总额：… 差额 $31.40
```

它们描述的是**官方数据的永久限制**（30 天保留期外的明细永远补不回来），不是故障，
却长得像报错、天天占版面，看着让人以为坏了。现在合并成一行小字 + ⓘ：

```
ⓘ 部分天的官方明细未保留（不影响总额）
```

鼠标悬停才展开细节（多少天、差额多少、为什么）。仍有问题时（真要补明细）照样显示橙色进度条，不受影响。

版本 **1.1.11.62 (102)**。

### v1.1.11.61 — 修「用了多少钱不刷新」：上游把 cost-by-day 的小时桶改坏了

**现象**：小组件顶部的金额和柱状图停在旧值，怎么刷新都不动（实测界面 $2.22，官网同一时刻已经 $3.48+）。

**根因（上游改接口 + 我们把它当致命）**：官网 `usage/cost-by-day` 的 `bucket=hour` 参数被改坏 ——
带它**必回 500**（实测 5/5 失败，每次耗 16 秒才断；去掉参数或换 `range=30d` 都是秒回 200）。
而它是 `fetchConsoleAPI` 里的第一个 `guard`：一挂就 `return nil`，整轮刷新被放弃、保留旧快照。
于是每 5 分钟重试一次、每 5 分钟失败一次，金额永远不动（日志里那句
`新控制台 usage/cost-by-day HTTP 500 → 保留旧快照`）。

**修法（三层候选 + 非致命）**：

1. `cost-by-day` 改成依次尝试 `range=30d&bucket=hour` → `range=30d` → 无参数，
   取第一个能解析出天数的口径；小时桶恢复后会自动用回（它最准，能按北京时间精确重分桶）。
2. 三种口径全挂也**不再放弃整轮**：`request-logs`（今天整天窗口 + `usage/models` 对账）
   才是今天和近 30 天的真源，它活着这轮就该继续。真的一条数据都没拿到才保留旧快照。
3. 候选口径与"取第一个可用"的逻辑收敛到 `UsageRows`（纯数据层），离线门禁能直接断言
   "兜底链必须存在" —— 这次事故就是首选口径一挂、刷新被整体放弃。

**实测**：
- 复现：`bucket=hour` 5/5 → 500（16s/次）；`range=30d` / 无参数 5/5 → 200（1~3s）。
- 同日对账：官网 request-logs 今天 $3.48（1000 条截断）vs 小组件 $2.22，确认落差。
- 新增离线用例 ⑮（兜底链：首选可用时不白打、挂了要往下兜、全挂返回 nil 不清空界面）
  与 ⑯（按天口径解析）。
- 全量门槛全绿；真机验证见发版说明。

版本 **1.1.11.61 (101)**。

### v1.1.11.60 — 修「stream closed before response.completed」无限重连 + 压缩永远走不完

**现象**：大线程（请求体 40MB+）里切模型或压缩时，Codex 反复显示
「正在重新连接 1/5…5/5」＋「stream disconnected before completion: stream closed before
response.completed」，「正在压缩上下文」永远转不完。

**根因（一行 socket 超时用法）**：`_send_response_sse` 为了判"上游空闲"用了
`sock.settimeout(5)` + 读超时。但 CPython 的 socket **文件对象**超时一次后会永久作废
（SocketIO 打上 `_timeout_occurred` 标记），之后每次读都直接抛
`OSError: cannot read from timed out object`。这个异常没被捕获，从流内部炸出去 ——
终止帧没发、连接被掐，客户端只能看到"stream closed"，然后重连、重发、再炸。日志里
**210 次**，最早 2026-10-06。大请求时上游"思考"超过 5 秒是常态，所以几乎必撞。

**修法**：
- 空闲判定改用 `select` 等可读（TLS 缓冲用 `sock.pending()` 兜住），不再碰 socket 超时；
  "空闲到点且内容完整就收尾 / 没完整就继续等 / 连续空闲 24 轮才判失败"的设计原样保留，
  而且这次是真的能工作（以前第二轮读就崩，根本轮不到"继续等"）。
- 读路径任何超时 / `OSError` 一律按"流结束"收尾，交给既有的终止帧合成逻辑补
  `response.completed` 或 `response.failed` —— 绝不再出现"没终止帧的裸断流"。
- 空闲轮加一行日志（第 N/24 轮），下次从日志就能看出上游是不是在沉默。

**实测**：
- 真 socket 回归（走 `makefile()` 文件对象层，与线上同一层）：沉默一轮后继续发数据 → 流正常走完；
  旧写法在同一条路径上必然抛 `cannot read from timed out object`。
- 40MB 流式复放（真实线程历史）→ HTTP 200 · 55 帧 · `response.completed`；错误计数停在 210 不再增长。
- 真机冒烟 7/7 绿（四家族 + 跨模型历史 + GPT 5.6/6 reasoning）。
- 全量门槛 **155 用例**全绿（终止帧修补 12 → 13，新增真 socket 用例）。

版本 **1.1.11.60 (100)**。

### v1.1.11.59 — 跨模型历史切到 GPT：把上游真正在拒的三类形状全部剥掉

上一版（1.1.11.58）只处理了 `reasoning.content`，真机复放发现还有三类被拒，这一版按实测逐条修完。

**真机复现链路**（用你那条 2000+ 条历史的线程复放，每次只把上一层错误消掉，直到 200）：

| 报错 | 真实原因 |
| --- | --- |
| `input[158].content: array too long` | 第三方把可见推理写成 `reasoning_text` 数组，而 GPT 输入侧该字段最大长度 0 |
| `input[2522].id: 'fc_…' Expected 'ctc'` | apply_patch 把 `function_call` 改写成 `custom_tool_call` 时留下了旧 id 前缀 |
| `Item with id 'rs_…' not found` | 网关 `store=false` 从不持久化，任何回放的历史 id 都无法解析 |
| `invalid_encrypted_content` | 第三方写的那份"加密态"只有 38 字节占位（`c6911d90-…-0`），GPT 解不开 |

**修法**（全部先实测、后落码，不猜）：

1. **reasoning 一律只留 summary**：`content` 的文字折进 `summary_text`，然后连同 `signature`、`id`、
   `encrypted_content` 一起摘掉；什么都没剩下的整条丢弃。八个模型（gpt-6/gpt-5.6/deepseek/muse/mimo/glm/kimi/space-bunny）
   实测 summary-only 全部 200，而 id+加密块在 GPT 上是 400。
2. **id 前缀按条目类型校正**（不是按 id 原本长什么样）：`function_call`/`_output` → `fc`、
   `custom_tool_call` → `ctc`、`custom_tool_call_output` → `ctco`、`reasoning` → `rs`、
   `tool_search_call` → `tsc`、`tool_search_output` → `tso`、`message` → `msg`。
   复合 id（`rs_a:rs_b`）取首段并归一，处理后幂等。
3. 清洗挂在**所有上游请求的公共入口**，GPT 5.6 Luna、GPT 6 Luna、以及以后任何 GPT 型号一并生效。

**实测**：用你那条线程真实的 2022 条历史（373 条跨模型推理、851 个待校正 id、87 条 apply_patch、2 条工具搜索）
复放 → **HTTP 200 · status=completed · 有正文**。冒烟 7 项全绿，代理回归 57 条，全量门槛 **150 用例**。

版本 **1.1.11.59 (99)**。

### v1.1.11.58 — 模型目录不再被临时漏列清掉 + GPT 家族 reasoning 历史兼容

**现象**：官网配额表偶尔漏列模型，或 `models.json` 被覆盖后，Codex 选择器里的模型会突然消失；
另一个会话从其他模型切到 GPT 6 Luna 后固定 400：`Invalid 'input[158].content': array too long`。

**根因**：目录同步把“本轮官方表没列”直接等同于“模型下架”，即使已有 12 小时保护，也没有
last-known-good 文件可在目录被外部覆盖后自愈；跨模型历史里的 `reasoning.content` 又把第三方
`reasoning_text` 数组原样发给 GPT Responses，而该输入字段最大长度是 0。

**修法**：
- `model_discovery.py` 每轮保存目录基线；`models.json` 空/损坏/漏行时自动恢复并把显式条目恢复为
  `visibility=list`。只有**实时官网抓取有效**且模型连续缺席满 12 小时才移除；抓取失败或走缓存
  只观察不删，官网重新出现立即清掉缺席计时。日志统一为 `catalog add/restored/observe/remove`。
- `toolfix.py` 新增统一 reasoning 历史清洗：`content[].reasoning_text` 合并进合法 `summary_text`，
  删除 `content` 和跨模型不可验证的 `signature`，保留 `id / summary / encrypted_content`。
  该清洗位于所有上游请求的公共入口，覆盖 GPT 5.6 Luna、GPT 6 Luna 及未来全部 GPT 模型。
- 真机冒烟顺带核到上游第二条规则：reasoning 的 `id` 必须以 `rs` 开头，否则
  `Invalid 'input[0].id' … invalid_value`（连 content 都还没轮到校验）。清洗里一并摘掉不合规 id，
  管线顺序改为「先清洗后过滤」，避免被网关的 `rs_`/`:` 整条丢弃规则抢先。

**回归**：目录新增 4 个边界用例（11h59m/12h01m、无效抓取不删、空目录自愈、重新出现清计时）；
请求侧新增 6 个 reasoning 用例（GPT 6 同形状、GPT 家族公共路径、encrypted 保留、空条目、跨模型回放、
非 `rs` id 校正、管线顺序）。策略 golden 与 SSE golden 原样通过，全量 144 用例绿。

版本 **1.1.11.58 (98)**。

### v1.1.11.57 — 悬停提示不再"只填一半"：存量条目也归一化（顺手修掉提前 return）

**现象**：上一版说好悬停提示统一成中文一行，实际只有 4 个（这两天新加的）是中文，另外 **33 个仍是旧的英文样板**
（`OpenCode Go model (gpt-6-luna), routed via opencode.ai Zen/Go proxy. auto-discovered 2026-09-24`），
选择器里两种风格混着 —— 看起来像"只填了一半"。

**根因（两处，缺一不可）**：

1. `normalize_descriptions` 只挂在两个地方 —— 缓存文件（`save_cache`）和**本轮新建的条目**（`build_entry`）；
   写 `models.json` 的主流程从来没调用它，所以存量条目永远保持旧文本，只有新模型才拿到中文一行。
2. 主流程末尾还有"没有新增、没有剪枝就 **提前 return**"的短路 —— 即使补上归一化，只要这轮没有新模型，
   也会直接返回不写盘，"只有描述需要修"这种情况永远修不好。

**修法**：主流程每轮对 `to_keep + to_add` 跑一次 `normalize_descriptions`，并把归一化条数计入"有变化"，
不再提前返回。新增回归锁 `t_sync_normalizes_all_descriptions`：种两个旧英文条目 → 跑一轮 sync →
断言一个英文样板都不剩、且格式是「显示名 · Go · 上下文 … · 档位 …」（代理测试 19 → 20 条）。

**实测**：本机 17:55:40 跑 `model_discovery.py --sync` → 日志 `description normalized for 38 models`，
38/38 全部中文一行，且档位照各模型真实支持列：`GLM-5.1 (Go) · 上下文 204K · 档位 high/max`、
`Qwen3.7-Max (Go) · 上下文 1M · 档位 high`、`Space-Bunny-Free (Go) · 档位 low/medium/high/xhigh/max`。
（要看到新提示需重启副本 —— Codex 只在启动时读 `models.json`。）

版本 **1.1.11.57 (97)**。

### v1.1.11.56 — 模型悬停提示改中文一行（顺手修掉历史残字）

Codex 把 `models.json` 里每个模型的 `description` 当**悬停提示**显示 —— 而它一直是发现脚本写的英文样板
（`OpenCode Go model (x), routed via opencode.ai Zen/Go proxy. auto-discovered <日期>`，10 个老条目还带被截断的残字
`…proxy. n`），于是模型列表里每个模型都挂着一个信息量很低的黑框。现在改成**中文一行**：

```
Claude-Haiku-5.5 (Go) · 上下文 1M · 档位 low/medium/high/xhigh/max
LongCat-2.5-Preview-Free (Go) · 上下文 1M · 档位 high
```

数据全部取自模型条目自身（`display_name` / `context_window` / `supported_reasoning_levels`），不额外请求任何接口；
发现脚本每轮结束会**统一归一化**（新模型 + 老条目一起），所以以后不会再有英文样板或残字。

版本 **1.1.11.56 (96)**。

### v1.1.11.55 — 收尾三件：密钥面板说人话 + 429 也重试 + 仓库 tag 修正

- **密钥面板不再误导**：「他人密钥，只能看到缩写」→「**官方只在创建时展示完整值，这里只能看到缩写**」；
  三个灰掉的「使用此 Key」换成 **「去官网新建」**（直接打开 `https://opencode.ai/console/<workspace>/service-accounts`）。
  事实依据：官方只给 `tokenHint`（`sk-9MrTZhJoAktG…`），我们自己的 Key 也一样，跟"本人/他人"无关。
- **429 纳入桥路重试**：免费模型被上游限流时回 429（实测 `step-5-preview-free` 4/4 组合都 429），
  现在和 403/5xx 一样退避重试（上次这行因脚本引号写错没应用）。
- 仓库侧：`main` 推送 + tag 修正（1.1.11.54 的 tag 曾落在上一个提交）。

版本 **1.1.11.55 (95)**。

### v1.1.11.54 — 修「清掉 DeepSeek Key 后直连模型还在 + 那格自己冒出 Key」+ 三个新模型适配

**① DeepSeek 那条线的根因（一行代码）**：`setup/steps/70-defaults.sh` 里 DeepSeek 那格为空时
`BEARER="$GO_KEY"` —— 把 Go Key 写进了 `experimental_bearer_token`。后果有两个：
① 配置页读同一行 → 把**中继占位凭据**当成"你的 DeepSeek Key"显示出来（"莫名其妙多了个 key"）；
② `HAS_DS` 被误判为真 → `60-models.sh` 的"按 Key 过滤"失效 → **清掉 key 后官方直连模型仍留在下拉框**。
现在改成写**可识别的占位** `sk-relay-placeholder`（中继会把 Authorization 换成真实 key），
并在三处（20-keys 读回、CodexInstaller.existingDSKey、HealthCheck.readDeepSeekKey）把这个占位**一律当"未设置"** →
直连模型会被正确剔除、那格也真的能清掉。

**② 三个新模型的适配**：`claude-haiku-5-5`（**messages 桥**，实测普通/工具/流式全 200 ✅）、
`step-5-preview-free`、`cat-jam-free`（chat 桥）三条策略已进表；模型表与推理档位注册表本来就有。

**③ 桥路重试加固**：实测网关把"瞬时不可用"用 **403** 表达、免费模型限流用 **429** —— 两种都纳入退避重试
（以前只重试 5xx，于是 cat-jam 撞一次 403 就直接给用户 502；现在实测它 4/4 组合全 200）。
部署门禁里去掉 muse（其 403 是账号侧免费额度用完，仍由代理单测覆盖）。

版本 **1.1.11.54 (94)**。

### v1.1.11.53 — 副本维护两处加固：Xcode SDK 编译回退 + 启动器强制 zh-CN

**① 修「26.930 重建变砖」的根**：patch.sh 编译启动器时改用 **Xcode 的 SDK**
（`DEVELOPER_DIR=/Applications/Xcode.app/... xcrun --sdk macosx --show-sdk-path` + `-isysroot`）。
起因：本机 CommandLineTools 的 SDK 坏了（`libSystem.B.tbd: unknown architecture`），clang 链接必然失败 →
旧逻辑只能回退预编译启动器（26.930 那次副本"可能已损坏"正是这么来的）。现在只要装了 Xcode 就能正常编译。

**② 启动器注入 `--lang=zh-CN` + `--accept-lang=zh-CN,zh;q=0.9`**，并在重建后自动往副本的
`Local State` 种一份 Chromium locale。**实测结论**：这个 app 的界面语言**完全来自服务端账号偏好** ——
`--lang` 已确认传进进程参数（`ChatGPT.bin … --lang=zh-CN`）界面仍是英文；profile 里翻遍
`Local Storage`/`Session Storage`/`IndexedDB` **零个**语言字段；我种的 `intl.app_locale` 重启后被 app 重置为 `null`。
所以**离线启动回退英文属上游行为，本地无解**（官方仓库 #24741「i18n is disabled by default」、#48028/#46206 同类问题一堆）；
实用绕过是**启动时联一下网**，语言即切回中文。**语言相关的改动是"钉住 Chromium 层"，不改动也不会坏事。**

版本 **1.1.11.53 (93)**。

### v1.1.11.52 — 修「浏览器登录自动获取」失效 + 小组件默认静默自动更新

**① 自动填充为什么失效（上游 9 月新控制台的连带伤害，三条独立问题）**
- **workspace 永远填不上**：登录页已变成 `/console/login`，登录后地址是 `/console/<wrk_…>/…`，而解析代码只认旧格式 `/workspace/`→ 一律返回 nil → 后面拉密钥直接 bail，**三个空一个都不填**。现在改成按 `wrk_` token 扫，新旧地址都认。
- **凭据（`__Host-console_session`）从来没存**：登录回调只存了 `auth`，面板第三格（workspace 凭据）因此永远为空、费用图也起不来。现在登录时一起存。
- **Go Key 完整值拿不到了**：新控制台页面成 SPA 空壳（实测 1565 字节、无内嵌数据），JSON 接口只给 `tokenHint`（`sk-9MrTZhJoAktG…`），试了 4 个 reveal 端点全 404 → 官方改成「创建时一次性展示」。现在改走新接口列名字/校验，并**明确提示手动粘贴，绝不覆盖已存 Key**。

**② 小组件默认静默自动更新**
`UpdateChecker` 本来就有"下载 → 校验 → 脱离脚本替换 → 重启"的完整链路，只是要手动点。现在：默认开启（`silentAutoUpdate`），App 启动即挂 6 小时循环，发现新版本**自动下载替换重启**；每一步写 `~/Library/Logs/opencodego-update.log`；可在设置里关掉。

版本 **1.1.11.52 (92)**。

### v1.1.11.51 — vision_proxy 正式改名 agent-relay（中继站）

它早就不只是"视觉代理"了：模型名归一、路由策略、responses⇄chat⇄messages 协议互转、请求体减肥、
搜索边车、工具修补、推理钳制、生命周期守护 —— 共 5,397 行 / 14 个模块。这次做的是**改名迁移**
（不是重构，逻辑一行没改）：目录 `agent-vision-toolkit → agent-relay`、入口 `vision_proxy.py → relay.py`、
launchd label `com.agent-vision-toolkit.proxy → com.agent-relay`、env 变量 `VISION_* → RELAY_*`、
日志前缀 `[vision-proxy] → [relay]`；旧目录/旧入口**原地保留**并做成转发，随时可 `--rollback`。

验证：改名后代码先在 **19101 影子实例**跑通四家族+跨模型历史冒烟（全程不碰 19100）→ 再切换；
切换脚本自带"端口探测 + 真机请求自检"，失败自动回滚；切换后四家族冒烟六项全过、`launchd = com.agent-relay`、
日志已是 `[relay]`。顺带修了三个真问题：`RELAY_MUSE_*` 的旧名兜底映射、MCP 搜索脚本的 env 路径兜底、
以及门禁漏检 `Resources/codex/scripts/*.sh`（迁移脚本自己就栽在 `$VAR（` 上）。

版本 **1.1.11.51 (91)**。

### v1.1.11.50 — 重建小组件不会再搞坏 Codex 副本（双修复固化 + 门禁）

**现象（2026-10-03 14:18）**：官方升级到 **26.930.31730** 后，自动重建的 Codex 副本双击报
「应用程序可能已损坏或不完整」；手工补回主可执行文件后又**启动即崩**（`Failed to get integrity` FATAL）。
当天把副本救回来了，但**修复脚本只落在本机 `~/.codex/picker-patch/`**，仓库里的 `patch.sh` 落后 **86 行**——
而安装器的 `sync_newer_file` 是「内容不同就用包里的」，等于**你下次重建/点配置就把修复冲掉，下次官方升级再坏一次**。

**根因（两个独立缺陷叠加，缺一不可）**：

1. clang 因本机 CommandLineTools SDK 损坏链接失败（`ld: tapi error … unknown architecture`），旧脚本
   不检查产物就继续签名收尾 → `Contents/MacOS/ChatGPT` 根本没生成。注意 **`codesign --verify` 照样通过**
   —— 它不校验主可执行文件是否存在/非空，所以"签名过了"骗过了原来的收尾逻辑。
2. 26.930 起 Electron（≥154）框架摘要校验变成 **fail-closed**：bundle 内容一改，框架
   `__DATA_CONST,__asar_integrity` 槽位里的 32B 摘要必须同步，否则 `Failed to get integrity` 直接 FATAL
   （旧版这里是 fail-open，所以这个坑今天才第一次露头）。

**修法**：

- **把线上修复同步回仓库**（仓库是唯一真源，安装器按内容覆盖）：clang 产物**非空**校验 → 失败自动回退
  预编译 `launcher-universal`；签名前硬校验 `[ -s "$bindir/ChatGPT" ] || exit 1`（旧 `-x` 会放行 0 字节空壳）；
  新增第 4 步自动同步框架摘要。
- **新增门禁** `scripts/test-patch-guards.sh`（4 条静态护栏 + 5 个行为用例：clang 失败必回退 / clang 可用走编译 /
  启动器彻底缺失必中止不留半成品 / 软链重指且幂等 / 无软链不主动创建），已进 `build.sh --test` ——
  以后谁把脚本改回旧版，**打包当场红**。
- 重建收尾顺手维护 `~/.local/bin/codex` 软链（26.930 把 CLI 挪到 `Contents/Resources/codex-cli/bin/codex`，
  旧软链悬空会断手机端 ccpocket 桥）。
- 手册补 **§33**（现象 / 定位命令 / 四步修复 / 三条验证标准），并把安装副本从 9/1 的旧版同步到最新（346 → 451 行）。

**验证**：门禁 12 项全绿；副本侧静态复核 —— 仓库与线上 `patch.sh` 逐字节一致（`cmp`）、
`patch.sh --status` = `26.930.31730 (patched)`、`codesign --verify --deep --strict` 通过、
**按 Electron 算法独立复算框架摘要与槽位逐字节一致**、14:32 修复后无新增崩溃报告。

版本 **1.1.11.50 (90)**。

### v1.1.11.49 — 「今日」被写错一次就永久锁死 → 现在能被整天日志窗口重算

**现象（2026-09-30 02:29）**：过了 0 点，「今日模型」变成 **$2.29**，而今天实际远没有花这么多；
**怎么刷新都不动**。快照里看得很清楚：

| 格子 | 金额 | 说明 |
|---|---|---|
| 9/29（昨天） | **$2.2893** | 昨天全天，正常 |
| 9/30（今天）「所有密钥」 | **$2.2905** | ← 被写成了昨天的整天数（按模型明细与 9/29 几乎逐位相同） |
| 9/30（今天）「按 Key」 | $0.5044 | 这份是**对的** |

拿控制台接口对账：`request-logs` 今天 0 点至今 **$0.5102**、`cost-by-day&bucket=hour` 按北京时间
重分桶 **$0.5463** —— 都远小于 $2.29，**这个数是错的**（不是"今天真花了 2.29"）。

**根因**（两层）：
1. 半夜某次抓取把**昨天整天的数**写进了今天那一格；
2. 更麻烦的是它**永远回不去** —— 合并规则 `UsageMerge.pickDay` 是「只增不减」（旧的比新的大 0.1% 就保留旧的，
   当初为了防「24h 半窗把整天冲小」），于是任何"变小"的修正都进不来，怎么刷新都一样。

**修法**：把「今天的总额本来就该随一天进行而变」单独拿出来 —— 新增纯函数
`UsageMerge.overrideToday(daily:today:fresh:authoritative:)`，只在**今天这一格**、且
**这一轮「今天整天窗口」抓成功**（不含失败页/半截）时，用日志整窗的结果覆盖今天；
今天以外的天一个字节都不动；窗口抓失败或日志空窗口时一律不动（宁可用旧值，也不能把今天清成 0）。

**验证**：离线门槛新增 ⑭（用这次事故的真实数字：$2.2905 → $0.51、历史天不许动、
窗口失败/空窗口不许动、今天缺失时补上），全绿；真机装 1.1.11.49 后刷新一次，
「今日模型」从 $2.29 掉到日志整窗的 **$0.51**（与按 Key 的 $0.50 一致）。

版本 **1.1.11.49 (89)**。

### v1.1.11.48 — 会话被截图撑爆不再卡死（45MB 自动丢老图）

**现象（2026-09-30 02:02）**：Mac mini 支架配置器那条线程每轮都报
`413 Payload Too Large: Upstream request failed: Endpoint is unavailable.`，重试多少次都一样 ——
那个线程**自己永远恢复不了**。日志里累计 413 **192 次**，卡住的请求体 **50.7MB**。

**根因**：Codex 每轮都把**整段历史**原样重发，而做过图像迭代的会话会把 base64 永久留在上下文里：
用户贴的截图 16 张（21MB）+ `view_image` 的结果 58 条（26MB）。上游网关的上限实测在 **48.4 MiB**
（同一体积 596 次 200 / 8 次 413，边缘节点略有差异）—— 历史只会更长，所以越重试越没救。

**修法**（只动 relay，不改日界/配额/数据管线）：请求体超过 **45MB** 时按"从旧到新"丢：
① 先丢**最近 2 条消息/调用之外**的图片，还不够再丢那 2 条里的（**永远保住最新 1 张**）；
② 再丢大块工具输出（≥32KB，可全丢）；③ 再截断超大文本（≥8KB）。
图片**两种形态都认**——消息里的 `input_image`，以及 `view_image` 那种藏在
`function_call_output.output` **列表**里的 `input_image`（只认前者会漏掉一半）；
替换时保持原形态（列表还是列表），只改**发往上游的这一份**，磁盘上的会话一个字不动。
日志留一行 `请求体减肥：xx MB → yy MB · 丢图 N 张 …`。

**验证**：
- 真实那条 51.6MB 会话回放：**47.4MB → 44.3MB，只丢了最老的 5 张图**，其余历史原样保留；
- 真机 A/B（同一个 64.1MB 请求）：旧代码 **502**（上游 503，172 秒失败）→ 新代码
  **200**（减到 32.1MB，15 秒出结果），日志 `请求体减肥：64.1MB → 32.1MB · 丢图 2 张`；
- 离线门槛 6 条新用例（未超限一字不改 / 丢最老留最新 / 最近两条的图最后才丢 /
  列表形态的 view_image 结果也会丢 / 没图时丢输出再截文本 / 畸形 payload 不崩）全绿。

版本 **1.1.11.48 (88)**。

### v1.1.11.47 — 把「所有密钥 ≠ 各 Key 相加」的差额写在界面上

**现象**：1.1.11.46 之后「今日模型」有名字了，但用户发现三个视图对不上：
所有密钥 **$41.52**，而各 Key 相加只有 **$23.67**（丁雁 $3.45 + 方泽恩 $19.17 + 临时 $1.06），差 **$17.84**。

**结论：总额是对的，缺的是"按 Key 明细"这一块数据**（不是算错）。逐天核对缺口来源：
- **14 天在 9/19 之前** —— 官方只存了每日总额，从没存过按 Key 日志（9/19 才有 request-logs）；
- **第 15 天是今天 9/28** —— `request-logs` 今天超时/503，今日按 Key 只拿到 $0.62，总额是 $1.18。

**修法**：在「所有密钥」视图下（仅总览，不打扰按 Key 视图）加一句说明 ——
`各 Key 相加之和不等于总额：有几天缺少「按 Key」明细（官方未记录 / 日志接口不可用），差额 $X.XX`。
差额 ≤ $0.02 时不显示，避免噪音。

**验证**：用快照逐天算出缺口 $17.84 = 15 天（9/01–9/16 十四天 + 9/28）；界面文案里的 $X.XX 与之一致。

版本 **1.1.11.47 (87)**。

### v1.1.11.46 — 上游 `request-logs` 挂掉时不再看起来像"小组件挂了"

**现象（2026-09-28 14:12）**：小组件「今日模型」只剩一条**没有名字的纯色条**、金额还在（$0.68），看着像坏了。
快照里写得很清楚：`costEntries = {"(total)": 0.6832}` —— 只有总额、没有逐模型明细。

**排查（全表实测，同一分钟）**：接口**没有换**（前端 bundle 里的 usage 接口表和昨天逐字一致），
坏的只有**一个接口**：

| 接口 | 结果 |
|---|---|
| `usage/summary` / `cost-by-day`（天 & 小时桶）/ `models` / `users` / `service-accounts` | ✅ 200，0.8–3.6s |
| **`request-logs`（list 与 export）** | ❌ **25s 超时**（连 `limit=5` 都不响应） |

顺带排除网络锅：出口没走 VPN、系统代理解析为 0，但到 Cloudflare 的链路有 25% 丢包（GitHub API 同期也超时）——
重量级接口更容易被这条链路打死，而轻量接口一切正常。

**修法（三处，全在"坏天气"路径）**
1. **今日逐模型走快速路径**：`usage/models?since=今天0点`（实测 1 秒）本来就是按模型汇总，
   当日明细为 0 时用它补上 → 「今日模型」重新有名字，不再是无名纯色条。
   （按 Key 的那份仍以日志为准，拿不到就保留旧值，不冲掉。）
2. **坏接口不再硬重试**：增量/当日窗口失败时**跳过**"最近 24h 切 4 窗"那套补抓 ——
   以前每个窗口 60s 超时，一轮刷新能拖好几分钟。
3. **界面上说人话**：当日只剩 `(total)` 时显示
   「逐模型明细暂缺：上游日志接口超时/503（额度与总额不受影响，下一轮刷新自动重试）」，
   而不是画一条看不懂的条。

**验证**：接口全表实测表见上；`usage/models` 快速路径落地后快照的 `costEntries` 恢复成真实模型名（不再是 `(total)`）。

版本 **1.1.11.46 (86)**。

### v1.1.11.45 — 紧急修：上游把「协议不支持」从 5xx 改成 400（mimo/GLM 直接挂）+ 接入 LongCat 2.5 Preview Free

**现象（2026-09-27 00:50 实测）**：`mimo-v2.6-flash-go`、`glm-5.3-go` 全部 **HTTP 400**
`{"type":"ModelProtocolUnsupported","message":"Model does not support this protocol."}` ——
四家族冒烟里 deepseek/muse 正常、mimo/GLM 挂；**回滚到上一版照样挂**，所以不是我们的改动引起的。

**根因**：这些 chat-only 模型的 `/responses` 本来就跑不了（以前网关回 503/500），我们靠
`needs_bridge = status >= 500` 接住并切 chat 桥；今晚网关把错误码改成 **400**，掉进"<500"里，
于是不再切桥，400 直接透传给用户。

**修法**：`policy.protocol_unsupported_error(body)` 认出三类上游文案
（`ModelProtocolUnsupported` / `does not support this protocol` / `Endpoint is unavailable`），
在 `pipeline` 里对 400 也看一眼响应体：是"协议不支持"就切 chat 桥，真正的请求错误（其它 400）保持原样透传。
新增单测 `t_protocol_unsupported_error_detect`（正/负样本各两条）。

**同时接入新模型 `LongCat 2.5 Preview Free`**（官方限时免费、无限制额度，今晚刚上线）：
- 自动发现已捡到（Go 列表 33 个 id → 模型数 34→35），显示名 `LongCat-2.5-Preview-Free (Go)`；
- 它和 Space Bunny 一样只挂 `chat/completions`（官方标 `@ai-sdk/openai-compatible`），
  所以策略表里直接标 `route=bridge`（`/responses` 实测恒 400，别浪费一次注定失败的探测）；
- 上下文 1000000、模态 text+image（与 models.dev `opencode-go` 一致，已用已知模型校准过该数据源）；
- 推理档位实测：minimal/low/medium/high/xhigh/max **都被接受、但推理量没有区分度**
  （同题 reasoning_tokens 227/63/189/86/220/40 乱跳）→ 保守只声明 `high` 一档，不做假旋钮。

**实测**：经 `127.0.0.1:19100` 打 `longcat-2.5-preview-free-go` → **200**（默认 / high / 流式三条全过，
4~5 秒，答案是"我是由美团开发的人工智能语言模型 LongCat"）；四家族 + 跨模型历史冒烟**全绿**（修前 3 条 400）。

版本 **1.1.11.45 (85)**。

### v1.1.11.44 — 缺口每天重试一次（官方回填日志就自动补上）

**背景**：官方 `request-logs` 只保留 30 天，而实测**最早只有 9/19 有数据**（9/17、9/18 查回来 0 条，
console 的 Request Log 页自己也是 "No requests"）。1.1.11.43 把这类缺口记成 skipped 后**不再重试**，
好处是不再每 5 分钟白跑，坏处是官方哪天把更早的日志补回来，我们不会自动捡起来。

**改动**：备忘录里带了 `at` 时间戳，**超过 24 小时就再跑一轮回填**（其余逻辑不变：查通了还是空 → 继续记 skipped）。
一天一次请求量可以忽略，但数据回来了会自动补齐。

**验证**：本机回填日志显示 `回填 18 天（…4 天超出 30 天保留期）` → `官方没有日志（18 天 + 超保留 4 天）→ 记为只能看总额`，
备忘录写入 `logic=request-logs-v1`（14:37 那次就是「备忘录变更 → 自动重跑 → 写入新备忘录」的完整往返）。

> 诚实说明：「24 小时后再试」这条本身只做了**代码级**核对（`Date().timeIntervalSince(lastAt) > 24h`）——
> 手改 plist 里的 `at` 会被 cfprefsd 缓存挡住（App 读到的仍是旧值），所以没能在真机上现场触发一次；
> 明天自然到期时的第一次重试就会走这条路径。

版本 **1.1.11.44 (84)**。

### v1.1.11.43 — 用量数据源迁移：`usage/rows` → `request-logs`（顺带修掉 305%）

**现象**：历史明细永远卡在「25/34 天」、今日模型出现 **305%**、今日金额不更新、按 Key 视图停更。

**根因（实测）**：上游把 `GET /console/api/usage/rows` 撤了 —— `range=30d/7d/24h/all`、带不带
cursor/since **全部 404**。而这个接口是"每天 × 每模型 × 每 Key"明细的唯一来源，于是：
1. 回填每 5 分钟重试、每 5 分钟空手而归（日志原文：`回填一条也没抓到（接口抖动）`）→ 进度条永远不动；
2. 卡片上"今日合计"来自这次抓取、"今日每模型明细"来自合并后的缓存 —— 两个来源各走各的，
   实测 `$0.112` vs `$0.346` → 界面按 明细/合计 画出 **305%**。

**修法（数据源整体换到 /logs 页面用的新接口）**：
- **明细来源**：`request-logs`（一条记录带 `serviceAPIKeyID / model / cost(美元) / startedAt(ms)`）。
  由 `UsageRows.rowFromLog()` 转成**和以前完全一样的行格式**，归日/拆分规则一行没改（仍是唯一真源）。
  抓取用 `export`（单次 ≤1000 条，`truncated` 就按时间中点**二分递归**）+ 增量用分页（100/页）；
  单次 60s 超时并重试一次。
- **每日总额兜底**：`cost-by-day&bucket=hour` 小时桶 → 按**北京时间**重分桶（老接口给的是 UTC 日，
  和我们的日界差 8 小时）。
- **对账**：每次刷新顺带比一次 `usage/models?since=今天0点`，差 >1% 记 warning（上游再换口径能立刻发现）。
- **保留期边界**：日志只保留 30 天，且实测 9/19 之前的窗口**一条都没有**（虽然总额还在）。
  这两类"补不了的天"写进 `historyRepairLast.skipped`，**不再重试**；进度条按"可补天数"算，
  补完显示"N 天官方没有请求日志，只能看总额"。
- **305% 从根上消掉**：快照里合计直接取"明细之和"（新增 `UsageMerge.totalMismatch` 护栏用于记日志），
  界面百分比钳到 0–100。

**实测（本机真机）**：
- 独立两算对齐：9/25 日志逐条 $0.278950 ↔ 小时桶 $0.2790（0%）；9/26 $0.861477 ↔ $0.859836（0.19%）。
- 按 Key 恢复：9/25 = 临时 `$0.227765` + 方泽恩 `$0.051185`；按模型 `deepseek-v4.1-flash $0.27895`。
- App 日志：`今日对账一致（官方 0.904193 ≈ 日志 0.900583）`；快照 `costTotal == entries 相加`（不再 305%）。
- 历史回填：25/34 → **28/30**（30 = 34 天窗口减去 4 天超出保留期；另有 5 天官方无日志已标记，不再重试）。
- 新增 `scripts/probe-usage-vs-logs.sh`：独立把"日志逐条"和"小时桶"各算一遍，逐日对比，run 一次全绿。

版本 **1.1.11.43 (83)**。

### v1.1.11.42 — 「GPT 去哪了」根治：显示名前缀从补丁变规则

**现象**：模型选择器里 `GPT 5.6 Luna (Go)` 正常，但新来的 `GPT-6 Luna` 显示成 **`6 Luna (Go)`** ——
"GPT" 又被吃了。9/22 已经修过一次（当时给 5.6 单独加了一条显示名 override），这次 6 Luna 又犯。

**根因（两段都查清了）**：
1. **Codex 桌面端**的模型选择器会把显示名开头的 `GPT-` 吃掉，并把剩下的连字符拍成空格：
   `GPT-6-Luna (Go)` → `6 Luna (Go)`；纯空格写法 `GPT 5.6 Luna (Go)` 则原样显示。
2. **我们的命名规则**在 Go 家族里统一"把官方名的空格换成连字符"（对 MiMo/DeepSeek 是刻意的，见
   `MiMo-V2.6-Flash`），于是任何新的 GPT 模型一进来就带着 `GPT-` → 必然被吃。上次的修法只钉了一个模型，
   规则没动，所以必然复发。

**修法（根治）**：`model_discovery.py` 里加一条**统一规则** —— 任何以 `GPT-` 开头的显示名一律转成
`GPT ` + 去连字符（`_gpt_safe()`，在 `_display_name_for()` 出口统一过一遍）。效果：
`GPT-6-Luna (Go)` → `GPT 6 Luna (Go)`、`GPT-7-Ultra` → `GPT 7 Ultra`，**以后新增的 GPT 模型自动生效**；
MiMo / DeepSeek / GLM 的连字符写法一个没动。顺手把仓库模板里 5.6 那行也补成空格写法（模板一直是旧值）。

**验证**：`--sync --force` 后 `models.json` 只有 `gpt-6-luna-go` 这一个字段变化
（`GPT-6-Luna (Go)` → `GPT 6 Luna (Go)`，其余 33 个模型零变动）；新增回归测试
`t_display_name_gpt_prefix_safe`（含 `gpt-7`/`gpt-9` 假想模型，断言非 GPT 模型不被误改）。

> 注意：Codex 桌面端只在启动时读一次 `models.json`，改完要**重启 Codex** 才会看到 `GPT 6 Luna (Go)`。

版本 **1.1.11.42 (82)**。

### v1.1.11.41 — Space-Bunny Free：上下文 / 推理档位 / 路由 一次对齐（实测，不是抄默认值）

**现象**：`Space-Bunny-Free (Go)` 今天被自动发现时用的是兜底值 —— 上下文 1000000、
只声明一档 `high`、模态抄了 mimo 模板的 `text/image/audio`，代理侧还会先拿 `/responses`
去撞一次（每次都要白等一个失败）。

**核对（三源交叉 + 真机探针）**：
- **上下文**：models.dev 的 `opencode-go/space-bunny-free` = **1048576**。
  同一份数据的准确性先用 5 个已知模型校准过 —— mimo-v2.6-flash / kimi-k3（1048576）、
  glm-5.3 / deepseek-v4.1-flash / longcat-2.0（1000000）**五个全与本地一致**，所以可信。
- **模态**：models.dev = text/image/**video**，Codex 的 schema 不认 video（写进去会整个
  models.json 被拒），所以取 **text/image**；原来那份 `audio` 是从 mimo 模板抄来的，模型并不支持。
- **推理档位**：`probe-new-model.sh` + 手工探针实测（同一道题，看 `reasoning_tokens`）——
  `minimal` 6 / `low` 21 / `medium` 17 / `high` 28 / `xhigh` 72 / `max` 156、不传参 114。
  六档全被网关接受且**思考深度真的随档位变化**，因此声明 `low / medium / high / xhigh / max`
  （跳过 `minimal`：其它模型都没用这档；`none` 实测返回空正文，不能用）。
- **协议**：`/responses` 恒 **503 "Endpoint is unavailable."**、`/chat/completions` **200**
  （官方文档也标它 `@ai-sdk/openai-compatible`）→ 加 `space-bunny` 家族 `route=bridge`，
  直接走 chat 桥，不再每个 TTL 周期白试一次原生。

**改了哪几处**：`reasoning_overrides.json`（钉住实测档位，唯一权威手工来源）→ 跑
`model_discovery.py --sync --force` 自动回写 `models.json` / `reasoning_registry.json`；
`proxy/policy.py` 加家族；仓库模板 `templates/models.json` 补上 `space-bunny-free-go`
（顺手把同样漏在模板外的 `gpt-6-luna-go` 一起补进，两台机器装完就是同一份 44 个模型）。

**验证**：`--sync` 后目录/代理/桌面三层档位一致；`space-bunny-free-go` 经 `127.0.0.1:19100`
真机请求 200；策略基线（golden）与全量门槛全绿。

版本 **1.1.11.41 (81)**。

### v1.1.11.40 — 密钥列表跟得上控制台（新建的 Key 不再"查无此钥"）

**现象**：控制台里 9/23 17:04 新建的那把 Active「临时」，小组件下拉框里一直没有 ——
点「清除用量缓存」也不出现，只有丁雁 / 方泽恩两把老钥匙。

**根因（读代码 + 查本机缓存坐实）**：
1. 下拉框的密钥列表是 `cachedOrFetchedKeys()`：**有缓存就直接返回**，缓存只有在为空时才现拉 ——
   于是 9/19 之后新建/吊销的钥匙永远不会反映到界面。
2. 「清除用量缓存」的提示写着"会删掉本机存的…密钥列表"，可 `wipeUsageCache()` 只删了用量快照，
   `availableKeys` 一个字节没动 —— 提示和代码打架，用户怎么清都没用。

**修法**：
- **刷新就连带重拉密钥列表**：`cachedOrFetchedKeys(force:)`，App 每次「刷新」（含每 5 分钟自动那轮）传
  `forceKeys: true`；这次重拉与用量抓取**并发**跑，刷新总耗时不变。拉失败或结果为空 → 静默退回缓存，
  下拉框绝不清空。
- **过滤规则抽成纯函数** `ApiKeyInfo.parseConsoleKeys()`：跳过已吊销（`revokedAt` 非空）、非 `active`、
  以及 `expiresAt` 已过期的 key；账号名去掉接口里的 `Legacy: ` 前缀；`name` 为空用 id 兜底；保持接口顺序。
  以前这套判定埋在网络方法里，既没法离线测、也没规定过期怎么算。
- **清缓存名副其实**：`wipeUsageCache()` 一并删掉 `availableKeys`（换账号那条路径自动受益）。
- **日志**：每次刷新记一行 `密钥列表刷新：N 把有效（跳过 M 把已吊销/已过期）`，拉失败记 warning。

**验证**：
- 新增离线 fixture 测试 `Tests/KeyListParseTests.swift`（挂进 `scripts/test-key-parse.sh`，打包前必跑）：
  用真实结构 6 把 key（含已吊销 1、已过期 1、无名字 1）断言只留 4 把、顺序不变、`Legacy: ` 被去掉、
  无名字用 id 兜底、时间边界与解析失败不误删、畸形输入不崩。
- 真机：修前本机缓存只有 2 把 → 点「刷新」后下拉框出现 3 把（丁雁 / 方泽恩 / 临时），
  `清除用量缓存` 后密钥列表确实为空、再刷新重建。

版本 **1.1.11.40 (80)**。

### v1.1.11.39 — 跨模型切换不再拦 400：把 web_search 历史翻成工具调用

**现象**：从 DeepSeek / Luna / Muse 的会话切到 mimo / GLM / zen 免费模型，整轮直接 400：
```
Cross-model history blocked: target model does not support web_search (mimo/GLM/Zen free).
History contains web_search_call from previous DeepSeek/Luna/Muse session.
Please start a new session for this model to preserve context integrity. Model=mimo-v2.6-flash go_route=True
```

**根因（实测定位）**：这条 400 是**我们自己拦的**，不是上游 —— 上游其实收得下这种历史。
历史里的 `web_search_call` 在桥接层被静默丢掉，于是"丢掉历史"看起来像丢上下文，就用 400 挡了换会话。
（历史里只有查询词，搜索结果正文 Codex 从来没带过来。）

**修法**：

- 两个桥（chat / messages）各加一个 `_translate_history()`：`web_search_call` →
  `web_search` 工具调用 + 紧随一条**诚实占位**结果（"当时搜过、结果未保留、要就重新搜"，不编造事实）；
  连续多条搜索合并成一条 assistant 的多个 `tool_calls`（Anthropic 侧是多个 `tool_use`）。
  `call_id` 取历史 `id` → `call_id` → 生成 `call_ws_<hex8>`。
- 回放过搜索调用时**自动补一条合成 `web_search` 工具声明**（定义与边车注入共用 `synthetic_web_search_tool()`，
  幂等），避免上游收"未声明的工具调用"。
- **删掉 400 拦截**：`_intercept_unsupported_history`、`config._SEARCH_TRUE_PREFIXES` 及其调用点全部移除；
  剩下 4 处手写的 `model.startswith(("deepseek-","gpt-5.6-luna","muse-spark"))` 统一成 `policy.has_native_search()` ——
  "要不要边车/翻译"在策略表里只有一处真源。
- **reasoning 不再静默**：仍不回放（各家推理格式不兼容），但每个桥统计条数并记日志
  `history replay: translated N web_search_call, dropped M reasoning items (model=…, bridge=…)`。

**复现 + 验证（同一探针，本机 19100 实测）**：

- 修前：`mimo-v2.6-flash-go` + 含 `web_search_call` 的历史 → **HTTP 400**（与你看到的一字不差）
- 修后：同请求 → **HTTP 200**（正文"第一步是先关机并取出SIM卡托…"）；GLM 5.3、MiMo 流式、DeepSeek 带同历史
  全部 200；代理日志出现上面的 `history replay` 行
- `scripts/smoke-conversion.sh` 新增第 5 类用例「跨模型搜索历史」（mimo / GLM），部署脚本的冒烟会自动带上
- 全量门槛 **48 + 3 + 8 + 2 + 38 + 14 + 8** 全绿（新增 8 条：翻译形状 / 查询兜底 / 连击合并 / messages 桥 /
  reasoning 计数 / fuzz / 回归锁）

zen 免费家族在本机会被上游 403（`free tier can only be used from within OpenCode`），
所以只用离线单测覆盖它的 messages 桥翻译，没法真机跑。

版本 **1.1.11.39 (79)**。

### v1.1.11.38 — 修「upstream 400：`arguments` must be valid JSON」

**现象**：用 muse 继续一段老对话时，上游直接 400：
`Upstream request failed: [invalid_request_error] \`arguments\` must be valid JSON`，整轮发不出去。

**根因（实测定位，不是猜）**：会话历史里有 **4 条 `function_call` 的 `arguments` 本身不是合法 JSON** ——
`proposed_plan` 是空串、`request_user_input` 被截断、`write_stdin` 少了半截（都是某次工具调用没发完整留下的）。
我们原样回放，Go/Zen 网关按 function 校验就整轮拒掉。muse 上必现；deepseek 上会先撞另一条校验
（`reasoning_text`），所以之前没暴露。

**修法**：`proxy/toolfix.py` 新增 `_repair_history_args()`，在回放历史时把 `arguments` 修成合法 JSON ——
能救的救（补 `{"` 前缀、去尾逗号、补闭合符号），救不回来的退化成 `{}` 并记一行日志；
`_normalize_fc_args_history()` 现在对每条 function_call 都过一遍（以前只认得"缺 `{"`"那一种形态）。

**复现 + 验证（同一探针）**：
- 修前：`muse-spark-1.3-contributor-go` + 截断 arguments → **HTTP 400**（与你看到的一字不差）
- 修后：同一请求 → **HTTP 200** ✓
新增单测覆盖 6 种形态（含 3 条真实坏样本）。

版本 **1.1.11.38 (78)**。

### v1.1.11.37 — 转换层收敛收尾：SSE 引擎拆完 + handle 拆完（并加部署护栏）

**③ SSE 引擎（完成）**
- `_rewrite_sse_frame` 159 → **22 行**：解析 → 记账 → 按帧类型查表分派 → 没认领就原样字节转发；
  5 个 handler（`_rf_terminal` / `_rf_output_item_added` / `_rf_fc_args_delta` / `_rf_fc_args_done` /
  `_rf_output_item_done`）。
- `_complete_sse_frame` 247 → **39 行**：三个共享 `seq/out/compat` 的闭包抽成 `_ChatCompatCtx` 类，
  7 个帧分支变成类方法 + `_COMPAT_HANDLERS` 分派表。
- 护栏：`tests/test_sse_golden.py` + `tests/fixtures/sse_golden.json` —— 用**重构前**的逐帧输出当规格
  （deepseek 原生流 / muse 命名空间工具 / apply_patch 参数流 / 无终止帧 / 垃圾帧 / 重复 item_id），
  改完**逐字节一致**；另有一条专门钉"没登记的帧必须原样字节转发"。

**② 请求管线（完成）**
- `handle()` 485 → **31 行**（只剩：建 txn → `_turn_begin` → `_turn_execute` → 异常映射 → 收尾日志）。
- `_turn_begin`（52 行）：读请求体 → 准备 → 回传 `turn`；`_prepare_parsed_request`（89 行）负责模型名兼容 /
  apply_patch 改写 / 合成搜索 / 工具历史修补 / muse 注入 / 预算与推理档位；`_turn_execute`（341 行）承接
  上游与路由执行（这一块内部还能再按 route/bridge/native 细分，但不影响本阶段目标）。
- server.py 1398 → 849 行；pipeline.py 独立成文件（`RequestPipelineMixin` 组合进 `Proxy`）。

**新增部署护栏（今天的教训）**
`scripts/deploy-relay.sh`：备份运行目录 → 同步 → 强制重启 → **跑四家族冒烟** → 失败自动回滚并重启。
起因：这次我把 `pipeline.py` 的重构**先部署再冒烟**，漏传一个变量（`incoming_headers`）导致四家族全 502，
你的 Codex 先踩到了；补传后已恢复。以后统一走这个脚本，坏的代码上不了线。

验证：全量 **47 + 3 + 8 + 31 + 14 + 8** 全绿；SSE 基线逐字节一致；真机冒烟四家族全绿
（DeepSeek 47 / MiMo 44 / Muse 24 / GLM 70 字，markup 均 0）。

版本 **1.1.11.37 (77)**。

### v1.1.11.36 — 转换层收敛 ④（先行）：魔数入表、删死代码、补架构文档

Phase ① 之后先把**风险最低、收益明确**的第 ④ 阶段做掉（② `handle()` 拆管线、③ SSE 管道化还在排队）：

- **24 处裸魔数变成具名常量**（`proxy/config.py`）：`IO_CHUNK_BYTES` / `IO_BUFFER_BYTES` /
  `RETRY_BACKOFF_BASE` / `WEB_SEARCH_*_LIMIT` / `SSE_MAX_BUFFERED_FRAME` —— 值一个没改，只是不再是
  散在逻辑里的 `65536`、`0.8 * (i + 1)`、`[:4000]`。
- **删掉只被测试用的死代码** `_build_chat_fallback_events`（生产早走增量翻译器）：它那两条测试
  （"流里正文 + 工具调用拼装"、"坏 JSON 参数修复"）**改走生产路径**（`ChatBridgeTranslator`）继续守着，
  死代码没了、覆盖没少。
- **新增 `Resources/codex/relay/README.md`**：一张图看懂模块分工、策略表字段含义、每个模型家族现在的行为、
  "症状 → 先看哪里"对照表、测试与门槛。以后加模型或排查问题不用再翻代码。

验证：全量 **47 + 3 + 8 + 31 + 14 + 8** 全绿；真机冒烟四个家族全绿（DeepSeek / MiMo / Muse / GLM）。

版本 **1.1.11.36 (76)**。

### v1.1.11.35 — 转换层收敛 ①：模型策略只有一处真源

体检发现（不是整面墙歪，但确实又砌了几块）：`handle()` 483 行、同一句"这个模型自带搜索"写了 4 遍
+ 1 处同义判断、路由决策散在 3 份名单 + 2 份缓存里。这一版先收**最该收的那块：模型怪癖**。

- **新增 `proxy/policy.py`**：两层结构 —— `MODEL_FAMILIES`（家族默认）+ `MODEL_OVERRIDES`（单模型覆盖），
  入口 `policy_for(model)`；顺手做名字归一（`-go`/`-zen` 后缀、`opencode-go/` 前缀）。
  字段：`route`（native / native-or-bridge / bridge / messages）、`native_search`、`terminal_grace`、
  `min_output_tokens`、`stall_guard`、`smoothing`。
- **删掉 3 份平行名单 + 2 份学习缓存**：`RESPONSES_FALLBACK_MODELS` / `RESPONSES_ALWAYS_BRIDGE` /
  `MESSAGES_ALWAYS_BRIDGE` / `_RESPONSES_BROKEN_UNTIL` / `_RESPONSES_FAIL_STREAK` 全部移除；
  "学坏了就退避"改由 `policy.NativeProbeCache` 单独拥有（逻辑没变：5/15/45 分钟 → 上限 2 小时，成功清零）。
- **server.py 里 4 处字面重复 + 1 处同义判断全部改成查表**（`has_native_search(model)`）；muse 的预算下限、
  空转守卫开关、终止宽限、正文平滑也都改由策略字段驱动（默认值与今天逐条相同，**行为不变**）。
- **新增策略基线测试** `tests/test_model_policy_golden.py`：把重构前对 36 条模型/写法（32 个真实模型 +
  provider 前缀 + 未知模型）的路由与搜索判定逐条固化 —— 以后谁顺手改行为，这张表立刻变红。
- **新增 `scripts/smoke-conversion.sh`**（真机冒烟：DeepSeek / MiMo / Muse / GLM 各一条流式请求，
  断言 200 + 有正文 + 无 markup 泄漏）与 **`scripts/check-shell-cjk-vars.sh`**（进门槛：
  今天三次踩到 `$VAR` 紧跟中文标点导致 unbound 的坑，写成检查脚本永不复发）。

验证：策略基线 36 条逐条一致；全量测试 **47 + 3 + 8 + 31 + 14 + 8** 全绿；真机冒烟四条全绿
（DeepSeek 46 字 / MiMo 27 字 / Muse 30 字 / GLM 63 字，markup 均 0）。

版本 **1.1.11.35 (75)**。

### v1.1.11.34 — 正文"闪一下全出来" → 按正常逐字滴出去

**原因**：上游（尤其 Go 网关给 muse）是在末尾把几百个小 delta **一次性涌过来**的（直连实测：
56.2 秒那一刻 397 帧一起到）——不是我们丢帧，是真的没有"字"可以一个个发。

**做法（漏桶 / TextDeltaPacer）**：转发时按固定速率把正文滴出去，看起来就是正常逐字：

- 上游本来就均匀的流（deepseek 那种每帧几字）→ 桶是空的，**零延迟、零改动**；
- 上游猛推 → 按 300 字/秒滴，片长 ~40ms；积压超过 4 秒的量就**自动加速**（上限 1500 字/秒），
  这样长答案不会滴太久、也不会在结尾"啪一下补完"；
- **只碰 `response.output_text.delta`**：工具调用参数帧（`function_call_arguments.delta`，apply_patch 靠它）
  和其它帧一律零延迟原样转发 —— 这条我专门写了断言，免得把工具调用也拖慢。

真机实测：同一条 muse 回答（137 字）以前同一毫秒全出来，现在分成 16 帧、0.6 秒内逐步显示。

版本 **1.1.11.34 (74)**。

### v1.1.11.33 — Muse「没有流式文字」：一半是网关、一半是我们的守卫

**先说结论：这次不是终止修复的锅，主要也不是我们能控制的。** 直连网关（完全绕开我们）实测同一请求：

```
1.7s   response.created / in_progress / output_item.added（一个 reasoning 项）
       …… 中间 50 秒一声不响 ……
56.2s  output_item.done + 正文 delta 开始
89.2s  response.incomplete
```

**OpenCode Go 网关对 muse 就是"先静默憋着、最后一次性吐"**：它在 1.7 秒只发了个"开始思考"的帧，
真正的推理与正文要等模型整轮想完才 flush 出来。所以客户端在那 50 秒里只能是"正在思考"。

我们能控制的两块，这次都修了：

**① 我们的空转守卫以前会把整段读完才转发（放大了这个问题）。**
`_guard_muse_stall` 原本 `response.read()` 读完整个流再判断 —— muse 于是**永远**不是逐字流式，
长回合里客户端要等整段结束才看到东西。现在改成**有限扣留**：出现工具调用 / 正文超过 300 字 /
扣满 32 KB / 扣满 8 秒 → 立刻放行（已读部分先给客户端，剩下的边流边转）；只有"短叙述 + 没工具调用
+ 流已结束"那种经典空转才重发（上限仍 2 次，熔断不变）。重发拿到的新响应走同一个守卫（递归、次数递减），
所以重发之后也是流式的。
**踩到的坑**：第一版放行点仍然是 39.8 秒 —— 因为用了 `read(65536)`，它会**阻塞到凑满 64 KB**；
换成 `read1`（有数据就返回）后扣留窗口才真正生效。

**② Muse 的推理也吃 `max_output_tokens` —— 预算小就会"只思考不出字"。**
实测：80 预算那一轮 `output_tokens=80` 里 `reasoning_tokens=77`，于是**一个字没吐**、
直接 `response.incomplete` + `incomplete_details.reason=max_output_tokens`（截图里你用的正是「极高」档）。
新增下限 `MUSE_MIN_MAX_OUTPUT_TOKENS = 16384`：**只在客户端显式给了、且小于下限时抬高**，
没给就照上游默认（不擅自设上限）；日志会记 `muse max_output_tokens 80 → 16384`。

验证：同一个"80 预算"请求 —— 修前 `response.incomplete` + 正文 0 字；修后 18.3 秒、正文 45 字、
末帧 `response.completed`。新增单测（守卫放行/仍会重发/重发次数上限/预算下限），
Python 全量 **45 + 8 + 31 + 14 + 8** 全绿。

版本 **1.1.11.33 (73)**。

### v1.1.11.32 — 抄 opencodex 的作业：MiMo 原生 XML 工具调用 + 失败退避

两件事，都有实测依据（不是"看别人有我们也加"）：

**① MiMo 会把工具调用写成 XML 混在正文里 —— 我们真漏过。**
扫本机 Codex 会话记录（`~/.codex-deepseek/sessions`，近两周 43 个会话）发现 **3 个文件**命中
`<tool_call>`，其中 `rollout-2026-09-22T14-55-43` 里有一条 **`role=assistant` 的正文消息**，
内容就是：

```
<tool_call><function=write_stdin><parameter=session_id>77397</parameter>
<parameter=chars>x</parameter></tool_call>
```

那次的模型列表里就有 `mimo-v2.6-flash-go` —— 也就是 opencodex `#5499/#5611/#5637` 描述的同一现象：
**MiMo 用自己的语法发工具调用，网关没转成 function_call，就当正文吐出来了**（用户看到"正文里冒出怪语法"，
而那次工具其实没执行）。

按 opencodex 的思路、用我们自己的增量管线实现：
- `proxy/toolfix.py`：容错解析器 `parse_mimo_tool_markup()` —— 认 `<tool_call><function=NAME>…</tool_call>`、
  容忍网关**不补 `</function>`**、孤立 `</parameter>`；解析不出来就把原文当普通文本（宁可漏一次修补，
  也不能吃掉正文）。还提供流式用的 `find_mimo_block()` / `mimo_markup_hold_len()`。
- **参数类型按请求里的 tool schema 转**（新增 `_tool_param_types()`）：`session_id` 变整数、`chars` 保持字符串 ——
  不然发出去的 function_call 参数类型不对，Codex 会直接报参数不合法。拿不到 schema 就不猜，一律当字符串。
- `proxy/bridges_chat.py`：流式桥 `ChatBridgeTranslator` 里做"扣留 + 切块"——开标签出现就扣住尾巴等闭合，
  收齐了转成 `function_call`（added/delta/done 三帧齐发），不是 markup 就照旧当正文吐出去；
  扣超过 8 KB 或收尾还没闭合 → 当正文放出去（模型真在说字面量时不吃字）。非流式两条路径同样处理。

**② 原生 `/responses` 坏了别再每 5 分钟白试一次。**
本机日志：mimo 系列 **682 次走 chat 桥成功**、只有 9~16 次是"先发原生再失败" —— 说明缓存机制本身有效，
但 TTL 固定 5 分钟，等于每 5 分钟仍会白试一次（失败那一次可能死在流中间 = "话说一半失踪"）。
改成**连续失败指数退避**：5min → 15min → 45min → 2h（上限），原生成功一次立刻清零。

验证：
- 新增 7 条单测（解析/容错/流式转换/字面量不吃字/非流式/退避曲线），Python 全量 **44 + 4 + 31 + 14 + 8** 全绿；
- 真机：让 MiMo 用 `write_stdin` 发一次调用 → 拿到 `function_call write_stdin`
  参数 `{"session_id": 77397, "chars": "x"}`（类型正确），输出里 0 处 markup；日志同时出现新的退避行
  `原生 /responses 连续失败 1 次 → 接下来 300s 直接走 chat 桥`。

（opencodex 的另外半招——"把 grace 做成 per-model 配置"——这次没抄：我们现在的规则是
"内容不完整就继续等、最多 120 秒"，本来就不会因为某个模型思考慢而误判，per-model 配置暂时没有收益。）

版本 **1.1.11.32 (72)**。

### v1.1.11.31 — Muse 终止事件修补（对齐 opencodex 的 modelResponsesTerminalRepair）

现象：muse-spark 在 OpenCode Go/Zen 的 Responses 模式下「做任务弄着弄着空转」。翻 opencodex 的
`#5240`（今天刚合并）看到根因和我们一致但修法更好：

- **上游发完内容却不发终止帧**（省略 `response.completed` 与 usage）。我们原来的处理是**立刻**补一个
  `response.failed` —— 这一轮被判「中断」，内容其实已经完整；
- opencodex 的做法是 `modelResponsesTerminalRepair`（`graceMs: 5s`）：**等一个宽限窗口，如果开过的每个
  输出项都收到过 `response.output_item.done`（内容完整），就补 `response.completed`**，只有内容确实不完整
  才判失败。

这一版把同一套契约搬过来（不是照抄实现，是按我们的流式管线重写）：

- `proxy/sse.py`：状态机新增"开过几个输出项 / 关掉几个 / 完成的项留一份"的追踪，并导出
  `sse_turn_looks_complete(state)`（开过的项都 done 且至少一个）；
- `proxy/server.py`：① 收尾时先按上面判定 —— 内容完整就补 `response.completed`（带上已经发过的 output 项），
  不完整才保持原来的 `response.failed`（老行为不丢）；② 新增**空闲宽限**：给上游 socket 套 5 秒读超时，
  "挂着不发字节"且内容已完整时立刻收尾（这是"空转"的另一半 —— 以前会一直等）；连续空闲 24×5s=120s
  仍不完整才判失败；有数据就重置计数，慢但活着的流不会被误掐。

验证：
- 新增 `tests/test_terminal_repair_relay.py`（中继层，4 条）：上游关连接不发终止帧 → 补 completed 且
  带上 output 项 / 上游挂着不发字节 → 空闲宽限补 completed / 内容不完整 → 仍判 failed / 真终止帧原样转发。
  已接进 `build.sh --test` 门槛（Python 全量 37+4+31+18+8 全绿）。
- 顺带修一个我刚引入的坑：ensure-proxy 变"幂等不重启"后，**「配置」同步了新代理代码却不会重启它**
  （新代码永远不生效）→ 加 `--force-restart`，安装器这一步强制换新进程；`scripts/test-ensure-relay.sh`
  第 ⑥ 条断言"跑着的旧进程会被换掉"（pid 变化）。
- 真机：deepseek 流式 200 且日志出现 `SSE 空闲宽限 5s 已启用`；muse 冒烟 200（顺带看到 narration-only
  空转重试真实触发一次 #1/#2 后成功）。

版本 **1.1.11.31 (71)**。

### v1.1.11.30 — 让"系统升级/重启后代理掉线"自己好起来

**起因（macOS 27 升级那次，日志里坐实的链条）**：

1. App 点「配置」时 PATH 很干净，安装器用 `command -v python3` 挑解释器 → 命中 `/usr/bin/python3`
   （**Xcode 自带的 Python 3.9**），plist 就这么写死了；
2. 刚升完系统它一时起不来 → 11:04:30 起代理一直没监听（KeepAlive 重试到 11:09:51 才成功）
   → Codex 侧表现成 **"Reconnecting… waiting for network"**；
3. 代理回来时代码已经把模型切成 `opencode-go/deepseek-v4.1-flash`，路由只认 `-go`/`-zen` 后缀
   → 被当成"官方 DeepSeek 模型"转发到 api.deepseek.com → **401**。

上周加的「配置后自检」正好抓到了第 2 条（`自检① 本地代理：❌`）。这次补的是三个结构性缺口：

**① 代理生命周期只有一份实现（新 `vision/ensure-relay.sh`）**
挑解释器 → 写状态文件 → 写/刷新 plist → 起服务 → **探活验证**，安装器与 App 都调它。
解释器改成**逐个实测**（`import ssl,json,asyncio` 跑得通才算），优先级：
python.org `3.*`（版本号倒序，跳过 `Versions/Current` 软链）→ `/usr/local` → Homebrew → `/usr/bin/python3`
（仅兜底，且日志明说"依赖 Xcode/命令行工具"）。绝不再看 PATH 里第一个。
状态文件 `~/.local/share/agent-relay/relay-runtime`（key=value）：解释器、版本、上次修复时间、
上次结果 —— App 自检直接读它显示。

**② App 自己把代理救回来（新 `Sources/ProxyWatchdog.swift`）**
启动后 10 秒、每 5 分钟、系统唤醒时先探活（**端口有响应就立刻返回，平时零开销零日志**）；
没响应才调 ensure-relay.sh，顺手把"新模型自动发现"那个 launchd 任务也检查/重挂一次。
救不回来时：**菜单栏图标红点 + 面板顶部红字 + 设置里「修复本地代理」按钮**（不引入通知权限）。
不新增常驻 LaunchAgent —— App 本身是登录项，少一个零件。

**③ 带 provider 前缀的模型名也能路由**
`opencode-go/<slug>` ≡ `<slug>-go`、`opencode-zen/<slug>` ≡ `<slug>-zen`，归一化在一处（`proxy/config.py`
的 `normalize_route_model`），之后照走原有 go/zen 分支（别名表、日志格式不变），裸名行为完全不变。

**④ 自检说人话**
「配置后自检」与 App 的 `HealthCheck` 把代理从二态改成**三态**：未加载 / 加载了但进程没起来（带 launchctl
最后退出码）/ 进程在但端口不通，各自给对应的下一步；并显示当前解释器与上次自动修复时间。

**顺手修的一个 shell 可移植性 bug**：全项目 25 处 `$VAR` 后面紧跟中文标点（如 `$PORT）`），
bash 在非 UTF-8 locale 下会把标点当成变量名的一部分 → `set -u` 直接报 unbound（我写这个脚本时实测踩到）。
统一改成 `${VAR}` 写法，安装器 + 步骤文件 + 新脚本一起修。

**验证**：

- 离线（进了 `build.sh --test` 门槛）：`scripts/test-ensure-relay.sh` 6 条 —— 跳过跑不起来的解释器、
  全坏时 rc=1 且不写脏文件、兜底解释器有警告、**真起一次**（临时 label + 端口 19531 + 临时目录）端口有响应、
  优先用 python.org 而不是 `/usr/bin/python3`、已在跑时幂等；Python 侧补了前缀路由 3 组单测。
- 真机：`launchctl bootout` 掉代理后跑 ensure-proxy → **2.6 秒修好**，plist 从 `/usr/bin/python3`(3.9)
  换成 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3`(3.13.1)，端口恢复响应；
  `opencode-go/deepseek-v4.1-flash` 实测 **200**（修之前是 401）。

版本 **1.1.11.30 (70)**。

### v1.1.11.29 — 重构第四阶段：安装器拆步骤 + 配置后自检（必跑）+ 残骸清单

`codex-oneclick-setup.command` 968 行一个文件、从互斥锁一路写到汇总。这一版拆成**主脚本 + 步骤文件**：

| 文件 | 内容 |
|---|---|
| `codex-oneclick-setup.command` | 200 行：头部/参数、`log`/`die`/`ask_*` 助手、互斥锁、`sync_newer_file`，然后按顺序 `source` 下面 13 个步骤 |
| `setup/steps/10-mode.sh` | 0. 模式选择（安装 / 更新） |
| `setup/steps/20-keys.sh` | 1. 收集 Key |
| `setup/steps/30-signing.sh` | 2. 签名密码 + 自签证书 |
| `setup/steps/40-deps.sh` | 3. 依赖检查 |
| `setup/steps/50-backup.sh` | 4. 备份旧配置 |
| `setup/steps/60-models.sh` | 5. 生成 models.json |
| `setup/steps/70-defaults.sh` | 6. 默认模型 / base_url / bearer |
| `setup/steps/80-agents-mcp.sh` | 7. AGENTS.md + MCP 搜索 |
| `setup/steps/90-proxy.sh` | 8. 本地代理 |
| `setup/steps/100-patched-app.sh` | 9. ChatGPT-Patched.app |
| `setup/steps/110-archive-off.sh` | 9b. 已停用项（留着提醒别回退） |
| `setup/steps/120-summary.sh` | 10. 汇总 |
| `setup/steps/130-selfcheck.sh` | 11. **配置后自检（新增，必跑）** |

**踩过的坑写在文件头**：这个脚本是 zsh 且 `SCRIPT_DIR="$(dirname "$0")"`；zsh 默认 `FUNCTION_ARGZERO`，被 `source` 的文件里 `$0` 会变成那个步骤文件 —— 所以**路径推导一律留在主脚本**，步骤文件只用已经算好的 `SCRIPT_DIR`。

**验证**（没法拿新机器测，就用这三条）：

1. 步骤文件与主脚本 `zsh -n` 全部通过；
2. 把主脚本 + 13 个步骤按 source 顺序重组，与拆分前的 968 行逐行比对：**除"新增自检"和下面那条 `RES_DIR` 兜底外，一行不差**；
3. 从**打包好的 App 包**里拷出 `codex/` 目录，用假 `HOME` 跑了一次完整的更新模式（`--noninteractive --skip-patch --skip-proxy-start --update`）—— 走完模式选择/Key/依赖/备份/模型表/默认模型/AGENTS/MCP/代理文件/汇总/自检，退出码 0；
4. 顺手修掉一个开发期踩坑：直接从**仓库**跑安装器时没有 App 包里那个 `resources -> .` 软链，会在"生成 models.json"报"模板文件缺失"。现在用 `RES_DIR` 兜底（App 包里 `RES_DIR=resources`，仓库里 `RES_DIR=.`），两种布局都跑通了。

**配置后自检**（新增）：固定写进日志的是 ① 运行环境（macOS 版本、架构、python3 版本、HOME）② 三个关键服务（launchd 本地代理 / `~/.codex-deepseek/config.toml` / `ChatGPT-Patched.app`）③ 每条失败的**下一步**（看哪个日志、跑哪条命令）。只报告不中止，失败项在日志里一眼可见。

**残骸清单（没删，等你点头）**：`/Applications` 里 5 个 `.bak-*` 旧副本、`dist/` 504 MB（47 个历史版本的 DMG/ZIP）。清单和体积见本次交付说明，确认后我再删。

版本 **1.1.11.29 (69)**。

### v1.1.11.28 — 重构第三阶段：本地代理拆包（纯搬移，行为不变）

`relay.py` 原来是 **3793 行 / 107 个顶层符号**的单体脚本（协议桥、搜索边车、工具修补、Muse 兼容、SSE 重写、HTTP 服务全在一个文件里）。这一版拆成薄入口 + `proxy/` 包：

| 文件 | 内容 | 行数 |
|---|---|---|
| `relay.py` | 入口 + 兼容层（launchd 路径没变） | 55 |
| `proxy/config.py` | 配置/常量/日志/推理档位注册表 | 284 |
| `proxy/bridges_chat.py` | Responses ⇄ Chat Completions 桥 | 550 |
| `proxy/bridges_messages.py` | Responses ⇄ Anthropic Messages 桥 | 309 |
| `proxy/toolfix.py` | 工具调用 / JSON 参数 / 历史修正 | 261 |
| `proxy/search_sidecar.py` | 联网旁路 | 302 |
| `proxy/muse.py` | Muse 兼容层 | 319 |
| `proxy/apply_patch.py` | apply_patch 工具改写 | 147 |
| `proxy/sse.py` | SSE 流改写引擎 | 609 |
| `proxy/server.py` | Proxy 类（路由/上游转发）+ main() | 1218 |

**怎么证明是纯搬移**：把 107 个顶层符号逐个按源码片段比对，**全部逐字节一致**（只多了模块 docstring / import / 空行），另有静态检查确认每个模块引用的全局名字都能解析（没有漏 import），且模块依赖图无环。

配套改动：

- **入口保留兼容层**：老测试是用 `spec_from_file_location` 直接加载 `relay.py` 再取 `vp.<符号>` 的，所以入口把各模块的顶层符号重新导出一遍，这些测试（66 个用例）与 Muse 兼容自检（13 项）全部照旧通过；
- `check-drift.sh` 改成**整目录递归比对**（含 `proxy/` 子目录），不再只比几个固定文件；
- `docs/gen-model-matrix.py` 改成从 `proxy/` 包里抠常量（以前只读单文件文本）；
- **顺带修掉一个原有的静默 bug**：`_perform_web_search` 的 env 兜底用到了 `pathlib` 但整个文件**从没 import 过它**，而那一圈是裸 `except: pass` —— 结果是"环境变量里没有 ZEN_API_KEY 时，去 env 文件里找 key"这条兜底永远静默失败。补上 `import pathlib`。

真机冒烟（就是这台，代理已换成拆包版本）：DeepSeek `bridge=None status=200`、GLM `bridge=chat-fallback status=200`（命中 503→chat 桥回落）、Muse `status=200`，日志零 Traceback；跑着的 Codex 长请求（2.7 MB body）同样 200。

版本 **1.1.11.28 (68)**。

### v1.1.11.27 — 重构第二阶段：界面代码拆开（纯重构，界面一模一样）

`App.swift` 1265 行一个文件装着整个界面（应用壳 + 仪表盘 + 图表 + 设置 + 自检行），改任何一处都要在这一个文件里翻半天。这一版把它按职责拆开：

| 文件 | 内容 |
|---|---|
| `Sources/App.swift` | 应用壳：`@main`、菜单栏图标、`AppDelegate`（117 行） |
| `Sources/Views/DashboardView.swift` | 主面板（原来是 `ContentView`，改叫 `DashboardView`） |
| `Sources/Views/ChartViews.swift` | `MonthChartView` / `CostBar` |
| `Sources/Views/QuotaViews.swift` | `QuotaRow` |
| `Sources/Views/SettingsViews.swift` | `SettingsView` / `GoSettingsContent` |
| `Sources/Views/SelfCheckViews.swift` | `HealthCheckRow` / `WidgetSelfCheckRow` |

**怎么确保"界面一模一样"**：拆完把新旧源码逐行比对（去掉空行/注释/import 后 **1122 行 vs 1122 行完全一致**），只有 `ContentView` → `DashboardView` 这一次改名 —— 属于纯搬移，不是重写。

顺带清掉两条编译告警（构建现在 **零告警**）：

- `onChange(of:perform:)` 在 macOS 14 起已废弃 → 改成两参数版本；
- `WidgetDataStore` 里一个"永远没被改过的 var"。

`build.sh` 的源码清单改成**递归扫描 `Sources/`**（支持 `Views/` 子目录），拆文件不会再出现"打包时才编译失败"。

版本 **1.1.11.27 (67)**。

### v1.1.11.26 — 重构第一阶段：用量管线的规则收敛成一份（纯重构，行为不变）

起因：四周内为修数据问题发了 18 个版本，补丁层层叠加 —— 同一条"不许丢明细"的规则在 4~5 个地方各写了一遍（`preferDetail`、两套路径各自的守卫、`applyUnionDetail`、`daysMissingDetail`），改一处漏一处，于是"纯色 / 差一天 / 按 Key 对不上"换着形态复发（9/19–9/23 复发 4 次）。

这一版不加功能、不改口径，只做结构：

- **`UsageMerge`（合并规则唯一真源）**：只增不减、明细优先（纯总额要明显更大 >5% 才盖掉明细）、半窗不冲整天（旧的更大 >0.1% 就保留）、按 Key 覆盖、并集自愈（<98% 拒绝替换，纯总额且 ≥90% 时等比归一）。日常刷新与按天回填**都只调它**。
- **`UsageRows`（行解析唯一真源）**：微美分换算 + `createdAt` → 北京时间日的映射（走 `ChartFormatters.day`）+ 一行同时算进"按模型"和"按 Key"两份拆分。
- **删掉老 `/_server` 整条回落链**（`fetchViaWorkspace` / `fetchWorkspaceCost*` / `fetchHARFallback` / `parseServerFnCost` / `cacheServerText` / `lastServerText`）：该接口随控制台改版已 404，回落只会把 9/19 的 HAR 旧数据当成本日数据；现在失败 = 保留旧快照 + 报错。
- **新增密钥列表接口**：`GET console/api/service-accounts`（items[].keys[] 带 id/name/status/revokedAt），替代已失效的 `/workspace/<ws>/keys` HTML 抓取，顺带过滤吊销的 Key。
- **补测试**：`Tests/UsagePipelineTests.swift` + `scripts/test-usage-pipeline.sh`，8 组 33 条断言，钉死上面每条规则（含"没带 keyId 的行算总额不算按 Key"这种边界）。离线、不联网、`build.sh --test` 里是门禁。
- **拆文件**：`CostCrawler.swift` 960 → 260 行，拆出 `ConsoleUsageAPI`（网络/游标/解析）、`UsagePipeline`（回填/进度/落盘）、`UsageCostModels`（DailyCost/MonthlyCost）、`ChartFormatters`（日界）。

行为、数字口径（北京时间 0 点）、配额来源（官方 `go/status`）一律没变。

版本 **1.1.11.26 (66)**。

### v1.1.11.25 — 重构第零阶段：版本号单一真源 + 测试门槛（纯流程，行为不变）

- **单一版本源**：新增 `./VERSION`，`build.sh` 读取它推导 `CFBundleShortVersionString` + `CFBundleVersion`（以前手改 4 处，25 个提交里改了 19 次）；
- **测试门槛聚合**：`./build.sh --test` 一次跑齐 drift 检查、配额解析自检、密钥解析自检、用量管线自检、Python 代理全量测试；正式打包走同一套门槛；
- **README 拆分**：650 → 200 行，历史条目移到本文件，README 只留简介 + 最近三版；
- 下载直链由构建时自动对齐当前版本号（以前漏改就 404）。

版本 **1.1.11.25 (111125)**。

### v1.1.11.24 — 日界统一成「北京时间 0 点」+ 修「今日总额和今日模型不同口径」

**你拍板的：要 0 点刷新。** 这一版把全 App 的"天"统一回 **Asia/Shanghai 0 点翻页**（柱子、今日卡片、图例、回填窗口、小组件近 7 天全部一致）。

顺带修掉你截图那个 bug —— 同一个"今日"里两套口径：

- 「今日模型」的取数走 UTC 日（= 9/22，还有 $2.93）
- 「今日」那个总额走本地日（= 9/23，刚过 0 点 → $0.00）

根因是 `MonthlyCost.todayEntries()` / `todayEntries(for:keyId:)` / `fetchCostTodayPerKey()` 各自**自带一份 Asia/Shanghai 格式化器**，而 `ChartFormatters.day` 当时是 UTC —— 两套口径同时生效。现在这三处全部改成调用 `ChartFormatters.day`，**日界只由一处定义**。

配套改动：

- `ChartFormatters.day` 与 `BillingCycle.tz` 回到 `Asia/Shanghai`（月/账期窗口、小组件、图表自动跟随）；
- **停用 `cost-by-day` 的逐日对账**：官网那份是 UTC 日口径，拿它缩放/降级会把本地日金额改回 UTC 日（`cost-by-day` 只保留"哪些天有数据"的兜底作用，金额以逐条 `rows` 为准）；
- 一次性迁移：`usageDayConvention` 由 `utc` 改 `local`，首次运行自动作废旧快照 + 回填标记并重拉 30 天明细（约 1 分钟）；
- 额度（5h/周/月）仍走官方 `go/status`，不受影响。

**已知代价**（你已确认接受）：逐天金额不再与官网 UTC 日逐天 0 差，实测每天差 $0.02–0.16；账期/自然月总额本身不受影响（同一批行求和）。

版本 **1.1.11.24 (65)**。

### v1.1.11.23 — 修「按 Key 的用量对不上总额」

现象：账期里「所有密钥」$6.10，而两个 Key 相加只有 $4.43。控制台核对（同一时间窗）：

| 口径 | 控制台 | 我们（修前） |
|---|---|---|
| 合计 | $6.50 | $6.12 |
| 方泽恩 | **$6.43** | $4.48 |
| 丁雁 | **$0.06** | $0.04 |
| 没有 keyId 的行 | $0（0 条） | — |

按天定位：缺口**全在今天**——当天总额 $2.24，按 Key 只有 $0.66。

根因（11.17 引入的副作用）：改成 `since=` 增量后，每次只拿"最近一段"的行，而**按 Key / 按模型的当日拆分必须用整天的数据**；片段金额比累计值小，被"只增不减"护栏挡掉 → 按 Key 卡在某个小数不再增长（当天总额因为走官方 `cost-by-day` 对账会继续涨，于是两边对不上）。

修复：

1. **今天（UTC 日）每次刷新整段拉一次**，与增量行按 `id` 去重后合并 —— 当日拆分重新变成"整天口径"；
2. **回填的"缺明细"判定加上按 Key 覆盖**：某天"按 Key 合计"不足当天总额 90% 也算缺明细，重抓那天（控制台每一行都带 keyId，正常应≈100%）。

版本 **1.1.11.23 (64)**。

### v1.1.11.22 — 修「小组件和主 App 差一天」+ 自然月多算了一天

改成 UTC 日界（11.16）后，**有两处还在用本地日历取日期、却按 UTC 格式化成 key**，整段窗口就偏了一天：

- **小组件「近 7 天」**：`Calendar(identifier: .gregorian)` 没设时区 → 取的是本地 0 点（= UTC 前一天 16:00），转成 key 后整体前移一天 → 和主 App 对不上（你截图就是这个）。
- **主 App「自然月」窗口** (`ChartWindow`)：同样问题 → 月界取本地 9/1 00:00（= 8/31 16:00Z）→ key 变成 `2026-08-31`，于是**多算了上月最后一天、少算了本月最后一天**。实测「本月花费」显示 **$30.95**，正确口径（UTC 自然月 9/1–9/30）是 **$29.69**（差的就是 8/31 那天的 $1.29）。
- 两处都改成 `BillingCycle.calendar`（UTC），和 `ChartFormatters.day` 口径一致。
- 版本 **1.1.11.22 (63)**。

### v1.1.11.21 — 图例/今日模型改用官方显示名（"GPT 5.6 Luna" 而不是 slug）

- 用户问「GPT 5.6 Luna 前面的 GPT 去哪了」：**Codex 模型选择器里是 `GPT-5.6-Luna (Go)`、Go 配额面板也写 `GPT 5.6 Luna`**，只有费用图的图例和今日模型条显示的是**原始 slug**（小写 `gpt-5.6-luna`），看着就像"GPT 没了"。
- **顺带查清 Codex 模型选择器里那条 `5.6 Luna (Go)`**：`models.json` 里写的是 `GPT-5.6-Luna (Go)`，是**Codex 自己把开头的 `GPT-` 吃掉了**（同批的 DeepSeek/Grok/Hy3 显示名都没被动）。绕开办法：显示名改成**空格写法** `GPT 5.6 Luna (Go)`（与官方文档 "GPT 5.6 Luna" 一致），已写进 `DISPLAY_NAME_OVERRIDES`，下次「配置」即生效。
- 现在图例与今日模型条统一走 `ModelPalette.displayName()`：**优先用 Go 配额表里的官方名字**（GPT 5.6 Luna、Kimi K3、GLM-5.3、MiMo-V2.6-Flash…），拿不到才退回 slug；灰度「其他」保持原样。
- 版本 **1.1.11.21 (62)**。

### v1.1.11.20 — MiMo 2.6 两个新模型：五项能力直连实测校准

绕开本地代理、**直连网关**对 `mimo-v2.6-flash` / `mimo-v2.6-pro` 逐项实测（避免被代理兜底掩盖真实行为）：

| 项目 | 实测结果 | 处理 |
|---|---|---|
| 上下文 | models.dev：**1,048,576（1M）**，输出 131072 | 保持 1M ✓ |
| 推理档位 | `low` ✓ `medium` ✓ `high` ✓；`minimal` / `xhigh` / `max` 一律 **400 Invalid request parameters** | 之前只写 `high`（把低/中档藏掉了）→ 写进 overrides 为 low/medium/high（默认 low）；代理 clamp 会把 xhigh/max 夹到 high |
| API 格式 | `/responses` **503 Endpoint is unavailable**，`/chat/completions` **200** → 只支持 chat | 加进代理 chat 桥名单（`RESPONSES_FALLBACK_MODELS`），经代理实测 **200**（日志：`responses->chat fallback engaged`） |
| 联网 | chat 端点无原生 search | 由代理 sidecar 代搜（日志确认 `injected synthetic web_search`）✓ |
| 图片 | 带图请求实测 **200** | models.json 声明 `text+image+audio` ✓（models.dev 还列了 video/pdf，Codex 白名单不接受，故意不收） |

- **顺带修 `mimo-v2.5-pro` 的档位**：实测 `low`/`medium`/`high` 可用（`minimal`/`xhigh`/`max` 400），但配置里只写了 `high` → 已补成 low/medium/high。`mimo-v2.5` 则**什么档位都收**（minimal→max 全 200，等于忽略这个参数），保持 low/high/max 不动；`mimo-v2.5-pro` **不支持图片**（发图 404，models.json 声明 text-only ✓ 本来就是对的）。

顺带一条观察：探测时 **整个 MiMo 家族**的 `/responses` 都是 503（v2.5 / v2.5-pro 同样），而 DeepSeek 200 —— 说明这是 MiMo 只挂在 chat 端点上，不是我们的配置错。

版本 **1.1.11.20 (61)**。

### v1.1.11.19 — 配色改成「只有 Go 配额表里的模型有颜色」+ 不再配置 Zen 模型

- **配色（按你的要求）**：图例、柱子、今日模型条统一按「Go 配额表」分色 —— 表里的模型各自有颜色，**表外的全部合并成灰色「其他」**（`omen-alpha`、`union-alpha`、各种免费 Zen…）。以前它们各占一格，还常被标成"已下架"（比如 `mimo-v2.6-flash` 明明在线却进了那行提示）。
- **内置兜底配额表 28 → 30 行**：补上 `mimo-v2.6-pro`、`mimo-v2.6-flash`、`grok-4.7`，首装/离线时也能正确分色。
- **以后不再配置 Zen 模型（含免费 Zen）**：`model_discovery.py` 默认不再往 `models.json` 写 `*-zen`，并会剪掉已有条目（要临时装回：`OPENCODE_INCLUDE_ZEN=1`）。本机实测 42 → **32 个模型**（30 Go + 2 官方 DeepSeek），旧文件备份在 `~/.codex-deepseek/models.json.bak.*`。
- 记忆管线（记忆提取/合并）跟着从 `mimo-v2.5-free-zen` 换成 `mimo-v2.5-go`（Zen 移除后必须换，否则会指向不存在的模型）。
- 版本 **1.1.11.19 (60)**。

### v1.1.11.18 — 「环境自检」新增运行环境一行（macOS 版本 / 构建 SDK / 最低要求）

- 背景：用户换了 macOS 27 的机器，问"这个软件适配吗"。报告里能一眼看出「系统版本 vs 我们声明的构建 SDK 与最低要求」，不用再猜。
- 现在自检报告第一行是：`运行环境：macOS 26.6.2 (25G83) · 小组件 1.1.11.18 · 构建 SDK macosx26.0 · 最低要求 macOS 14.0`。
- 构建产物也补上了 `DTSDKName` / `DTPlatformVersion`（App 和小组件扩展都有），以后查"这份包是用哪版 SDK 编的"不用再翻构建日志。
- 版本 **1.1.11.18 (59)**。

### v1.1.11.17 — 日常刷新改走官方增量接口（`since=`），一次约 2–3 秒

**全网核对结论（2026-09-22）：「按天 × 按模型」的聚合接口并不存在。**

- 线上控制台 bundle 只暴露 `cost-by-day` / `models` / `summary` / `export` / `go/status`，没有任何 groupBy 或 day-model 聚合；
- 官方公开的 OpenAPI（`opencode.ai/openapi.json`，162 个路径）里**根本没有 usage 相关端点**；
- 生态里最成熟的第三方实现 `xhang1108/opencode-usage`（Chrome 扩展）也是**逐条拉 `rows`（100 条/页）客户端自己聚合**，它的 changelog 明确写着「从已下线的 RSC `/_server` 爬虫迁移到 Console Usage API」——也就是说，老接口确实死透了，大家都只能这么拿。

**但挖到两个官方参数（实测有效）：**

| 参数 | 效果 | 实测 |
|---|---|---|
| `since=<ISO8601>` | **增量**，到边界即停 | `since=05:00` → 只回 108 条；不加 `since` 时同一游标会一路退回前一天 |
| `range=all` | 全量历史（不受 30 天上限） | 第一页与 30d 相同，游标可继续往前 |

日常刷新现在这样走：记下 `lastRowSyncAt`，下次用 `since=上次-2h`（2 小时重叠兜"迟到入库"的行）；没有同步记录、或间隔超过 24 小时，才退回 4×6h 切片。
**实测：118 行 / 2 页 / 2.3 秒**（之前是 24 小时窗口十来页）。

同时复核：UTC 日界之后 **30 天逐天对账 0 差**（没有一天超过 $0.005）。

版本 **1.1.11.17 (58)**。

### v1.1.11.16 — 用量明细「又快又准」：日界改成和官网一样的 UTC

- **修「数字和官网对不上」**：官网 `cost-by-day` 的「天」是 **UTC 日** —— 实测 9/18：UTC 日 = **$0.1242**（= 官网显示值），而我们原来按北京时间切 = **$0.2184**。跨日那 8 小时被算进相邻两天，逐天差 3–8%。现在**统一按 UTC 日**：图表、明细、回填窗口、自然月/账期窗口边界全部同一套日历。实测最近 7 天**逐天 0 差**：

  | 日期 | 我们 | 官网 |
  |---|---|---|
  | 9/16 | 1.5844 | 1.5844 |
  | 9/17 | 2.0916 | 2.0916 |
  | 9/18 | 0.1242 | 0.1242 |
  | 9/19 | 2.1858 | 2.1858 |
  | 9/20 | 1.6165 | 1.6165 |
  | 9/21 | 0.0790 | 0.0790 |
  | 9/22 | 0.4078 | 0.4078 |

- **代价（说清楚）**：凌晨 0–8 点看到的「今日」是 UTC 的今天（= 北京时间昨天 8 点到现在），这样才和官网完全一致。
- **一次性迁移**：首次运行会把本机"旧口径"存下来的数据整体作废重建一次（写 `usageDayConvention=utc` 标记），避免新旧口径混着显示。
- **速度（实测）**：官方接口这几天自己变快了（`rows` 每页 **4–6s → 1–2s**），加上我们已经上了的「合成游标 + 按天并行 + 只抓缺口」：**30 天全量重建 16,922 行 ≈ 1 分钟**（以前 10–17 分钟），日常刷新十几秒。
- 版本 **1.1.11.16 (57)**。

### v1.1.11.15 — 换账号不再串号：设置里新增「清除用量缓存」

- **问题**：刷新是"保留旧天 + 合并新数据"的增量逻辑，所以**退出登录换到别的账号后，上一个账号的历史天会被原样保留在图上**，新账号的数据又并进来 —— 两个账号的用量串在一起（用户问到过这一点）。
- **自动处理**：每次刷新都会用官方 `go/status` 的 `subscriberUserId`（`acc_…`）核对账号；**账号一变，本机用量缓存整个作废**（快照三条通道 + 回填标记），随后按新账号从零重建。cookies 与 Key 不动。
- **手动入口**：设置 →「小组件自检」一排新增 **「清除用量缓存」** 按钮（带二次确认），换账号后不放心就点一下，再回主界面点「刷新」重建。
- 清缓存只删本机这份"历史用量/费用/密钥列表"快照，**不会**动账号、Key 或服务器上的任何数据。
- 版本 **1.1.11.15 (56)**。

### v1.1.11.14 — 补齐用量修复：半截窗口不落盘 + 官方总额归一

打 1.1.11.12 时只做了"别用更小的数据覆盖"，但**回填补明细那条路**还是会拿半截数据盖上去（实测：9/19 被回填写成 $0.41，官方 $2.1858）。这一版补上：

- **回填严格"整窗才算数"**：某一页失败时，这个时间窗的残留行**一律不落盘**（宁可不补，也不要用半天数据冒充整天）；这天保持"缺明细"，下次刷新重抓。
- **官方总额归一到官网口径**：`cost-by-day` 只对**已结算的整天**给总额（今天那份还是 0，所以只对 >0 的天对账）。对账时：
  - 明细比官方少一点点（<10%，属于日界/舍入级别）→ **把各模型等比归一到官方总额**，柱子上的钱与官网完全一致，颜色比例仍来自真实明细；
  - 明细比官方少很多（≥10%，说明只有半天）→ 先按官方总额显示（钱先对），并排队重抓明细。
- **并集自愈不再"用半天顶账"**：`applyUnionDetail`（上次给"纯色自愈"加的那段）以前无条件用"各 Key 明细的并集"替换当天数据 —— 并集只有半天时会把刚对上的官方总额又顶回成 $0.40。现在并集金额明显偏小就拒绝替换；只差一点点（日界/舍入）时按官方总额等比归一，既保钱又拿到颜色。
- **修「套餐生效日期显示成今天」**：官方 `go/status` 的时间戳带毫秒（`2026-10-19T02:02:53.000Z`），默认 `ISO8601DateFormatter` 解析不了小数秒 → 静默退化成"现在 ± N 小时"的兜底值。现在两种格式都试。
- **实测结果**：9/19 从 $0.40 恢复为 **$2.1858（= 官网口径）**、6 个模型有颜色；月额度 **6%**（与官网一致）；到期时间 **10/19 10:02**、周重置 9/21 08:00、5 小时重置 9/21 00:06，全部与官网一致。
- 版本 **1.1.11.14 (55)**。

### v1.1.11.13 — 修「App 卡死/窗口都画不出来」：重签后钥匙串授权框把界面构造卡住

- **症状**：本地重新打包（ad-hoc 重签）后打开小组件，窗口迟迟不出来、"刷新"没反应，桌面上挂着一个钥匙串授权框；实测两个实例的主线程都卡在 `SecItemCopyMatching`。
- **根因**：`Sources/App.swift` 里 `@State private var apiKey = KeychainStore.load()` —— 这行在**视图属性初始化**时就**同步读钥匙串**。每次重签都会让钥匙串里那条 `com.steve233.opencodego.apikey` 的 ACL 失效，macOS 弹授权框等用户点，界面构造于是被阻塞（连 window 都来不及画）。
- **修复**：① 属性初始化不再读盘，改到 `.task` 里；② 读 Key 一律走 `resolvedKey()`，并把顺序改成 **App Group → env 文件 → 钥匙串**（一键配置必写 env，正常路径根本不碰钥匙串）；③ 环境自检里那处直接读钥匙串也一并改掉。
- 版本 **1.1.11.13 (54)**。

### v1.1.11.12 — 修「历史用量偏小」+ 月用量百分比和官网对不上

- **修「明明昨天用了 $2，图上只有 $0.5」**：明细是每次刷新拉最近 24 小时，而 **24 小时窗口只覆盖"边界那天"的一部分** —— 它把这天整天已经存好的明细**覆盖成了晚上那一小段**。实测：9/19 整天（rows 口径）$2.1858，而「19:40 之后」那一段正好 $0.5218，界面就显示成 $0.45。现在三道保险：
  1. 24h 窗口的行数据只在"不少于已存"时才覆盖那天（用量只会累加，明显更少就是半天数据）；
  2. 每次刷新拿官方 `cost-by-day` 的**每日总额对账**：某天明细比官方总额少 5% 以上，立刻改用官方总额显示（**钱先对**），并把这天重新排进"缺明细"队列；
  3. 回填补明细时，允许"新的整天数据更全就替换旧数据"（以前是"有明细就跳过"，所以半天明细永远修不回来）。
- **修「月用量百分比和官网差 1%」**：官网那三个百分比来自控制台 `GET /console/api/go/status`（`usedMicroCents / limitMicroCents` **四舍五入**），而我们在用的是网关 `/zen/go/v1/usage`，它是**向下取整** —— 实测 5.72%：官网显示 6%、网关给 5%。现在优先用控制台官方口径，网关只做兜底；月度的重置时间改用订阅周期 `access.endsAt`（网关那个接口压根不给月度 resetsAt）。
- 版本 **1.1.11.12 (53)**。

### v1.1.11.11 — Muse Spark 兼容层（依据 muse-codex-compat）

**背景**：Muse Spark（Meta 后端，走 opencode Zen/Go）的 tool-schema 校验与 tool-call 流式行为和同网关的 DeepSeek / GLM / MiMo 都不一样 —— 同一份 Codex payload，只有它会挂：`400 Invalid JSON schema`、`400 Recursive JSON schemas are not currently supported`、工具名带点号导致 Codex 报 `unsupported call`、以及"只写「马上改」却不调用工具"的空转。

**代理里新增的改写（全部只对 `muse-spark*` 生效，其他模型 payload 字节不变）**：

1. **修空 schema stub**：Codex 给延迟工具发的 `{"type": {}, "description": {}}` 非法 → 修成 `string`（只走 schema 语义子键，不会误伤名字就叫 `description` 的属性）。
2. **本地 `$ref` 就地展开**：Meta 不支持递归 schema；展开后爆量（>3 倍且 >200 KB）就放弃这次改写，宁可不修也不撑爆请求。
3. **工具 schema 嵌套砍到 8 层**（实测第 9 层起必拒）。
4. **`strict` 保险放松**（实测不是根因，属廉价保险）。
5. **响应侧拆点号工具名**：`multi_agent_v1.spawn_agent` → `name=spawn_agent` + `namespace=multi_agent_v1`，流式和非流式都做。
6. **空转兜底**：请求尾补「要么调用工具、要么给最终答复」的硬约束（`instructions` + `input` 末尾各一条）；流式响应先缓冲判断，确实空转就用同一份请求体重发（最多 2 次，同一份响应 2 分钟 6 次熔断），最后一次不管怎样都原样发给客户端，绝不把调用方吊着。

**开关**（写在 `~/.config/agent-relay/env`，不改代码就能关）：
`RELAY_MUSE_SCHEMA_FIX` / `RELAY_MUSE_NO_PREAMBLE` / `RELAY_MUSE_STALL_RETRY` / `RELAY_MUSE_TOOLNAME_FIX`

**验证**：13 项离线断言全过（Muse 命中、非 Muse 字节不变、空转判定不误判回显的 instructions），实机 Muse / DeepSeek / GLM 请求各一条均 200，非 Muse 日志无任何 muse 改写行。

**注意**：Muse 的流式响应现在会先缓冲再吐（要判断是否空转），所以它表现为"想完一次性出现"，不再逐字流式。另外 `muse-codex-compat` 技能（探针脚本 + 离线测试 + 实测限制清单）已一起放进 App 包的 `skills/` 目录。

版本 **1.1.11.11 (52)**。

### v1.1.11.10 — 修「别的电脑点配置失败、日志停在半路」（zsh glob 静默杀脚本）

- **症状**：新机器上点「配置」，日志停在「无需同步：…（内容一致）」那一行就没下文了，只显示「上次配置失败」，**一句错误都没有**。
- **根因**：安装器是 zsh 脚本，而 zsh 默认 `nomatch` —— 只要有一个 **glob 匹配不到任何文件，整个脚本立刻退出（status 1）**，且只往 stderr 吐一句 `no matches found`。脚本里有一行是「如果装了 python.org 的 Python，就跑一次 Install Certificates 修证书」：机器上**没装 python.org Python 时这条 glob 不匹配 → 脚本当场死掉**，后面的本地代理、模型发现、副本重建全都没执行。用同样的路径复现：老脚本 `:694: no matches found …` 退出码 1，日志正好停在那一行。
- **修复**：脚本开头 `setopt null_glob`（匹配不到就当空列表，跳过而不是死掉）；另外把「失败 rollout 归档」那处的 `*.archived-*.jsonl` 一起保护（空目录同样会触发这个坑）。
- **顺手加保险**：退出码非 0 时脚本自己补一句 `ERROR: 配置脚本异常中断（退出码 N）`，以后不会再有"日志戛然而止、查不出原因"的情况。
- 版本 **1.1.11.10 (51)**。

### v1.1.11.9 — 历史明细「被冲掉能自愈」+ 自然月「刷新」真的会抓数据

- **修「重启之后 9/1–9/18 又全变纯色，点刷新也没用」**：历史明细回填以前是一次性闩锁（`historyBackfillDone` 置位后再也不跑），明细一旦被某次"粗数据"覆盖就永久补不回来。现在改成**按需修复**：快照里还有"只有每天一个总额、没有模型维度"的天，就自动重跑回填；跑完仍补不上的天会记下来，同样的缺口不重复打接口。
- **最后一道护栏**：同一天的新数据只有 `(total)`、旧数据却有逐模型明细时，**保留旧的**。老 `/_server` 回落、HAR 缓存、cost-by-day 兜底这几条路径都不可能再把已经细化过的历史冲成纯色。
- **修「自然月里点刷新没反应」**：自然月视图以前只重读本地缓存、根本不抓数据，现在和账期一样真抓一次，抓失败才退回缓存。
- **回填补齐更耐造**：单页失败会重试 4 次（原来是失败一次就整轮中断，只爬到几小时前就停了）；半轮中断不再写"已尝试"备忘，下次刷新从游标接着爬；长跑期间还会上锁，避免两个爬虫同时改游标互相拖。
- **回填提速（官网改版后最大的性能坑）**：新控制台的 `usage/rows` 是 **100 条/页封顶**、**每请求服务端 4–6 秒**（实测 TTFB），30 天 1.7 万条 = 173 页 → 串行翻要 17–20 分钟。游标其实只是 base64 的 `{"createdAt","id"}`（keyset），于是改成**自己造游标直接跳到缺的那天、按天 4 并发**抓，只抓缺口；24 小时刷新也切成 4 段并行（约 1 分钟 → 约 20 秒）。实测一轮 22 天回填 12,876 行约 9–10 分钟跑完。
- **回填进度条**：图例下方一条橙色细进度条 +「历史明细补齐中 X/Y 天」，回填期间每 5 秒刷新一次；跑完**自动上色**（不用再点一次「刷新」）。
- 版本 **1.1.11.9 (50)**。

### v1.1.11.8 — 修「401 Missing API key」：请求没带凭据也不再裸奔

- **修 Codex 里那条 `401 Unauthorized: Missing API key`（带 cf-ray）**：上游实测能区分两种 401 —— 不带 Authorization 回 `Missing API key.`、key 错了才回 `Invalid API key.`。也就是说那条报错**不是 key 失效**，是请求压根没带凭据（config.toml 少了 `experimental_bearer_token`，或被「清除」删过）。代理现在在 Go/Zen 路由上**自己补 Go Key**：客户端没带 Authorization 也照常发得出去。本机用同一条无凭据请求实测：**修前 401，修后 200**。
- **修「点了配置也不生效」的两个坑**：① 同步代理文件以前只比 mtime，本机那份只要"看着更新"就永远跳过覆盖（日志写"本机更新，无需降级"）—— 改成按内容比对，有差异先备份旧文件再覆盖；② `experimental_bearer_token` 行被红色「清除」删掉后，再点多少次「配置」都补不回来（老脚本只替换已存在的行）—— 现在缺这行会自动补在 `wire_api` 后面。
- **502 不再是一句空话**：代理把 `502 Upstream proxy request failed` 带上真实异常类型与摘要，TLS / DNS / 超时一眼可辨。
- 版本 **1.1.11.8 (48)**。

### v1.1.11.7 — 历史回填进度可见

- 图表图例下方新增一行进度提示：**「历史明细补齐中：X/Y 天已带模型明细（后台拉取，约 2–3 分钟；补完请再点一次「刷新」看到颜色）」**，补完自动消失。
  起因：回填是在刷新成功后才在后台启动、跑完也不会自动重绘界面，用户容易以为"点了刷新没反应"。
- 提醒：回填只在**刷新成功后**触发（点一次「刷新」或等 5 分钟自动那轮），中途退出不影响（游标存本地可续）。
- 版本 **1.1.11.7 (47)**。

### v1.1.11.5 — 历史明细回填 + 已删除的 Key 不再出现 + 账期日期体检

- **修「账期之前的日期全是纯色」**：新接口的 `cost-by-day` 只有每天总额，改版前的历史天没有模型维度。新增 **历史明细回填**：分页拉 30 天 `usage/rows`（约 1.7 万条 = 170 页，页间 0.15s 礼貌间隔），把历史按天按模型补回来；游标存 UserDefaults，可中断可续，**一次刷新在后台跑完**（不阻塞界面）。实测：自然月 19 天里 **17 天恢复成多模型彩色**，剩下 2 天（9/13、9/18）本来就只用了 1 个模型。
- **修「只有所有密钥是纯色、按 Key 却有颜色」**：`cost-by-day` 的兜底数据每轮会**覆盖**回填好的历史明细 → 加了两道保险：① 兜底只填「没有明细的天」，绝不覆盖；② **并集自愈**：只要「各 Key 明细的并集」比当天更细，就用并集。
- **修「只有 2 把 Key 却显示 3 个」**：下拉框以前会把「明细里出现过的 Key」也并进来，于是**已删除的 Key** 以裸 id 出现。现在只列控制台密钥列表里的 Key（已删除 Key 的历史用量仍保留在「所有密钥」里，与控制台的 Legacy 口径一致）。
- **账期日期体检**：环境自检的「大体检②」现在还会用官方 `monthly.resetsAt` 反推账期区间（标题 + 生效/到期时间），拿不到会明说。
- 版本 **1.1.11.5 (45)**。

### v1.1.11.0 — 大体检 + 统一数据源（今日模型不再和图表打架）

- **修「今日模型和实际用量对不上」**：这一块以前单独调老接口（`fetchCostTodayPerKey`），新控制台上线后两套数据源打架 —— 实测同一天同一个 Key：`dailyByKey`（新接口 rows）$1.12 vs 老接口 $0.60。现在**统一从同一份当日数据派生**：今日模型取 `daily` 今天那格、按 Key 取 `dailyByKey` 今天那格；实测四源已完全一致（$1.165）。
- **`availableKeys` 会并上明细里出现过的 Key**，下拉框不再漏。
- **环境自检升级成「大体检」**（设置页 → 环境自检）：
  - 大体检①：快照四源对账（今日 daily / 今日模型 / 按Key明细 / 按Key汇总），不一致直接报偏差
  - 大体检②：直连官方 `/zen/go/v1/usage`，把 rolling/weekly/monthly 三档百分比打出来，与我们界面显示并列对照
  - 大体检③：Go 配额表抓取状态（多少行、多久前抓的）
- 版本 **1.1.11.0 (40)**。

### v1.1.10.9 — 新控制台数据接全：按模型/按 Key 拆分恢复 + 明细增量累积

- **`usage/rows` 明细接入**：新控制台的 `cost-by-day` 只给每天总额（所以图上一天只有一色、`(total)` 还混进了图例）。现在改为翻页拉 `usage/rows?range=24h`（每条带 `costMicroCents` / `model` / `serviceApiKeyId`，pageSize 上限 100），聚合出**按模型**和**按 Key**的当日拆分。
- **历史增量累积**：30 天全量要 169 次请求（每条 100 上限）不现实，所以每次刷新把当日明细并进快照、历史逐日堆起来（老快照里的天原样保留）。副作用：**历史那几天仍是单色**（老接口下架前没抓到按天按模型），从今天起的新数据都会带模型色。
- **`__Host-console_session` 必带**：新控制台用它鉴权，只发 `auth` 一律 401（这就是"费用不刷新"的真因）。
- 版本 **1.1.10.9 (39)**。

### v1.1.10.4 — OpenCode 换新控制台：费用抓取迁到新接口（2026-09-19）

- **背景**：OpenCode 上线新控制台，地址从 `/workspace/...` 变成 **`/console/...`**；老的 `/_server` server-fn 接口直接返回 303 跳登录页 → 我们抓费用的那条路彻底断了，表现就是**费用/图表数字不涨**（一直显示缓存里的旧值）。
- **迁移到新 API**：`GET /console/api/usage/cost-by-day?range=30d`，带上 **`x-org-id: <wrk_...>`** 头（新接口必带，缺了返回 `OrgRequired`）+ 老 cookie。新接口是正规 REST（还有 `usage/models`、`usage/rows`、`usage/export` 等，后续可以做得比老接口更细）。老路径保留为回落，过渡期不会彻底断。
- **登录页也跟着换**：内嵌浏览器的入口从老的 `opencode.ai/auth` 改成 **`opencode.ai/console/login`** —— 不改的话用户在新控制台里登录完，App 也拿不到新会话 cookie。
- **自检跟着更新**：「费用凭据」这项改测新接口，401 会明确说"改版后要用新登录态，重新点浏览器登录自动获取（必要时先清除登录）"；接口通了会把**返回样本前 220 字符**直接显示出来（也存进 `lastConsoleAPISample`），方便我远程看结构。
- **说明**：新接口的返回结构官方没公开，这版用**防御式解析**（在 JSON 里找同时带日期和金额的对象，字段名覆盖 date/day/timestamp × cost/total/amount/spend…），拿到真实样本后再收紧；模型维度的按天拆分暂时可能退化成单色（老接口那套 model 维度要看新 API 给不给）。
- 版本 **1.1.10.4 (34)**。

### v1.1.10.3 — 修「新机器 502」的真凶：Python 缺 CA 证书（2026-09-19）

- **502 的真凶找到了**：新机器上代理日志写着 `RuntimeError: Upstream network error: [SSL: CERTIFICATE_VERIFY_FAILED] ... unable to get local issuer certificate` —— python.org 的 Python 没跑过官方的 `Install Certificates.command` 时**没有 CA 根证书**，所有 HTTPS 直接失败。表现很有迷惑性：同机 Swift 侧（走 macOS 系统信任库）一切正常、Key 检测也通过，只有代理连不上上游 → Codex 只看到 `502 Upstream proxy request failed`。
  三层修复：① `relay.py` / `model_discovery.py` 启动时若 `SSL_CERT_FILE` 未设且 `/etc/ssl/cert.pem` 存在就指过去（macOS 自带 CA bundle，用户什么都不用做）；② 两个 launchd plist 显式带上 `SSL_CERT_FILE`；③ 安装时若发现 `/Applications/Python 3.*/Install Certificates.command` 就自动跑一次。
- **「环境自检」三项增强**：新增 **Python 证书**检查（专门抓 `CERTIFICATE_VERIFY_FAILED` 并给出修法）、新增 **费用凭据**检查（workspace + authCookie 是否存在，并实测 `_server` 接口 —— cookie 过期就是"费用/额度不刷新"的常见原因，返回登录页会明确指出）；修掉 **双开副本**误报：以前只查 `~/Applications/ChatGPT.app`，装在 `/Applications` 的机器会被误判"找不到官方 app"，现在两处都查。
- **设置页按钮去重**：「Codex 一键配置」里那个重复的「浏览器登录自动获取」去掉（和「Go 额度设置」里的是同一个登录弹窗），统一保留 Go 额度那一栏的。
- 版本 **1.1.10.3 (33)**。

### v1.1.10.2 — 新增「环境自检」：哪一步没配上，点一下就知道（2026-09-19）

- **设置页新增「环境自检」**（在「Codex 一键配置」下面）：11 项逐条给结论，还能「复制报告」直接发人。覆盖：
  - 本地代理：launchd 任务是否加载 + `127.0.0.1:19100` 是否有响应
  - 新模型自动发现：6 小时任务在不在（这正是「有些东西没配上、开机启动项丢了」的那类问题）
  - **Go Key：存在性 + 真实有效性**（发一次 `max_tokens=1` 的最小请求；401=Key 失效、429=限流、5xx=网关抽风不算 Key 的错，且会重试一次再判）
  - **DeepSeek Key：存在性 + 真实有效性**（`/models` 免费接口）
  - Codex 配置、模型目录（数量 + 其中 Go 几个）、双开副本（官方/副本版本对比）、小组件数据通道
  - **代理最近一次报错原文**：直接读 `relay.err.log` 里最后的 `handler error` / `fallback FAILED` / `not set in env` —— 也就是 Codex 那个 502 的真因
- **探测模型从 `deepseek-v4-flash` 换成 `kimi-k3`**：实测同一时刻 `deepseek-v4-flash` 的 chat 适配层返回 530、`kimi-k3`/`glm-5.3` 正常，用它探活会把「网关抽风」误判成「你的 Key/网络有问题」。
- 版本 **1.1.10.2 (32)**。

### v1.1.10.1 — 新电脑不再需要 Xcode 命令行工具（自带预编译启动器）（2026-09-19）

- **打补丁不再依赖 clang**：补丁流程里唯一需要编译器的地方，是给双开副本编一个 30 行的 C 启动器（注入 `--user-data-dir` 隔离配置目录）。现在把它**预编译成通用二进制**（`resources/patch/launcher-universal`，arm64 + x86_64，源码 `launcher.c` 一并入库）随 App 分发；检测不到可用 clang 时直接用预编译版，实测补丁照常完成。clang 真的不可用、包也丢了时才退到最后兜底（直接放回原二进制，副本仍能跑，只是与官方版共用配置目录，并在日志里明说）。
- **clang 检查也改成"真跑一次"**：和 python3 同一个套路 —— 没装命令行工具时 `/usr/bin/clang` 也是占位程序，`command -v` 会骗过检查，所以现在必须 `clang --version` 成功才算可用。
- **python3 提示改成二选一**：A) 装 python.org 的 Python（不需要命令行工具）B) 装 Xcode 命令行工具；并直接说明「无法从软件更新服务器获得」那类报错是系统从 Apple 下载失败（多半是 VPN 把 Apple 域名也走了代理），可先关 VPN 再试。
- 配合：U 盘里放了 `python-3.14.7-macos11.pkg`（python.org 官方通用包），新电脑装它一个就能跑完整流程。
- 版本 **1.1.10.1 (31)**。

### v1.1.10.0 — 窗口高度可拉伸 + 一键配置不再拿 Key 背锅（2026-09-19）

- **窗口可以上下拉伸了**（像「系统设置」）：宽度仍锁 620 保持排版，高度改成弹性（最小 480，往上不限），拖下边框就能拉高，拉高后是**多显示内容**（配额图、图例一次看全）而不是留白；原来的 `.frame(width:height:) + .fixedSize()` 写死了尺寸，现在换成 min/ideal/max 约束 + `windowResizability(.contentSize)`。
- **修「新机点配置报 models.json 生成为空，请检查 key 是否有效」这个误导错误**：真凶是那台机器**没装 Xcode 命令行工具** —— macOS 的 `/usr/bin/python3` 在没装 CLT 时只是个占位程序，一执行就弹「请求安装开发者工具」然后失败。安装器原来的依赖检查只判断"命令存在"，占位程序存在 → 检查通过 → 后面所有 python 步骤（生成 models.json、config.toml、MCP 注入、picker 补丁）静默挂掉，统计那步 `|| echo 0` 兜底成 0，最后报成 Key 有问题（Key 明明在上一行刚校验通过）。
  现在改成：**真跑一次 `python3 -c 'print(1)'`**，失败就直接提示「先运行 `xcode-select --install`，装完（约 1GB，5~15 分钟）再点配置」；models.json 为空时也按真实原因分流（python3 不可用 / 模板缺失 / Key 过滤后无模型）。
- 实测：用假 `python3`（模拟没装 CLT 的机器）跑安装器，第一步就报明确的 `xcode-select --install` 指引，不再走到后面误报。
- 版本 **1.1.10.0 (30)**。

### v1.1.9.9 — 续费换新账期后，顶部数字不再挂着上个月的钱（2026-09-19）

- **修「账期显示 24、图却是空的」**：顶部那个大数字以前是**把快照里所有天相加**，不受账期/自然月开关影响；而柱子是按窗口过滤的。续费开新账期后，新周期还没用量 → 图是空的，数字却还是上个月自然月的 $24.11。现在总数和柱子共用同一套窗口（`ChartWindow`），账期新周期显示 $0.00，切「自然月」才是本月的钱。
- **修「换周期就丢半个自然月」**：抓取器以前只保留「账期窗口内」的天，新账期一开始就把 9/1–9/17 那段丢掉（自然月视图随即变空）。现在保留抓到的整月数据（这些月份天然覆盖当前账期 + 当前自然月），由各视图各自按窗口过滤 —— 账期看 9/19–10/18，自然月看 9/1–9/30，两边都完整。
- **顺手**：`build.sh` 不再每次构建都往桌面拷 DMG/ZIP（桌面清干净了，需要时 `COPY_TO_DESKTOP=1 ./build.sh`）。
- 版本 **1.1.9.9 (29)**。

### v1.1.9.8 — 图例只列「还在架」的模型，下架的不再占格子（2026-09-17）

- **图例跟着实时在架状态走**：以前图例 = Go 实时列表 + 「本月用过但不在列表里」的补位，于是 `ox-alpha-free`（8-28 就下架）、`hy3-free` 这种历史模型一直挂在图例里。现在图例 = **Go 实时 38 项 + Zen 免费实时列表里本月真用过的**；下架的一律不进图例，只在末尾留一行小字「另有 N 个已下架模型仍出现在历史柱里（ox-alpha-free、hy3-free 等）」，柱子颜色照旧保留，不会突然变白。
- **Zen 免费侧也实时同步**：新增 `https://opencode.ai/zen/v1/models` 的拉取与 24h 缓存（`-free` 后缀 + `big-pickle` 判定为免费），Zen 免费模型下架后同样会自动从图例消失。
- **图例后缀不再一律 (go)**：Zen 免费模型（`xxx-free`、`big-pickle`）现在标 (zen)，和 Go 模型区分开。
- **兜底配色不再每次启动换色**：未知模型的颜色从 Swift `hashValue`（每次进程重新加盐）改成 FNV-1a 稳定哈希 —— 已下架模型只在兜底配色里出现，之前每开一次 App 柱子颜色都变。
- 版本 **1.1.9.8 (28)**。

### v1.1.9.7 — 「别的电脑小组件空白」不用再猜：加一条备用通道 + 一键自检（2026-09-17）

- **根因说清楚**：主 App 是**非沙盒**进程，小组件是**沙盒**进程，两边唯一的桥是 App Group 容器里的 `widget_snapshot.json`。容器拿不到（App 没进 /Applications、被 Gatekeeper 重定位、扩展签名/entitlements 不可信、容器被清）时，小组件读不到数据 → 空白，而主 App 完全无感 —— 这就是「只有我那台正常」的原因。旧版还在这时候甩一句「未配置 ZEN_API_KEY」，与 Key 毫无关系，纯误导。
- **新增备用通道（关键修复）**：非沙盒的主 App 现在会把快照**也写进小组件自己的沙盒容器**（`~/Library/Containers/com.steve233.opencodego.widget/Data/Library/Application Support/OpenCodeGoWidget/widget_snapshot.json`）。沙盒扩展读自己的容器永远被允许，**完全不依赖 App Group entitlement**；主通道坏掉的机器靠这条路也能显示。写入只在容器已存在（小组件跑过一次）时进行，不会自己去乱建 Containers 目录。
- **写入不再静默**：`WidgetDataStore.save()` 现在三通道逐一尝试并返回结果，一个都没写成时主界面顶部弹橙色告警（以前全是 `try?`，失败无声无息）。
- **空态文案说真话**：改成分情况显示「小组件读不到共享数据」/「还没有用量数据」/「快照读取失败」，而不是一律「未配置 ZEN_API_KEY」。
- **新增「小组件自检」**：设置页一键生成报告——快照来源与时间、App Group 容器路径与文件是否存在、备用通道是否可写、偏好域是否可用，并附一句判读；旁边还有「重写快照」按钮，把三条通道重新灌一遍。
- 版本 **1.1.9.7 (27)**。

### v1.1.9.6 — 换电脑点「配置」能不能复制出一样的 Codex：全链路体检 + 修掉档位映射被目录反压（2026-09-17）

- **体检方法**：假 HOME + 假 launchctl，跑**应用包里**那支安装器，再和本机逐字段比对；干净安装、旧机更新两条路各跑一遍。
- **干净安装 = 完全一致**：38 个模型、顺序一致、逐字段差异 **0**（上下文 / 最大上下文 / 模态 / 默认档位 / 搜索 / apply_patch 类型 / 显示名 / 档位表）；`relay.py`、`model_discovery.py`、`reasoning_registry.json`、`reasoning_overrides.json`、`probe-new-model.sh` 五份哈希全一致；代理与自动发现两个 launchd 任务（6h + 开机）正确落盘。
- **旧机更新会自动纠错**：新模型自动补回（union-alpha / grok-4.6 / hy4-preview 37→40）、上下文纠回（hy3-go 200000→262144）、模态与显示名按 models.dev 纠正、陈旧代码文件按 mtime 覆盖、下架模型走 12h 宽限后清理。
- **修掉一个真缺口：手工实测档位被旧目录反压**。以前「目录里已有、且覆盖层也有」的模型会被跳过同步，导致老机器上错误的档位永远修不回来，而 `reasoning_registry.json` 又是照着目录生成的（实测 glm-5.3-go 卡在 `['medium']`、deepseek-v4-flash-go 卡在 `['low']`，一致性检查还打印「以目录为准」）。现在抽出 `_effective_levels()`，优先级钉死 **覆盖层 > models.dev > opencodex**，不一致就纠回并打日志，一致性检查文案同步改对；新增两条回归用例（含用假 `CODEX_HOME`/`CACHE_DIR` 驱动整个 `sync()` 的端到端用例）。
- 版本 **1.1.9.6 (26)**。

### v1.1.9.5 — Union Alpha Free 的上下文与档位对齐真实值（2026-09-17）

- **上下文 262144 / 输出 131072，三方实锤**：超长输入触发网关原文 `Prompt too long: about 360081 tokens estimated, but the maximum context length is 262144 tokens including the completion`；`max_tokens: 999999999` 回 `max_tokens exceeds maximum of 131072`；models.dev 的 `opencode-go/union-alpha` 与 `opencode/union-alpha` 两条元数据同为 `context 262144 / output 131072`。已把 262144 钉进 `CONTEXT_OVERRIDES`，避免以后上游元数据漂移把 Codex 窗口改小。
- **推理档位只有一档 `high`，这是真值不是漏配**：models.dev 明写 `reasoning_options: []`（`reasoning: true`，会思考但不可调）；实测 `thinking: enabled/disabled` + `budget_tokens` 512/1024/4096/32768/65536/90000、以及 `reasoning.effort` / `reasoning_effort` 全部被接受但行为一致（同题 4 次采样 output_tokens：默认 42.5 / disabled 41.0 / enabled 40），流式里也从不出现 `thinking` 块——网关吞掉了这些参数。已写进 `reasoning_overrides.json` 钉住：想「快一点」得换模型，这个旋钮是假的。
- **抖动容忍度提高**：`union-alpha` 会成片回 `503 Endpoint is unavailable`（实测连续 3 次），messages 桥的瞬时 5xx 重试从 3 次提到 4 次（退避 0.8/1.6/2.4s）。
- 维护手册 §29 补测段落记录全部原始证据。
- 版本 **1.1.9.5 (25)**。

### v1.1.9.4 — Union Alpha Free 真能在 Codex 里跑了：新增 Anthropic Messages 通道（2026-09-17）

- **新增 `/v1/messages`（Anthropic Messages）桥**：`union-alpha` 这类模型网关只放开了 Anthropic 格式（`/responses` 和 `/chat/completions` 恒 500，同刻其它模型全 200），代理现在把 Responses 请求翻成 Messages 请求、再把 Anthropic SSE 翻回 Responses SSE，Codex 侧完全无感：`instructions→system`、`function_call→tool_use`、`function_call_output→tool_result`、工具 `→ input_schema`、连续同角色合并、`max_tokens` 必填兜底，头部换 `x-api-key` + `anthropic-version`（Bearer 会 401 Missing API key）。
- **实测全绿**：流式文本、`shell` 工具调用（参数是合法 JSON）、带 `tool_result` 的第二轮、`apply_patch` freeform（返回合法 V4A 补丁）、非流式，全部 200。
- **顺手修好一条线上故障**：官方开始强制 `x-opencode-session`，缺了直接 `400 MissingSessionID`，而且 chat 端点也中招——实测 chat 桥（glm/mimo/qwen 这一大批）当天已经因此 502。代理以前从不发这个头，现在按「instructions + 前几条消息 + 模型」指纹补一个：同一对话稳定、不同对话不串号。修完 glm/mimo/kimi/qwen 对照组全部恢复 200。
- **两条桥加瞬时 5xx 重试**（500/502/503/504，只在没往客户端写字节前重试，不会重复计费）：`union-alpha` 会随机回 `503 Endpoint is unavailable`，退避一次就能成。
- **回归**：离线 66 项鲁莽用例 + 31 项单测（新增 12 项 messages 桥用例）全绿；`docs/MODEL-MATRIX.md` 与维护手册 §29 同步。
- 版本 **1.1.9.4 (24)**。

### v1.1.9.3 — 新的限时免费模型 Union Alpha Free 能看到了（2026-09-17）

- **修复「新模型显示不出来」**：官方给限时免费那行的三个配额格写的是「无限制」，而解析器的免费白名单里只有「无限」——`Int("无限制")` 转不出数字、也不在白名单里，整行被当成无效行丢掉。连带 `union-alpha` 根本没机会进入结果（同样的病根也在 Codex 侧的 `model_discovery.py` 里，导致 `union-alpha-go` 一直进不了 models.json）。现在白名单补上「无限制 / 不限 / 不限量 / free / unlimited」，并且不再靠猜 id。
- **id 不再靠猜**：文档显示名 `Union Alpha Free` 归一后会猜成 `union-alpha-free`，而网关真实 id 是 `union-alpha`（猜错直连 401 Model not supported，models.dev 里也没有这条可校正）。加了显示名 → 网关 id 的对照表。
- **缓存键升级到 v3**：否则升级后 12 小时 TTL 内还会继续显示缺 Union 的 v2 缓存。
- **限时免费那行换人**：`ox-alpha-free` 2026-08-28 就从 Go 下架（直连 401），9 月起由 `union-alpha` 接手。兜底名单、配色、脚注文案全部跟着换：亮绿给了 Union，脚注改成从数据里取免费行名（以后官方再换模型不用改代码），ox 只留一个褪色绿给历史费用柱子。
- **兜底名单整表刷新到 38 项**：补上 `union-alpha` / `omen-alpha` / `hy4-preview` / `qwen3.8-flash` / `glm-5.3-flash` / `longcat-2.0` / `grok-4.6` / `deepseek-v4.1-flash` / `deepseek-flash`；缓存过期判定里加了 `union-alpha`，数量凑够但漏抓也会被发现。
- **回归 fixture 加固**：`无限制` 行进离线 fixture（行数闸门 15 行）、`--live` 冒烟多断言一条「真实页面含 union-alpha」。
- 版本 **1.1.9.3 (23)**。

### v1.1.9.2 — 密钥终于能删能换 + 浏览器登录自动获取（2026-09-14）

- **密钥管理不再只有「留空复用」**：三处密钥位全部可管理。
  - `Go 额度设置`：新增「显示」明文查看、`清除已存 Key`（删 Keychain + App Group）、`清除 workspace 凭据`（删 workspaceID + authCookie）；填新值保存即替换。
  - `Codex 一键配置`：Go Key / DeepSeek Key 行新增红色「清除」按钮（确认后分别删除 env 里的 `ZEN_API_KEY` 行与 `config.toml` 的 `experimental_bearer_token` 行）；签名密码加「随机生成」一键口令（它绑定本地签名钥匙串，删除会让副本签名降级为 ad-hoc，因此不做清除）。
- **浏览器登录自动获取（新）**：设置页「浏览器登录自动获取」弹出内嵌浏览器（WKWebView，Safari UA），登录 opencode.ai 后自动：
  - 保存 auth Cookie + workspace ID → 费用柱状图立刻有数据，不用再导 HAR；
  - 拉取官方密钥页 SSR 数据，回填完整 Go Key（67 字符）到 Keychain 与两个设置栏；「拉取密钥」可随时再同步，多把 Key 时可选择「使用此 Key」；
  - 登录态自动保存、下次打开直接复用；「清除登录」一键退出并清 Cookie。
  - 建议用 GitHub 登录；Google 的 OAuth 可能拒绝内嵌浏览器。
- **修复「替换 Key 后点配置不生效」**：装好后再点「配置」走的是 `--update`，安装器以前无条件沿用旧 Key，把本次传入的新 Key 静默丢弃。现在更新模式优先使用本次传入的新 Key，未传入的才沿用旧值（用假 HOME 验证：全传/不传/只传 Go 三个分支都正确）。
- **修复「留空复用时 Key 悄悄丢了」**：App 以前只把输入框内容传给安装器——输入框留空、Key 只在 Keychain 里时，App 校验能过、脚本却拿不到 Key，配置会被静默写成「没有 Go Key」的纯官方直连。现在 App 传"有效值"（本次输入 > 已存 env > Keychain）并回写 Keychain。
- **修复「清掉 Go Key 后 Codex 里还能选到 Go 模型」**：更新模式会按本次 Key 修剪 models.json（无 Go Key 移除 `-go`/`-zen`，无 DeepSeek Key 移除官方模型）；无 Go Key 时同时停用残留的本地代理和 Go 模型自动发现，不再出现"选中 Go 模型直连 DeepSeek 报 model 不支持"。
- **DeepSeek Key 自动获取不可行（评估结论）**：DeepSeek 官方只在创建时展示一次完整 Key，接口不提供明文回读。已在登录弹窗提供「打开 DeepSeek 控制台」入口，DeepSeek 输入框新增「剪贴板填入」，浏览器里创建后复制一次即可。
- **解析回归自检**：新增 `scripts/test-key-parse.sh`（离线 fixture：本人/他人 Key、重复序列化去重、workspace ID 提取），`build.sh` 打包前强制通过。
- 版本 **1.1.9.2 (22)**。

### v1.1.9.1 — 小组件的配额表也能看到 DeepSeek V4.1 Flash 了（2026-09-14）

- **修复「配额面板少一行」**：官方给 V4.1 Flash 那行加了促销装饰（名字带 `<br><small>4x · 9 月 20 日结束</small>`，数值是 `<del>旧值</del><br><strong>新值</strong>`），小组件沿用的解析要求单元格是纯文本，整行匹配失败 → 这一行直接消失了。现在解析改成「按行取格、剥标签取文本」：名字丢掉 `<br>` 之后的备注，数值取 `<strong>` 的当前值。
- **促销额度看得懂**：V4.1 Flash 显示 4x 后的当前额度 26,000 / 65,000 / 130,000，行内带一个橙色 `4x` 小标签（悬停看完整备注「4x · 9 月 20 日结束」）。
- **一眼区分容易混的两行**：模型名列从 130pt 加宽到 150pt —— 之前 `DeepSeek V4 Flash Vision Exp` 被截断成「DeepSeek V4 Flas…」，和 `DeepSeek V4 Flash` 长得几乎一样。
- **缓存键升级到 v2**：否则升级后 12 小时 TTL 内还会继续显示缺 V4.1 的旧列表；现在装完立刻重抓。
- **兜底名单整表刷新**：离线/首装的硬编码名单按 2026-09-14 实时表重写（27 行，含 `deepseek-v4.1-flash`），顺带修掉 `deepseek-v4-flash=7600`、`qwen3.7-max=340`、`flash-vision-exp=3800` 三处过期数字。
- **打包门禁加一道自检**：`scripts/test-quota-parse.sh` 用官方真实片段做离线 fixture 回归（促销装饰行 / 价格行 / 模型清单行 / <10 行闸门），`build.sh` 里不通过就不让打包；`--live` 模式可另抓真实页面冒烟。同一天 Python 端 `model_discovery.py` 修的是同一个病根。
- 版本 **1.1.9.1 (21)**。

### v1.1.9.0 — 配额表解析不再漏行 + 档位对齐补齐（2026-09-14）

- **修复模型"自己消失"**：官方给 Go 配额表里的 DeepSeek V4.1 Flash 那行加了 4x 促销标记（单元格变成 `<br><small>` 备注 + `<del>旧值</del>/<strong>新值</strong>` 双值），旧解析只认纯文本单元格，整行匹配失败 → 配额 id 27→26 → 同步把 `deepseek-v4.1-flash-go` 当野模型剪掉，Codex 的模型列表里再也选不到。现在解析一律剥标签取文本：行名丢掉 `<br>` 后面的促销备注，配额取当前生效值（`<strong>`，不是被划掉的 `<del>`）。
- **剪枝双闸**：① 文档页里还出现该模型 → 判为解析漏行，`safety-hold` 不剪；② 首次缺席只记账，连续缺席超过 12 小时（两轮同步）才剪。上游改文档格式、抓取截断、正则撞车都不会再当场删掉能用的模型，日志会写明谁被 hold / 谁在挂起。
- **档位对齐补齐到安装模板**：`templates/config.toml` 的 `[desktop]` 现在自带 `enabled-reasoning-efforts`，取值与 `model_discovery.py` 的 `_effective_whitelist()` 一致（app 默认档 + 目录里出现过的档位）。新机器装完即可看到全部档位，不再依赖首次同步成功（VPN/SSL 抽风时也不会少档）。
- **档位矩阵重生成**：`docs/MODEL-MATRIX.md` 基线更新到 2026-09-14，37 个模型的档位/协议/搜索列与本机目录一致（此前仍停在已改名的 `deepseek-flash-go`）。
- 回归测试：`test_model_discovery_robust.py` 新增 `t_quota_nested_markup_row`（带装饰标签的行必须解析出来）与 `t_prune_safety_hold`（解析漏行不剪、首次缺席挂起、连续缺席才剪），四套件 76 例全绿。
- 版本 **1.1.9.0 (20)**。

### v1.1.8.9 — Muse 浮点参数死循环修复（2026-09-12）

- **修复 Muse 在 Codex 副本里的工具调用死循环**：Muse 经 Go 网关回来的工具参数里整数常带 `.0`（如 `yield_time_ms: 30000.0`、`max_output_tokens: 8000.0`），Codex 原生执行器只认整数，直接拒收，模型嘴上说"参数类型写错了"实际每次发一样的，原地空转十几轮。代理现在统一归一化：SSE `function_call_arguments.done` / `output_item.done`、非流 JSON、chat 桥、历史回放五条路径全覆盖，真小数/字符串/bool 不动，健康参数字节级透传。
- **9 月 2 日修过一次同类问题**，当时补丁落在临时目录没合进仓库所以复发了，这次正式合入 + 补回归测试，不会再丢。
- 测试：`test_units.py` 21/21、`test_robust.py` 31/31、`test_model_discovery_robust.py` 14/14。
- 版本 **1.1.8.9 (19)**。

### v1.1.8.8 — 应用内更新 + 视觉代理下线（2026-09-10）

- **应用内更新**：设置页新增「检查更新」（打开设置页自动查一次，24 小时节流；菜单栏也有入口）。发现新版显示「发现新版 x.y.z」，点「更新」才会下载 ZIP、校验 bundle id/版本、替换 `/Applications` 里的旧版（旧版改名 `.bak-旧版本` 留作回退）并自动重启；不后台静默更新，`/Applications` 不可写时退化为打开 Release 页面。
- **视觉代理彻底下线**：删除智谱 GLM 转文字整条链路（`vision_client.py`、`vision/bin/` 五个看图 CLI、`NATIVE_RELAY_MODELS`、图片历史裁剪）。**不再需要视觉 Key**，一键配置从 4 栏减到 3 栏（Go / DeepSeek / 签名密码）；图片由模型原生处理，不声明 `image` 的模型发图会报错，换有视觉的模型即可。安装器会顺手清掉旧机器 env 里的 `VISION_*` 三行。
- **修复 kimi-k3 不可用**：Go 网关把「该模型不支持 responses 格式」的报错从 500 改成 401，代理只在 500 时切 chat 桥，导致 kimi-k3 文/图都失败。现在已知 chat 适配模型吃 401 也会切桥（kimi-k3 文本与图片实测通过）。
- **档位三层一致**：`model_discovery.py` 每次同步会一起生成代理档位表 `reasoning_registry.json` 和桌面端 `enabled-reasoning-efforts` 白名单，并做一致性自检——以前目录声明 3 档、界面只显示 2 档、发出去还可能被压成第 2 档的问题不会再出现。手工档位改 `reasoning_overrides.json`（registry 从此是生成物）。
- **模型 id 归一**：Go 配额表里的新模型会用 models.dev 官方 id 校正（`DeepSeek V4.1 Flash` 曾猜成 `deepseek-v4.1-flash` 导致 401，正确 id 是 `deepseek-flash`）。
- **发布资产改名**：DMG/ZIP 以 ASCII 名发布（`OpenCodeGoWidget-1.1.11.7.zip`），README 直链不再 404。
- 版本 **1.1.8.8 (18)**。

### v1.1.8.7 — 清死代码 + 新模型 SOP 工具化（2026-09-05）

- **死代码清理**：删除 `_SEARCH_FALSE_MODELS` 名单、`_strip_web_search_tool` 纯 no-op 函数及引用，测试改写为 synthetic 注入 fuzz；拦截逻辑已收敛为 `_SEARCH_TRUE_PREFIXES` 白名单通用分支。
- **安装器防旧包降级**：`codex-oneclick-setup.command` 新增 `sync_newer_file` mtime 守卫 + 原子锁，旧包点"配置"不再覆盖本机新修复。
- **新模型 SOP 工具化**：新增 `vision/probe-new-model.sh` 5 探针分类器（协议/档位声明验证/联网/视觉/400穿透），`docs/MODEL-MATRIX.md` 37 模型基线矩阵。
- **Zen Free 动态化修复**：`-free` 后缀自动发现，新增 deepseek/muse-1.3 免费版（37 total）；模态白名单过滤 video/pdf（卡 logo 修复延续）。
- 版本 **1.1.8.7 (17)**。

### v1.1.8.6 — 元数据接 models.dev + Omen Alpha 接入（2026-09-05）

- **模型元数据源升级**：`model_discovery.py` 接入 `models.dev`（OpenCode 官方同源），优先级链为本地手工 registry > models.dev > opencodex 上游。一次回填修正 20 个模型的上下文/档位偏差（如 luna 372K→1.05M、kimi-k2.x 1M→262K、grok-4.6 1M→500K），新增模型元数据从此与 OpenCode 客户端同源，不再靠模板抄错。
- **Omen Alpha (Go) 接入**：网关 `/responses` 适配层对其全坏（裸 500/带工具 400），代理新增 `RESPONSES_ALWAYS_BRIDGE` 无条件走 chat 桥（官方原生端点即 chat）；原生视觉直通（`NATIVE_RELAY_MODELS`）、deepseek 边车代搜修复（直连用裸模型 ID 修 401 + 超时 15s→60s）、`_SEARCH_FALSE_MODELS` 保护。
- **sync 脚本两处修复**：占位符替换硬编码旧路径；config.toml 模板不再整体抄 home（防真 key/本机路径进公开模板）。
- 版本 **1.1.8.6 (16)**。

### v1.1.8.5 — 副本重建保险（2026-09-04）

- 重建前先改名备份旧副本，5 个失败出口统一恢复备份+明确报错，最差也是旧副本还能用。
- 成功路径加验签确认，通过才删备份；`--uninstall` 顺手清掉残留备份。
- 配置页顶部加只读行"官方版 xx / 副本版 yy（已一致/有新版可升）"。
- 版本 **1.1.8.5 (15)**。

### v1.1.8.4 — 副本冻结版（2026-09-04）

- 副本不再跟随官方自动更新：停掉每小时 `--auto-update` 定时任务，冻在可用版本，官方升它的、副本不动。
- 小组件"配置"按钮改为只清理残留定时任务、不再装回自动更新；手动升级唯一入口为配置按钮。
- 版本 **1.1.8.4 (14)**。

### v1.1.8.3 — 修复 26.901 副本打不开（2026-09-03）

- 根因：26.901 官方包启用 Electron per-file asar 完整性校验；旧补丁只改字节不更新 header 里的 `integrity` 哈希，副本启动即 `ASAR Integrity Violation` 静默退出，点图标无反应。
- `patch.sh` 重建时改为同长原地刷新：picker 单行改空格填充（不再需要 npx 解包）、重算全部 8525 个文件的 integrity 哈希、sha256(新 header) 写回 `ElectronAsarIntegrity`；自审三道校验全过后再签名。
- 小组件"配置"按钮覆盖安装的也是新版 `patch.sh`，更新官方版后重新配置不再打坏副本；版本 **1.1.8.3 (13)**。

### v1.1.8.2 — 修复图例滚动留白（2026-09-03）

- 主 App 图例 `LazyVGrid` 换 `VGrid` 一次全画：修窗口从底部滚动位置恢复时只画出前几格、上下拉一下才补全的问题；Widget 扩展不受影响。
- 版本 **1.1.8.2 (12)**。

### v1.1.8.1 — 同步 Muse Spark 1.3（2026-09-03）

- 三处回退表补上 `muse-spark-1.3-contributor`：配额与 1.2 同值（45,300 / 113,300 / 226,600），图例给略深一档的绿与 1.2 区分。
- `Resources/codex` 副本同步电脑最新配置（relay 1.3 原生搜索等），models.json 模板 33→34 项。
- 版本 **1.1.8.1 (11)**。

### v1.1.8 — 非联网模型只走 deepseek 代搜（2026-09-02）

- 按你说的改成 `非联网的只走 deepseek`：`relay` 的 `Google/DuckDuckGo 直连` 那段删了，只留 `deepseek-v4-flash-go` 代搜；`websearch-server` 的 `回退 Exa/Parallel` 也删了，只留 `delegate`，`深圳天气` 试过真能搜到才停。
- 版本 **1.1.8 (10)**。

### v1.1.7 — 双路联网搜索 + 代搜托付（2026-09-02）

- 搜索不卡了：`websearch-server.py` 补上 `双路`（先直连绕开 `Clash/VPN` 的 `127.0.0.1` 代理，不通再走系统代理）+ `托给 deepseek 代搜`（`24 个没原生联网的 mimo/glm/qwen` 先让 `deepseek-v4-flash-go` 带着 `web_search` 去搜，再回退 `Exa/Parallel`），`glm/qwen` 网络一卡也不 `sandbox` 了。
- 补坑：之前漏了 `import pathlib`，代搜时会报 `没找到 pathlib`，已补上；`check-drift` 也会比这个文件，不一样就拦。
- 版本 **1.1.7 (9)**。

### v1.1.6 — 停用大对话自动搬走 + 防漂移（2026-09-02）

- 不再自动搬走大对话：原来超过 8MB 就搬到 `failed_rollouts/` 会导致恢复时报错 `file does not exist`（如 `2026-09-02 17:10` 的 8M 对话），现在直接关掉，更新时还会自动把之前搬走的 10 个对话搬回来。
- 加了个小规矩：电脑上的配置是老大，小组件里的是小弟，打包前会自动比一下，不一样就停住不让打包，避免以后改了电脑忘了改小组件。
- 版本 **1.1.6 (8)**。

### v1.1.5 — 联网修复与设置整合（2026-09-02）

- 不联网模型真实联网：`mimo/glm` 等 `web_search` 由 `deepseek-v4-flash` 边车真搜（直接 DuckDuckGo 3s 优先），不再报 `sandbox 无网络`。
- 上下文/档位自动：`context_window` 与 `supported_reasoning_levels`（含 `ultra`）从 `opencodex` 上游 24h 自动同步，一键更新即生效。
- 设置页整合：`Go 额度` 与 `Codex 一键配置` 合并单页滚动，`Codex` 4 栏 `Go* / DeepSeek / 视觉 / 签名密码*` 单按钮 `配置`，异常 `muse` 的 `budget` 必填死循环已修。
- 设置页底部显示 **版本 1.1.5 (7)**。

### v1.1.4 — 菜单栏常驻与图标修复（2026-09-01）

- 菜单栏常驻：`LSUIElement` + `MenuBarExtra`，关掉主窗口仍 5 分钟后台自刷（跟 DeepSeekMonitor 一致），支持开机自启。
- 菜单栏图标重做为 HIG 模板：`16pt (16px/32px)` 纯黑+透明，`isTemplate=true`，浅/深色自动适配，不再出现巨大白底块。
- 小组件纯展示化：不再直连 `/_server`，只读主 App 的 `widget_snapshot`，避免沙盒 502 用空覆盖。
- 设置页底部显示 **版本 1.1.4 (6)**。

### v1.1.3 — 账期对齐与小组件修复（2026-08-31）

- 主仪表盘图表新增 **账期 / 自然月** 切换，默认 **账期**：按 `monthlyResetsAt` 对齐 Go 月重置日（本期 8/18 13:51 — 9/18 13:51），解决月中开通套餐被自然月切断、后半月柱子缺失的问题；来回横跨两自然月时自动双月合并拉取。
- 账期标题区排版重做：`8月18日-9月17日` 置顶、第二行 `套餐生效 … — …` 与 `$13.33 USD` 同行、第三行自绘分段开关左置与 `所有密钥 ▾` 右置，左侧纵向对齐柱状图 Y 轴。
- 小组件近 7 天修复：/widget 扩展识别为空 `dailyCosts` 时不再覆盖非空快照、额度服务端先按日历回溯统计、空态提示 `请在主 App 配置 workspace`。
- 设置页底部显示 **版本 1.1.4 (6)**。
