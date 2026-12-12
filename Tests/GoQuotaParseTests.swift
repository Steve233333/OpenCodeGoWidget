import Foundation

// 编译运行：scripts/test-quota-parse.sh
//          scripts/test-quota-parse.sh --live

private func grouped(_ value: Int) -> String {
    let formatter = NumberFormatter()
    formatter.locale = Locale(identifier: "en_US_POSIX")
    formatter.numberStyle = .decimal
    formatter.groupingSeparator = ","
    return formatter.string(from: NSNumber(value: value)) ?? "\(value)"
}

private func paidRow(
    _ slug: String,
    _ name: String,
    goRequests: Int,
    plusRequests: Int,
    goUSD: Int,
    plusUSD: Int,
    note: String? = nil
) -> String {
    let noteHTML = note.map { #"<span data-layer="model-note">\#($0)</span>"# } ?? ""
    return """
    <tr data-model="\(slug)">
      <th><span data-layer="model-name" title="\(name)">\(name)</span>\(noteHTML)</th>
      <td data-allowance-type="requests">
        <span data-plan="go"><span data-layer="current-value">\(grouped(goRequests))</span></span>
        <span data-plan="go-plus"><span data-layer="current-value">\(grouped(plusRequests))</span></span>
      </td>
      <td data-allowance-type="usage">
        <span data-plan="go"><span data-layer="current-value">$\(grouped(goUSD))</span></span>
        <span data-plan="go-plus"><span data-layer="current-value">$\(grouped(plusUSD))</span></span>
      </td>
    </tr>
    """
}

let consoleFixtureHTML = """
<table>
\(paidRow("kimi-k3", "Kimi K3", goRequests: 98, plusRequests: 392, goUSD: 15, plusUSD: 60))
\(paidRow("qwen3.8-max", "Qwen3.8 Max", goRequests: 162, plusRequests: 647, goUSD: 15, plusUSD: 60))
\(paidRow("glm-5.4", "GLM-5.4", goRequests: 198, plusRequests: 792, goUSD: 15, plusUSD: 60, note: "New"))
\(paidRow("glm-5.2", "GLM-5.2", goRequests: 792, plusRequests: 2_370, goUSD: 60, plusUSD: 180))
\(paidRow("hy4-preview", "Hy4 preview", goRequests: 1_350, plusRequests: 5_410, goUSD: 30, plusUSD: 120))
\(paidRow("step-5", "Step 5", goRequests: 1_700, plusRequests: 5_110, goUSD: 60, plusUSD: 180, note: "Limited time"))
\(paidRow("minimax-m3", "MiniMax-M3", goRequests: 3_210, plusRequests: 9_620, goUSD: 60, plusUSD: 180))
\(paidRow("glm-5.3-flash", "GLM-5.3-Flash", goRequests: 6_320, plusRequests: 18_900, goUSD: 60, plusUSD: 180))
\(paidRow("glm-5.3", "GLM-5.3", goRequests: 2_640, plusRequests: 5_280, goUSD: 200, plusUSD: 400))
\(paidRow("longcat-2.5", "LongCat-2.5", goRequests: 11_400, plusRequests: 45_700, goUSD: 60, plusUSD: 240))
\(paidRow("deepseek-v4.1-flash", "DeepSeek V4.1 Flash 1017", goRequests: 43_300, plusRequests: 86_700, goUSD: 100, plusUSD: 200))
\(paidRow("muse-spark-1.3-contributor", "Muse Spark 1.3 Contributor", goRequests: 45_300, plusRequests: 90_600, goUSD: 60, plusUSD: 120, note: "Limited regions"))
\(paidRow("hy4-flash", "Hy4 flash", goRequests: 60_700, plusRequests: 121_000, goUSD: 100, plusUSD: 200, note: "New"))
\(paidRow("minimax-m4", "MiniMax M4", goRequests: 790, plusRequests: 3_160, goUSD: 15, plusUSD: 60, note: "New"))
<tr data-model="iceman-contributor-free">
  <th><span data-layer="model-name" title="Iceman Contributor Free">Iceman Contributor Free</span><span data-layer="model-note">Limited time</span></th>
  <td data-allowance-type="requests">
    <span data-plan="go"><span data-layer="current-value">∞</span></span>
    <span data-plan="go-plus"><span data-layer="current-value">∞</span></span>
  </td>
  <td data-allowance-type="usage">
    <span data-plan="go"><span data-layer="current-value">∞</span></span>
    <span data-plan="go-plus"><span data-layer="current-value">∞</span></span>
  </td>
</tr>
<tr data-model="subq-savant-1.4-free">
  <th><span data-layer="model-name" title="SubQ Savant 1.4 Free">SubQ Savant 1.4 Free</span><span data-layer="model-note">Limited time</span></th>
  <td data-allowance-type="requests">
    <span data-plan="go"><span data-layer="current-value">∞</span></span>
    <span data-plan="go-plus"><span data-layer="current-value">∞</span></span>
  </td>
  <td data-allowance-type="usage">
    <span data-plan="go"><span data-layer="current-value">∞</span></span>
    <span data-plan="go-plus"><span data-layer="current-value">∞</span></span>
  </td>
</tr>
<tr data-model="beam-contributor">
  <th><span data-layer="model-name" title="Beam Contributor">Beam Contributor</span><span data-layer="model-note">Limited regions · Limited time</span></th>
  <td data-allowance-type="requests">
    <span data-plan="go"><span data-layer="current-value">∞</span></span>
    <span data-plan="go-plus"><span data-layer="current-value">∞</span></span>
  </td>
  <td data-allowance-type="usage">
    <span data-plan="go"><span data-layer="current-value">∞</span></span>
    <span data-plan="go-plus"><span data-layer="current-value">∞</span></span>
  </td>
</tr>
</table>
"""

let tinyHTML = "<table><tr><td>Not a quota</td></tr></table>"
var failures: [String] = []

func check(_ condition: Bool, _ label: String) {
    if condition {
        print("  PASS \(label)")
    } else {
        print("  FAIL \(label)")
        failures.append(label)
    }
}

func testFixture() {
    print("— Console 双套餐 fixture —")
    guard let rows = GoQuotaRegistry.parse(html: consoleFixtureHTML) else {
        check(false, "fixture 应解析成功")
        return
    }
    check(rows.count == 17, "行数 = 17（实际 \(rows.count)）")

    guard let glm = rows.first(where: { $0.slug == "glm-5.3" }) else {
        check(false, "GLM-5.3 必须在结果里")
        return
    }
    check(glm.requests5h(for: .go) == 2_640, "GLM-5.3 Go 估算请求 = 2,640")
    check(glm.requests5h(for: .goPlus) == 5_280, "GLM-5.3 Plus 估算请求 = 5,280")
    check(glm.monthlyUSD(for: .go) == 200, "GLM-5.3 Go 月额度 = $200")
    check(glm.monthlyUSD(for: .goPlus) == 400, "GLM-5.3 Plus 月额度 = $400")

    let flash = rows.first(where: { $0.slug == "glm-5.3-flash" })
    check(flash?.monthlyUSD(for: .go) == 60, "GLM-5.3-Flash 保持自己的 $60，不跟随 GLM-5.3")
    check(flash?.monthlyUSD(for: .goPlus) == 180, "GLM-5.3-Flash Plus = $180")
    check(
        rows.first(where: { $0.slug == "muse-spark-1.3-contributor" })?.badge == "限区",
        "Limited regions 显示为「限区」"
    )

    let free = rows.first(where: { $0.slug == "iceman-contributor-free" })
    check(free?.isUnlimited == true, "∞ 行识别为限时免费")
    check(free?.badge == "限免", "Limited time 显示为「限免」")
    let step5 = rows.first(where: { $0.slug == "step-5" })
    check(step5?.isUnlimited == false, "Step 5 是付费模型")
    check(step5?.badge == "限时加量", "付费模型 Limited time 显示为「限时加量」")
    check(step5?.requests5h(for: .go) == 1_700, "Step 5 Go = 1,700")
    check(step5?.requests5h(for: .goPlus) == 5_110, "Step 5 Plus = 5,110")
    check(step5?.monthlyUSD(for: .go) == 60, "Step 5 Go 月额度 = $60")
    check(step5?.monthlyUSD(for: .goPlus) == 180, "Step 5 Plus 月额度 = $180")
    let hy4Flash = rows.first(where: { $0.slug == "hy4-flash" })
    check(hy4Flash?.monthlyUSD(for: .go) == 100, "Hy4 flash 已转为付费 Go $100")
    check(hy4Flash?.monthlyUSD(for: .goPlus) == 200, "Hy4 flash 已转为付费 Plus $200")
    let subq = rows.first(where: { $0.slug == "subq-savant-1.4-free" })
    check(subq?.isUnlimited == true, "SubQ Savant 1.4 Free 识别为限时免费")
    check(subq?.badge == "限免", "SubQ Savant 1.4 Free 显示「限免」")
    let beam = rows.first(where: { $0.slug == "beam-contributor" })
    check(beam?.isUnlimited == true, "Beam Contributor 识别为限时免费")
    check(beam?.badge == "限区限免", "免费模型的限区 + 限时显示「限区限免」")
    check(rows.first?.slug == "kimi-k3", "按 Go 5h 请求数升序")
    var closedFamilies = Set<String>()
    var previousFamily: String?
    var familyGrouped = true
    for row in rows {
        let family = GoQuotaRegistry.familyKey(row.slug)
        if family != previousFamily {
            if let previousFamily { closedFamilies.insert(previousFamily) }
            if closedFamilies.contains(family) { familyGrouped = false; break }
            previousFamily = family
        }
    }
    check(familyGrouped, "同家族模型连续排列")
    check(!rows.contains(where: { $0.displayName.contains("$") }), "美元列不会混进模型名")
}

func testGate() {
    print("— 行数闸门 —")
    check(GoQuotaRegistry.parse(html: tinyHTML) == nil, "非 Console/旧 Docs 表返回 nil")
    check(GoQuotaRegistry.parse(html: "<html></html>") == nil, "空页面返回 nil")
}

func testHelpers() {
    print("— 单元格解析 —")
    let (name, note) = GoQuotaRegistry.splitNameCell(
        "DeepSeek V4.1 Flash<br><small>4x · 9 月 20 日结束</small>"
    )
    check(name == "DeepSeek V4.1 Flash", "splitNameCell 名字")
    check(note == "4x · 9 月 20 日结束", "splitNameCell 备注")
    check(
        GoQuotaRegistry.currentValue("<del>6,500</del><br><strong>26,000</strong>") == "26,000",
        "currentValue 取 <strong>"
    )
    check(GoQuotaRegistry.plainText("<code>@ai-sdk/x</code>") == "@ai-sdk/x", "plainText 剥标签")
    check(GoQuotaRegistry.decodeEntities("a&amp;b&nbsp;c") == "a&b c", "实体解码")

    let fallbackStep5 = GoQuotaFallback.all.first(where: { $0.slug == "step-5" })
    check(fallbackStep5?.requests5h(for: .go) == 1_700, "兜底 Step 5 Go = 1,700")
    check(fallbackStep5?.requests5h(for: .goPlus) == 5_110, "兜底 Step 5 Plus = 5,110")
    check(fallbackStep5?.badge == "限时加量", "兜底 Step 5 标记为限时加量")
}

func testCatalogSupplement() {
    print("— 结构化模型目录补免费模型 —")
    let catalog = """
    {"data":[
      {"id":"muse-ember-1.1-free","type":"chat","name":"Muse Ember 1.1 Free",
       "description":"Muse Ember 1.1 is Meta's efficient reasoning model, free for a limited time"},
      {"id":"paid-chat","type":"chat","name":"Paid Chat","description":"Paid model"},
      {"id":"gpt-6-luna-decision","type":"decision","name":"Decision"},
      {"id":"text-embedding-3-small","type":"embedding","name":"Embedding"}
    ]}
    """
    let extra = GoQuotaRegistry.parseFreeCatalog(data: Data(catalog.utf8))
    check(extra.count == 1, "只补免费聊天模型（实际 \(extra.count)）")
    check(extra.first?.slug == "muse-ember-1.1-free", "Muse Ember slug")
    check(extra.first?.isUnlimited == true, "Muse Ember 进入免费区")
    check(extra.first?.badge == "限免", "Muse Ember 显示限免")

    let console = [
        GoQuota(slug: "kimi-k3", displayName: "Kimi K3",
                requests5hByPlan: ["go": 98], monthlyUSDByPlan: ["go": 15]),
        GoQuota(slug: "muse-ember-1.1-free", displayName: "Old duplicate",
                requests5hByPlan: [:], monthlyUSDByPlan: [:]),
    ]
    let merged = GoQuotaRegistry.mergeCatalogExtras(console, extra)
    check(merged.count == 2, "已有 slug 不重复追加")
    check(merged.first(where: { $0.slug == "muse-ember-1.1-free" })?.displayName == "Old duplicate",
          "Console 已存在时保留 Console 行")

    let grouped = GoQuotaRegistry.mergeCatalogExtras([
        GoQuota(slug: "kimi-k3", displayName: "Kimi K3",
                requests5hByPlan: ["go": 98], monthlyUSDByPlan: ["go": 15]),
        GoQuota(slug: "muse-spark-1.3-contributor", displayName: "Muse Spark 1.3",
                requests5hByPlan: ["go": 45_300], monthlyUSDByPlan: ["go": 60]),
    ], extra)
    check(grouped.map(\.slug) == [
        "kimi-k3", "muse-spark-1.3-contributor", "muse-ember-1.1-free",
    ], "API 补入的 Muse Ember 与 Muse 家族相邻")
}

func testLive() {
    print("— 真实 Console 冒烟（--live）—")
    let sem = DispatchSemaphore(value: 0)
    var rows: [GoQuota]?
    var req = URLRequest(url: URL(string: "https://opencode.ai/console/go")!)
    req.timeoutInterval = 20
    req.setValue(
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15",
        forHTTPHeaderField: "User-Agent"
    )
    URLSession.shared.dataTask(with: req) { data, _, _ in
        defer { sem.signal() }
        guard let data, let html = String(data: data, encoding: .utf8) else { return }
        rows = GoQuotaRegistry.parse(html: html)
    }.resume()
    _ = sem.wait(timeout: .now() + 25)

    guard let rows else {
        check(false, "抓取或解析失败（网络问题不算解析 bug）")
        return
    }
    check(rows.count >= 30, "真实页面模型数 ≥ 30（实际 \(rows.count)）")
    check(
        rows.first(where: { $0.slug == "glm-5.3" })?.monthlyUSD(for: .go) == 200,
        "真实页面 GLM-5.3 Go = $200"
    )
    check(
        rows.first(where: { $0.slug == "glm-5.3" })?.monthlyUSD(for: .goPlus) == 400,
        "真实页面 GLM-5.3 Plus = $400"
    )
    check(rows.first(where: { $0.slug == "hy4-flash" })?.isUnlimited == false, "Hy4 flash 在真实页面为付费")
    check(
        rows.first(where: { $0.slug == "step-5" })?.badge == "限时加量",
        "真实页面 Step 5 为限时加量，不是限免"
    )
}

func testLiveCatalogSupplement() {
    print("— 真实模型目录补免费项 —")
    let sem = DispatchSemaphore(value: 0)
    var rows: [GoQuota]?
    Task {
        rows = await GoQuotaRegistry.fetchRemote()
        sem.signal()
    }
    _ = sem.wait(timeout: .now() + 30)
    guard let rows else {
        check(false, "真实 fetchRemote 失败")
        return
    }
    let ember = rows.first(where: { $0.slug == "muse-ember-1.1-free" })
    check(ember != nil, "真实 fetchRemote 包含 Muse Ember")
    check(ember?.isUnlimited == true, "Muse Ember 位于免费区")
    check(ember?.badge == "限免", "Muse Ember 显示限免")
}

@main
struct QuotaParseTests {
    static func main() {
        testFixture()
        testGate()
        testHelpers()
        testCatalogSupplement()
        if CommandLine.arguments.contains("--live") {
            testLive()
            testLiveCatalogSupplement()
        }

        print(failures.isEmpty ? "\n全部通过 ✅" : "\n\(failures.count) 项失败 ❌")
        if !failures.isEmpty {
            exit(1)
        }
    }
}
