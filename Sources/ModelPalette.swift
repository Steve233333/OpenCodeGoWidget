import SwiftUI
#if os(macOS)
import AppKit
#elseif os(iOS)
import UIKit
#endif

enum ModelPalette {
    // Go 套餐模型顺序：实时同步 https://opencode.ai/zen/go/v1/models
    // 首屏直接读 App Group 缓存（ModelRegistry），无网回退到当前 Console 全量快照
    static var ordered: [String] {
        ModelRegistry.cachedOrderedSync()
    }

    /// 2026-09-22（用户要求）：**只有 Go 配额表里有的模型才给区分色**，表外的一律归到灰色「其他」。
    /// 名单来自 GoQuotaRegistry（opencode.ai/console/go），拿不到时用内置兜底表。
    static var quotaSlugs: [String] {
        let live = GoQuotaRegistry.cachedSync().map { $0.slug }
        return live.isEmpty ? GoQuotaRegistry.fallbackQuotas.map { $0.slug } : live
    }
    static var quotaLower: Set<String> { Set(quotaSlugs.map { $0.lowercased() }) }
    static let otherName = "其他"
    static let otherGray = Color(red: 0.74, green: 0.74, blue: 0.76)

    /// 显示名：优先用 Go 配额表里的官方名字（「GPT 5.6 Luna」「Kimi K3」这种），
    /// 拿不到再退回 slug。2026-09-22 用户问"GPT 去哪了"——就是图例一直显示的是
    /// 原始 slug（小写 gpt-5.6-luna），而下面配额面板显示的是官方名。
    static func displayName(_ model: String) -> String {
        let key = model.lowercased()
        if key == otherName.lowercased() { return otherName }
        let table = GoQuotaRegistry.cachedSync().isEmpty ? GoQuotaRegistry.fallbackQuotas : GoQuotaRegistry.cachedSync()
        if let hit = table.first(where: { $0.slug.lowercased() == key }) { return hit.displayName }
        return shortName(model)
    }

    /// 把一天的 entries 折成「配额表模型（各自颜色）+ 其他（灰色一类）」。
    /// 图表和「今日模型」条都用它，保证图例与柱子一一对应。
    static func foldedEntries(_ entries: [String: Double]) -> [String: Double] {
        let allowed = quotaLower
        var out: [String: Double] = [:]
        for (model, cost) in entries where cost > 0 {
            if model.hasPrefix("(") { continue }        // (total) 之类的内部占位不进图
            if allowed.contains(model.lowercased()) {
                out[model, default: 0] += cost
            } else {
                out[otherName, default: 0] += cost
            }
        }
        return out
    }
    // 硬编码回退（与 ModelRegistry.fallbackOrdered 同源，保留兼容）
    static let fallbackOrdered: [String] = ModelRegistry.fallbackOrdered

