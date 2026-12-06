import Foundation
import os

/// 实时同步 OpenCode Go 套餐模型列表
/// 真源：GET https://opencode.ai/zen/go/v1/models（无鉴权，OpenAI 风格 list）
/// App Group 缓存 + 24h TTL + 硬编码回退，保证离线与首屏可用
enum ModelRegistry {
    static let suiteName = PlatformConfig.appGroupID
    static let cacheKey = "go_model_ids"
    static let cacheDateKey = "go_model_ids_date"
    static let ttl: TimeInterval = 24 * 3600

    // 回退列表：2026-12-06 官方 Console 配额表快照，保证首装/断网时不会退回已下架模型。
    // 顺序与 Console 的 Go 5h 配额顺序一致。
    static let fallbackOrdered: [String] = [
        "kimi-k3",
        "gemini-4-argon",
        "qwen3.8-max",
        "grok-4.7",
        "glm-5.4",
        "step-5",
        "qwen4-max",
        "kimi-k3.1-pro",
        "minimax-m4",
        "deepseek-v4-pro",
        "hy4-preview",
        "gpt-5.6-luna",
        "glm-5.3",
        "hy4",
        "minimax-m3",
        "mimo-v2.6-pro",
        "claude-haiku-5-5",
        "minimax-m3.1-flash",
        "gpt-6-luna",
        "hy3",
        "qwen3.7-plus",
        "qwen3.8-flash",
        "glm-5.3-flash",
        "longcat-2.5",
        "mimo-v2.6-flash",
        "deepseek-v4.1-flash",
        "muse-spark-1.2-contributor",
        "muse-spark-1.3-contributor",
        "hy4-flash",
        "beam-contributor",
        "iceman-contributor-free",
        "subq-savant-1.4-free",
    ]

    /// 缓存里必须出现的模型，缺任何一个都视为过期（否则数量凑够也发现不了漏抓）
    static let requiredKeys: Set<String> = [
        "kimi-k3", "qwen3.8-max", "gpt-6-luna", "hy4-flash",
        "longcat-2.5", "iceman-contributor-free", "subq-savant-1.4-free",
    ]

    private static let logger = Logger(subsystem: "com.steve233.opencodego", category: "ModelRegistry")
    private static let endpoint = URL(string: "https://opencode.ai/zen/go/v1/models")!

    // MARK: - Cache

    static func cachedOrderedSync() -> [String] {
        guard let d = UserDefaults(suiteName: suiteName),
              let arr = d.stringArray(forKey: cacheKey), !arr.isEmpty else {
            return fallbackOrdered
        }
        // 迁移：旧缓存仅 17/19 项，自动视为过期，返回回退以避免显示不全（下次刷新会写新）
        if arr.count < fallbackOrdered.count {
            return fallbackOrdered
        }
        // 若缺少关键新模型（如 kimi-k3/qwen/union-alpha），也视为过期回退
        if !requiredKeys.isSubset(of: Set(arr.map { $0.lowercased() })) {
            return fallbackOrdered
        }
        return arr
    }

    /// 仅用于判断缓存是否过期（含迁移过期）
    static var isCacheOutdated: Bool {
        guard let d = UserDefaults(suiteName: suiteName),
              let arr = d.stringArray(forKey: cacheKey), !arr.isEmpty else { return true }
        if arr.count < fallbackOrdered.count { return true }
        if !requiredKeys.isSubset(of: Set(arr.map { $0.lowercased() })) { return true }
        if let date = cachedDate(), Date().timeIntervalSince(date) < ttl { return false }
        return true
    }

    static func cachedDate() -> Date? {
        UserDefaults(suiteName: suiteName)?.object(forKey: cacheDateKey) as? Date
    }

    static func save(_ ids: [String]) {
        guard !ids.isEmpty else { return }
        let d = UserDefaults(suiteName: suiteName)
        d?.set(ids, forKey: cacheKey)
        d?.set(Date(), forKey: cacheDateKey)
        d?.synchronize()
        logger.info("ModelRegistry cached \(ids.count) models")
    }

    // MARK: - Remote

    struct ListResponse: Codable {
        let data: [Item]
        struct Item: Codable { let id: String }
    }