    // 为每个模型分配与截图相近的淡色系，确保相邻色可区分
    static let mapping: [String: Color] = [
        "deepseek-v4-flash": Color(red: 0.90, green: 0.90, blue: 0.68), // 淡黄
        "deepseek-v4-flash-vision-exp": Color(red: 0.92, green: 0.82, blue: 0.68), // 桃
        "deepseek-v4-pro": Color(red: 0.72, green: 0.68, blue: 0.88), // 薰衣草
        "deepseek-v4.1-flash": Color(red: 0.86, green: 0.82, blue: 0.62),
        "gemini-4-argon": Color(red: 0.62, green: 0.78, blue: 0.94),
        "glm-5": Color(red: 0.98, green: 0.68, blue: 0.68), // 浅粉
        "glm-5.1": Color(red: 0.95, green: 0.65, blue: 0.65),
        "glm-5.2": Color(red: 0.92, green: 0.62, blue: 0.62),
        "glm-5.3": Color(red: 0.88, green: 0.60, blue: 0.58),
        "glm-5.3-flash": Color(red: 0.96, green: 0.74, blue: 0.62),
        "glm-5.4": Color(red: 0.84, green: 0.55, blue: 0.56),
        "gpt-5.6-luna": Color(red: 0.68, green: 0.80, blue: 0.92), // 淡蓝
        "gpt-6-luna": Color(red: 0.58, green: 0.72, blue: 0.90),
        "grok-4.5": Color(red: 0.85, green: 0.78, blue: 0.62), // 米褐
        "grok-4.7": Color(red: 0.78, green: 0.72, blue: 0.58),
        "hy3": Color(red: 0.88, green: 0.88, blue: 0.62),
        "hy4": Color(red: 0.74, green: 0.88, blue: 0.56),
        "hy4-preview": Color(red: 0.82, green: 0.90, blue: 0.52),
        "hy4-flash": Color(red: 0.68, green: 0.92, blue: 0.58),
        "beam-contributor": Color(red: 0.96, green: 0.78, blue: 0.48),
        "iceman-contributor-free": Color(red: 0.60, green: 0.84, blue: 0.96),
        "step-5": Color(red: 0.82, green: 0.72, blue: 0.94),
        "qwen4-max": Color(red: 0.52, green: 0.64, blue: 0.90),
        "hy3-preview": Color(red: 0.92, green: 0.88, blue: 0.50), // Hy 预览 黄
        "kimi-k2.5": Color(red: 0.70, green: 0.90, blue: 0.75),
        "kimi-k2.6": Color(red: 0.68, green: 0.92, blue: 0.80), // 薄荷
        "kimi-k2.7-code": Color(red: 0.72, green: 0.68, blue: 0.92), // 紫
        "kimi-k3": Color(red: 0.60, green: 0.72, blue: 0.95), // K3 深蓝
        "kimi-k3.1-pro": Color(red: 0.52, green: 0.66, blue: 0.92),
        "crouton-alpha-free": Color(red: 0.96, green: 0.72, blue: 0.46), // 焦糖橙
        "longcat-2.5-free": Color(red: 0.38, green: 0.82, blue: 0.70), // 青绿
        "longcat-2.5": Color(red: 0.38, green: 0.82, blue: 0.70),
        "longcat-2.5-preview-free": Color(red: 0.52, green: 0.82, blue: 0.70), // 兼容旧 ID
        "mimo-v2.5": Color(red: 0.62, green: 0.88, blue: 0.82), // 青绿
        "mimo-v2.5-pro": Color(red: 0.72, green: 0.78, blue: 0.92),
        "mimo-v2.6-flash": Color(red: 0.56, green: 0.86, blue: 0.78),
        "mimo-v2.6-pro": Color(red: 0.62, green: 0.80, blue: 0.92),
        "mimo-v2-pro": Color(red: 0.58, green: 0.80, blue: 0.88),
        "mimo-v2-omni": Color(red: 0.66, green: 0.84, blue: 0.90),
        "minimax-m2.5": Color(red: 0.80, green: 0.70, blue: 0.90),
        "minimax-m2.7": Color(red: 0.78, green: 0.72, blue: 0.92),
        "minimax-m3": Color(red: 0.92, green: 0.72, blue: 0.82),
        "minimax-m3.1-flash": Color(red: 0.86, green: 0.66, blue: 0.90),
        "minimax-m4": Color(red: 0.82, green: 0.60, blue: 0.88),
        "subq-savant-1.4-free": Color(red: 0.55, green: 0.78, blue: 0.95),
        "claude-haiku-5-5": Color(red: 0.94, green: 0.74, blue: 0.64),
        "muse-spark-1.2-contributor": Color(red: 0.72, green: 0.92, blue: 0.72), // 截图中最高的淡绿
        "muse-spark-1.3-contributor": Color(red: 0.62, green: 0.88, blue: 0.70), // 1.3 略深一档，与 1.2 区分
        "muse-ember-1.1-free": Color(red: 0.92, green: 0.64, blue: 0.48), // Ember 暖橙
        "qwen3.5-plus": Color(red: 0.75, green: 0.80, blue: 0.95),
        "qwen3.6-plus": Color(red: 0.70, green: 0.78, blue: 0.94),
        "qwen3.7-plus": Color(red: 0.65, green: 0.76, blue: 0.92),
        "qwen3.7-max": Color(red: 0.60, green: 0.70, blue: 0.90),
        "qwen3.8-max": Color(red: 0.55, green: 0.68, blue: 0.88),
        "qwen3.8-flash": Color(red: 0.64, green: 0.82, blue: 0.92),
        "union-alpha": Color(red: 0.45, green: 0.85, blue: 0.45), // 限时免费 亮绿（2026-09 起由 Union 接手）
        // 历史用量专用：ox-alpha-free 2026-08-28 已从 Go 下架，留着是为了 8-9 月旧柱子颜色不跳变
        "ox-alpha-free": Color(red: 0.62, green: 0.80, blue: 0.62), // 褪色绿
        "omen-alpha": Color(red: 0.40, green: 0.80, blue: 0.72), // 深青绿（API 有、文档配额表没有）
        // 兼容旧模型名别名
        "muse-spark": Color(red: 0.72, green: 0.92, blue: 0.72),
        "deepseek": Color(red: 0.90, green: 0.90, blue: 0.68),
        "mimo": Color(red: 0.62, green: 0.88, blue: 0.82),
        "glm": Color(red: 0.92, green: 0.62, blue: 0.62),
        "kimi": Color(red: 0.68, green: 0.92, blue: 0.80),
        "minimax": Color(red: 0.78, green: 0.72, blue: 0.92),
        "qwen": Color(red: 0.65, green: 0.76, blue: 0.92),
        "hy": Color(red: 0.88, green: 0.88, blue: 0.62),
    ]