    static func fetchRemote() async -> [String]? {
        var req = URLRequest(url: endpoint)
        req.timeoutInterval = 10
        req.setValue("*/*", forHTTPHeaderField: "Accept")
        // 无需鉴权，轻量请求
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            logger.warning("ModelRegistry fetchRemote http failed")
            return nil
        }
        // 兼容两种形态：{data:[{id}]} 与 裸数组（防御）
        if let decoded = try? JSONDecoder().decode(ListResponse.self, from: data) {
            let ids = decoded.data.map { $0.id.lowercased() }.filter { !$0.isEmpty }
            if !ids.isEmpty { return ids }
        }
        // 防御：尝试直接解析 [String]
        if let arr = try? JSONDecoder().decode([String].self, from: data) {
            return arr.map { $0.lowercased() }
        }
        // 防御：尝试 {data:["id1","id2"]}
        if let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let arr = json["data"] as? [String] {
            return arr.map { $0.lowercased() }
        }
        logger.warning("ModelRegistry decode failed")
        return nil
    }

    /// 若缓存过期或为空则拉取，成功则写缓存，返回最新列表（缓存或 remote 或 fallback）
    @discardableResult
    static func refreshIfNeeded(force: Bool = false) async -> [String] {
        let now = Date()
        let cached = cachedOrderedSync()
        let hasCache = UserDefaults(suiteName: suiteName)?.stringArray(forKey: cacheKey) != nil
        let date = cachedDate()
        let stale = date == nil || now.timeIntervalSince(date!) >= ttl || isCacheOutdated

        if !force, hasCache, !stale {
            return cached
        }
        if let remote = await fetchRemote(), !remote.isEmpty {
            // 去重保持原序
            var seen = Set<String>()
            let deduped = remote.filter { seen.insert($0).inserted }
            save(deduped)
            return deduped
        }
        // 拉取失败回退缓存或 fallback
        return cached
    }

    // MARK: - Zen 免费模型（图例要跟「当前在架」同步，Zen 侧也得知道谁还没下架）

    static let zenCacheKey = "zen_model_ids"
    static let zenCacheDateKey = "zen_model_ids_date"
    /// 回退：2026-09-17 Zen 免费实时列表（8 个）
    static let zenFallbackOrdered: [String] = [
        "big-pickle",
        "deepseek-v4-flash-free",
        "muse-spark-1.3-contributor-free",
        "muse-spark-1.2-contributor-free",
        "mimo-v2.5-free",
        "ling-3.0-flash-fin-free",
        "nemotron-3-ultra-free",
        "nemotron-3.5-lightning-free",
    ]
    private static let zenEndpoint = URL(string: "https://opencode.ai/zen/v1/models")!

    /// Zen 免费模型判定：`-free` 后缀 + 历史特例 big-pickle
    static func isZenFree(_ id: String) -> Bool {
        let s = id.lowercased()
        return s.hasSuffix("-free") || s == "big-pickle"
    }

    static func cachedZenOrderedSync() -> [String] {
        guard let d = UserDefaults(suiteName: suiteName),
              let arr = d.stringArray(forKey: zenCacheKey), !arr.isEmpty else {
            return zenFallbackOrdered
        }
        return arr
    }

    @discardableResult
    static func refreshZenIfNeeded(force: Bool = false) async -> [String] {
        let d = UserDefaults(suiteName: suiteName)
        let cached = cachedZenOrderedSync()
        let date = d?.object(forKey: zenCacheDateKey) as? Date
        let stale = force || date == nil || Date().timeIntervalSince(date!) >= ttl
        if !stale { return cached }

        var req = URLRequest(url: zenEndpoint)
        req.timeoutInterval = 10
        req.setValue("*/*", forHTTPHeaderField: "Accept")
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode),
              let decoded = try? JSONDecoder().decode(ListResponse.self, from: data) else {
            logger.warning("ModelRegistry zen fetch failed")
            return cached
        }
        let ids = decoded.data.map { $0.id.lowercased() }.filter { isZenFree($0) }
        guard !ids.isEmpty else { return cached }
        var seen = Set<String>()
        let deduped = ids.filter { seen.insert($0).inserted }
        d?.set(deduped, forKey: zenCacheKey)
        d?.set(Date(), forKey: zenCacheDateKey)
        logger.info("ModelRegistry zen cached \(deduped.count) models")
        return deduped
    }

    /// 合并远程顺序与历史出现模型：remote 原序优先，历史中已出现但 remote 已下架的追加到末尾字母序，避免历史堆叠柱突然无色
    static func mergedOrdered(remote: [String], historical: Set<String>) -> [String] {
        let historicalNorm = Set(historical.map { $0.lowercased().replacingOccurrences(of: "-go", with: "").replacingOccurrences(of: " (go)", with: "") })
        let remoteNorm = remote.map { $0.lowercased() }
        let inRemote = remoteNorm.filter { historicalNorm.contains($0) || historical.isEmpty }
        // 实际图例计算由调用方完成：remote.filter{historical.contains} + remainder.sorted()
        // 此处仅返回 remote 作为基准有序列表
        _ = inRemote
        return remoteNorm
    }
}