    static func color(for model: String) -> Color {
        let key = model.lowercased()
        // 2026-09-22（用户要求）：**只有 Go 配额表里的模型才给区分色**，
        // 表外的（omen-alpha / union-alpha / ox-alpha-free / Zen 免费模型…）一律归到灰色「其他」。
        if key == otherName.lowercased() { return otherGray }
        let allowed = quotaLower
        if !allowed.isEmpty, !allowed.contains(key) { return otherGray }
        // 精确匹配优先
        if let c = mapping[key] { return c }
        // 子串匹配（处理带 -go 后缀或版本差异）
        for (k, c) in mapping where key.contains(k) {
            return c
        }
        // 兜底：按内容做稳定 hash 生成柔和色。
        // 不能用 hashValue：Swift 每次进程启动都会重新加盐，同一个模型（尤其已下架、
        // 只能靠兜底上色的那些）每次开 App 颜色都不一样，历史柱会跳色。
        var fnv: UInt64 = 0xcbf29ce484222325
        for byte in model.utf8 {
            fnv = (fnv ^ UInt64(byte)) &* 0x100000001b3
        }
        let h = Double(fnv % 360) / 360.0
        return Color(hue: h, saturation: 0.55, brightness: 0.88)
    }

    static func shortName(_ model: String) -> String {
        model.replacingOccurrences(of: " (go)", with: "").replacingOccurrences(of: "-go", with: "")
    }

    /// 图例后缀：Zen 免费模型别再一律标 (go)（usage 里的 key 是 `xxx-free` / `big-pickle` 这种）
    static func channelSuffix(_ model: String) -> String {
        let s = model.lowercased()
        if s.hasSuffix("-zen") || s.hasSuffix("-free") || s == "big-pickle" { return " (zen)" }
        return " (go)"
    }
}

// 品牌方环图标（深浅色自适应，用户提供的两张 PNG）
struct BrandIconView: View {
    @Environment(\.colorScheme) var colorScheme
    var size: CGFloat = 14
    private var imageName: String {
        // 用在浅色模式.png 为白外框（浅色），用在深色模式.png 为黑外框（深色）
        // Bundle.main 在 App 与 Widget appex 中指向各自 bundle，需确保图片已拷贝到两处 Resources
        colorScheme == .dark ? "BrandDark" : "BrandLight"
    }
    var body: some View {
        Group {
            if let image = platformBrandImage() {
                image
                    .resizable()
                    .interpolation(.high)
                    .scaledToFit()
            } else {
                // 回退：若资源缺失，显示之前的自绘方环，避免空白
                ZStack {
                    RoundedRectangle(cornerRadius: size * 0.14, style: .continuous)
                        .fill(colorScheme == .dark ? Color.black : Color.white)
                    RoundedRectangle(cornerRadius: size * 0.05, style: .continuous)
                        .fill(Color(red: 0.32, green: 0.45, blue: 0.49))
                        .frame(width: size * 0.46, height: size * 0.62)
                }
            }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: size * 0.12, style: .continuous))
    }

    private func platformBrandImage() -> Image? {
        guard let path = Bundle.main.path(forResource: imageName, ofType: "png") else { return nil }
#if os(macOS)
        guard let image = NSImage(contentsOfFile: path) else { return nil }
        return Image(nsImage: image)
#elseif os(iOS)
        guard let image = UIImage(contentsOfFile: path) else { return nil }
        return Image(uiImage: image)
#else
        return nil
#endif
    }
}

// 图例换行视图，主 App 用（一次性全画，避免 ScrollView 里 LazyVGrid 可视区误算留白）
struct WrappingLegendView: View {
    let models: [String]
    var body: some View {
        // 注意：主 App 纵向 ScrollView 里 LazyVGrid 会在窗口恢复滚动位置时误算可视区，
        // 导致图例只画出前几格、上下拉一下才补全；SwiftUI 没有非 Lazy 的 VGrid，
        // 故用 HStack 手动按 4 列分页一次全画（30 多项内存可忽略），禁用懒加载。
        let cols = 4
        let rows = (models.count + cols - 1) / cols
        VStack(alignment: .leading, spacing: 6) {
            ForEach(0..<rows, id: \.self) { r in
                HStack(spacing: 8) {
                    ForEach(0..<cols, id: \.self) { c in
                        let idx = r * cols + c
                        if idx < models.count {
                            let m = models[idx]
                            HStack(spacing: 4) {
                                Rectangle()
                                    .fill(ModelPalette.color(for: m))
                                    .frame(width: 12, height: 8)
                                    .clipShape(RoundedRectangle(cornerRadius: 2))
                                    .overlay(RoundedRectangle(cornerRadius: 2).stroke(Color.primary.opacity(0.12), lineWidth: 0.5))
                                Text(ModelPalette.displayName(m) + ModelPalette.channelSuffix(m))
                                    .font(.system(size: 9))
                                    .lineLimit(1)
                                    // 长名字（muse-spark-1.2-contributor-free (zen) 这种）自动缩字号，
                                    // 别截断成和 Go 版一模一样的「muse-spark-1.2-contribu…」
                                    .minimumScaleFactor(0.72)
                                    .foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
            }
        }
    }
}
