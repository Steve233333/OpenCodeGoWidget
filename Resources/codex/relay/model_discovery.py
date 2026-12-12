#!/usr/bin/env python3
"""Auto-discover Go models from opencode.ai and sync models.json.

Fetches GET https://opencode.ai/zen/go/v1/models (no auth, 10s timeout),
handles 3 response shapes, lowercases/dedups, then clones a template
entry per new id into ~/.codex-deepseek/models.json with visibility=hide
(newModelPolicy=off). Safe to run repeatedly (TTL 24h, atomic write, backup).

Usage:
  python3 model_discovery.py --sync            # fetch + merge
  python3 model_discovery.py --sync --force    # ignore TTL
  python3 model_discovery.py --dry-run         # print what would be added
  python3 model_discovery.py --list            # print remote ids
  python3 model_discovery.py --sync-derived    # only rebuild 代理档位表 + 桌面白名单

每次 --sync 结束还会同步另两层"档位副本"（2026-09-10 起）：
  1) 目录层  models.json（模型自己声明几档）      <- 本文件主流程
  2) 代理层  reasoning_registry.json             <- 由目录生成，relay 读它做 clamp
  3) 桌面层  config.toml [desktop] enabled-reasoning-efforts
                                                <- 由目录生成，决定滑杆能显示几档
手工实测的档位请写 reasoning_overrides.json（覆盖层），registry 已是生成物，别手改。
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import tempfile
import time

# 2026-09-19：python.org 的 Python 没跑过 "Install Certificates.command" 时没有 CA 根证书，
# 任何 HTTPS 都会 SSL: CERTIFICATE_VERIFY_FAILED（新机器上表现为"自动发现静默失败"）。
# macOS 自带 /etc/ssl/cert.pem，这里兜底指过去。
if not os.environ.get("SSL_CERT_FILE") and os.path.exists("/etc/ssl/cert.pem"):
    os.environ["SSL_CERT_FILE"] = "/etc/ssl/cert.pem"
import urllib.request
from pathlib import Path

GO_MODELS_URL = "https://opencode.ai/zen/go/v1/models"
GO_DOCS_URLS = ["https://opencode.ai/docs/zh-cn/go/", "https://opencode.ai/docs/go/"]
GO_CONSOLE_URL = "https://opencode.ai/console/go"
GO_QUOTA_URLS = [GO_CONSOLE_URL] + GO_DOCS_URLS
ZEN_MODELS_URL = "https://opencode.ai/zen/v1/models"
TTL_SECONDS = 24 * 3600
TIMEOUT = 10
QUOTA_TTL = 12 * 3600

# 2026-09-22（用户要求）：**不再往 Codex 里配置 Zen 模型**（含免费 Zen）。
# 默认关闭；需要临时装回来的话 `OPENCODE_INCLUDE_ZEN=1`。关闭时既不新增，
# 也会把 models.json 里已有的 *-zen 条目剪掉（下次点「配置」即生效）。
INCLUDE_ZEN = os.environ.get("OPENCODE_INCLUDE_ZEN", "").strip().lower() in ("1", "true", "yes", "on")

CODEX_HOME = Path.home() / ".codex-deepseek"
MODELS_JSON = CODEX_HOME / "models.json"
CACHE_DIR = Path.home() / ".local/share/agent-relay"
CACHE_FILE = CACHE_DIR / "go_models_cache.json"

# `/zen/go/v1/models` is the membership authority. The console quota table is
# allowed to lag behind (Muse Ember 1.1 was absent there for days), so it must
# only supply quotas/notes, never decide whether a chat model exists.
LAST_REMOTE_CATALOG = []
REMOTE_NON_CHAT_TYPES = {
    "audio", "decision", "embedding", "image", "moderation", "rerank",
}

# OpenCode Zen Free：上游 /zen/v1/models 动态识别（2026-09-05 改：原来硬编码 7 个，
# 新增 free（如 deepseek-v4-flash-free、muse-spark-1.3-contributor-free）永远进不来）。
# 规则：-free 后缀即 free 模型；big-pickle 是无后缀的历史特例（活着才收）。
ZEN_FREE_EXTRA_IDS = {"big-pickle"}
ZEN_FREE_EXCLUDE = set()
ZEN_FREE_LEGACY = [
    "big-pickle",
    "hy3-free",
    "ling-3.0-flash-fin-free",
    "mimo-v2.5-free",
    "muse-spark-1.2-contributor-free",
    "nemotron-3-ultra-free",
    "nemotron-3.5-lightning-free",
]
ZEN_FREE_IDS = ZEN_FREE_LEGACY  # 兼容旧引用；抓取失败时的回退名单
ZEN_CACHE_FILE = CACHE_DIR / "zen_models_cache.json"
REASONING_REGISTRY = CACHE_DIR / "reasoning_registry.json"
# 剪枝挂起表：模型第一次从结构化模型接口消失时只记一笔，要连续缺席
# PRUNE_GRACE_SECONDS 才真剪；接口失败或可疑缩表时完全禁用剪枝。
PRUNE_PENDING_FILE = CACHE_DIR / "prune_pending.json"
PRUNE_GRACE_SECONDS = 12 * 3600  # 两轮（launchd 每 6 小时跑一次）
CATALOG_BASELINE_NAME = "models_catalog_baseline.json"
GENERIC_REASONING = ["high"]

# 手工锁定的显示名 base（不含 "(Go)"/"(Zen)" 后缀）：
#   - Muse 家族是 picker 单行补丁的对照样本，别让官方 name 改掉
#   - big-pickle / muse-*-free 的官方 name 会丢掉 Free/Contributor 标记，照抄反而更差
#   - hy4-preview 官方写成 "Hy4 preview"（小写），本地保留首字母大写
DISPLAY_NAME_OVERRIDES = {
    "big-pickle": "Big Pickle Free",
    "muse-spark-1.3-contributor": "Muse Spark-1.3-Contributor",
    "muse-spark-1.2-contributor": "Muse Spark 1.2 Contributor",
    "muse-spark-1.3-contributor-free": "Muse Spark 1.3 Contributor Free",
    "muse-ember-1.1-free": "Muse Ember 1.1 Free",
    "hy4-preview": "Hy4-Preview",
    # 2026-09-22：Codex 桌面端的模型选择器会把**开头的 "GPT-" 吃掉**（models.json 里明明是
    # "GPT-5.6-Luna (Go)"，列表里显示成 "5.6 Luna (Go)"，用户来问"前面的 GPT 去哪了"）。
    # 换成空格写法（和官方文档 "GPT 5.6 Luna" 一致）绕开它的前缀规则。
    "gpt-5.6-luna": "GPT 5.6 Luna",
    "crouton-alpha-free": "Crouton Alpha Free",
}

# 这些官方显示名本身带空格，不再按 Go 传统替换成连字符；也不做手工钉死，
# 这样官网后续改名时下一轮同步会自动跟上。
SPACE_DISPLAY_IDS = {
    "hy4-flash",
    "beam-contributor",
    "longcat-2.5",
    "step-5",
    "iceman-contributor-free",
    "subq-savant-1.4-free",
    "muse-ember-1.1-free",
    "deepseek-v4.1-flash-fast",
}
SPACE_DISPLAY_FALLBACK = {
    "hy4-flash": "Hy4 Flash",
    "beam-contributor": "Beam Contributor",
    "longcat-2.5": "LongCat-2.5",
    "step-5": "Step 5",
    "iceman-contributor-free": "Iceman Contributor Free",
    "subq-savant-1.4-free": "SubQ Savant 1.4 Free",
    "muse-ember-1.1-free": "Muse Ember 1.1 Free",
    "deepseek-v4.1-flash-fast": "DeepSeek V4.1 Flash Fast",
}

# 手工实测档位覆盖层（唯一权威手工来源；首次运行自动从 reasoning_registry.json 迁移）
REASONING_OVERRIDES = CACHE_DIR / "reasoning_overrides.json"
# Codex 桌面端「模型控制可用档位」的白名单键（config.toml [desktop]）与档位顺序
DESKTOP_WHITELIST_KEY = "enabled-reasoning-efforts"
EFFORT_ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent"]
APP_DEFAULT_EFFORTS = ["low", "medium", "high", "xhigh", "ultra", "persistent"]

# opencodex 上游上下文/档位（无需安装 opencodex，自动拉取）
UPSTREAM_URL = "https://raw.githubusercontent.com/lidge-jun/opencodex/main/src/codex/data/upstream-models.json"
UPSTREAM_CACHE = CACHE_DIR / "upstream_context_cache.json"
UPSTREAM_TTL = 24 * 3600

# models.dev（OpenCode 官方同源元数据库，2026-09-05 接入）
# Go 模型在 provider 'opencode-go'，Zen 免费在 'opencode'；OpenCode 客户端就是读它
MODELSDEV_URL = "https://models.dev/api.json"
MODELSDEV_CACHE = CACHE_DIR / "modelsdev_cache.json"
MODELSDEV_TTL = 24 * 3600

# 手工实测过的 context 覆盖（优先于 models.dev；如 hy3 实测 262144，models.dev 写 256000）
CONTEXT_OVERRIDES = {
    "hy3": 262144,
    "hy4-flash": 1048576,
    "beam-contributor": 1048576,
    "longcat-2.5": 1000000,
    "step-5": 1000000,
    "subq-savant-1.4-free": 4194304,
    "muse-ember-1.1-free": 1048576,
    # 2026-09-17 union-alpha：网关报错原文 "the maximum context length is 262144 tokens including
    # the completion"（超长输入实测，300k 词被拒）；models.dev 同为 262144 / output 131072，
    # max_tokens 上限实测 131072（"max_tokens exceeds maximum of 131072"）。钉住防止上游元数据漂移。
    "union-alpha": 262144,
}

# models.dev 的元数据偶尔会晚于网关；新模型先用实测值钉住。Codex 只认
# text/image/audio，Hy4 Flash 官方声明是 text+image（没有 audio）。
INPUT_MODALITY_OVERRIDES = {
    "hy4-flash": ["text", "image"],
    "beam-contributor": ["text"],
    "longcat-2.5": ["text", "image"],
    "step-5": ["text", "image"],
    "subq-savant-1.4-free": ["text", "image"],
    "muse-ember-1.1-free": ["text", "image"],
}

# The API default is not always the first displayable reasoning option.
DEFAULT_REASONING_OVERRIDES = {
    "minimax-m4": "max",
    "subq-savant-1.4-free": "high",
}

# models.json fields that upstream owns and cannot be inferred from models.dev.
# Beam Contributor rejects every text.verbosity except medium; hiding the
# control and forcing the default avoids creating a permanently failing chat.
MODEL_FIELD_OVERRIDES = {
    "beam-contributor": {
        "support_verbosity": False,
        "default_verbosity": "medium",
    },
}

# Codex models.json schema 的 input_modalities 只认这三个（2026-09-05 副本卡 logo 实锤：
# models.dev 的 video/pdf 裸抄进 19 个模型 -> serde unknown variant -> config/read 全拒 -> 永远卡 splash）
ALLOWED_INPUT_MODALITIES = ("text", "image", "audio")

def _sanitize_modalities(mod):
    """models.dev modalities -> Codex 白名单交集；无合法值返回 None（保留模板现值）"""
    if not isinstance(mod, dict):
        return None
    kept = [v for v in (mod.get("input") or []) if v in ALLOWED_INPUT_MODALITIES]
    return kept or None

# Fallback ids (2026-12-12 `/zen/go/v1/models` chat snapshot)
FALLBACK_IDS = [
    "kimi-k3", "gemini-4-argon", "qwen3.8-max", "grok-4.7", "glm-5.4",
    "step-5", "qwen4-max", "kimi-k3.1-pro", "minimax-m4", "deepseek-v4-pro",
    "hy4-preview", "gpt-5.6-luna", "glm-5.3", "hy4", "minimax-m3", "mimo-v2.6-pro",
    "claude-haiku-5-5", "minimax-m3.1-flash", "gpt-6-luna", "hy3",
    "qwen3.7-plus", "qwen3.8-flash", "glm-5.3-flash", "longcat-2.5",
    "mimo-v2.6-flash", "deepseek-v4.1-flash", "muse-spark-1.2-contributor",
    "muse-spark-1.3-contributor", "hy4-flash", "beam-contributor",
    "iceman-contributor-free", "subq-savant-1.4-free",
    "muse-ember-1.1-free", "deepseek-v4.1-flash-fast",
]

GO_ALIASES = {
    "ox-alpha": "ox-alpha-free",
    "longcat-2.5-preview-free": "longcat-2.5",
    "hy4-flash-free": "hy4-flash",
    "beam-free": "beam-contributor",
    "longcat-2.0": "longcat-2.5",
    "longcat-2.5-free": "longcat-2.5",
    "step-5-preview": "step-5",
    "gemini-4-argon-contributor": "gemini-4-argon",
}

# 上游把限时免费模型转成正式付费 ID 时，目录条目原地迁移，不留下两个名字。
GO_MODEL_RENAMES = {
    "hy4-flash-free": "hy4-flash",
    "beam-free": "beam-contributor",
    "longcat-2.0": "longcat-2.5",
    "longcat-2.5-free": "longcat-2.5",
    "step-5-preview": "step-5",
    "gemini-4-argon-contributor": "gemini-4-argon",
}

# 这些条目已确认从官网目录长期下架；等 12 小时只会在选择器里继续暴露必然
# 失败的选项，因此确认下架后直接移除。未来新模型临时缺席仍走 12h grace。
GO_RETIRED_IDS = {
    "crouton-alpha-free",
    "space-bunny-free",
    "minimax-m3.1-flash-free",
    "step-5-preview-free",
    "cat-jam-free",
    "deepseek-v4-flash",
    "deepseek-v4-flash-vision-exp",
    "glm-5.1",
    "glm-5.2",
    "grok-4.6",
    "hy3",
    "hy4-preview",
    "kimi-k2.6",
    "kimi-k2.7-code",
    "mimo-v2.5",
    "mimo-v2.5-pro",
    "minimax-m2.7",
    "qwen3.6-plus",
    "qwen3.7-max",
}


def migrate_renamed_go_models(models):
    """Apply known Go model ID migrations in place.

    Returns ``(renamed, removed_duplicates)``. If both the old and new IDs are
    already present, the old duplicate is removed; otherwise the existing entry
    keeps its metadata and only changes its slug. This avoids waiting for the
    12-hour missing-model grace period when upstream promotes a model.
    """
    existing = {m.get("slug", "") for m in models if isinstance(m, dict)}
    renamed, removed = [], []
    for m in list(models):
        if not isinstance(m, dict):
            continue
        slug = m.get("slug", "")
        if not slug.endswith("-go"):
            continue
        old_id = slug[:-3]
        new_id = GO_MODEL_RENAMES.get(old_id)
        if not new_id:
            continue
        new_slug = new_id + "-go"
        if new_slug in existing and new_slug != slug:
            models.remove(m)
            existing.discard(slug)
            removed.append(slug)
            continue
        m["slug"] = new_slug
        m["display_name"] = _display_name_for(new_id, "Go", None)
        existing.discard(slug)
        existing.add(new_slug)
        renamed.append((slug, new_slug))
    for m in list(models):
        if not isinstance(m, dict):
            continue
        slug = m.get("slug", "")
        if not slug.endswith("-go"):
            continue
        if slug[:-3] in GO_RETIRED_IDS:
            models.remove(m)
            existing.discard(slug)
            removed.append(slug)
    return renamed, removed

# Display name -> id map for quota table (normalized)
DISPLAY_TO_ID = {
    "crouton alpha free": "crouton-alpha-free",
    "kimi k3": "kimi-k3",
    "qwen3.8 max": "qwen3.8-max",
    "grok 4.6": "grok-4.6",
    "glm-5.3-flash": "glm-5.3-flash",
    "glm-5.3": "glm-5.3",
    "glm-5.2": "glm-5.2",
    "glm-5.1": "glm-5.1",
    "kimi k2.7 code": "kimi-k2.7-code",
    "kimi k2.6": "kimi-k2.6",
    "longcat-2.0": "longcat-2.0",
    "mimo-v2.5": "mimo-v2.5",
    "mimo-v2.5-pro": "mimo-v2.5-pro",
    "minimax m3": "minimax-m3",
    "minimax m2.7": "minimax-m2.7",
    "muse spark 1.2 contributor": "muse-spark-1.2-contributor",
    "qwen3.7 max": "qwen3.7-max",
    "qwen3.7 plus": "qwen3.7-plus",
    "qwen3.6 plus": "qwen3.6-plus",
    "deepseek v4 pro": "deepseek-v4-pro",
    "deepseek v4 flash vision exp": "deepseek-v4-flash-vision-exp",
    "deepseek v4 flash": "deepseek-v4-flash",
    # 2026-09-17：文档写 "Union Alpha Free"，网关真实 id 是 union-alpha
    # （归一猜测会得到 union-alpha-free → 401 Model not supported，models.dev 里也没有这条可校正）
    "union alpha free": "union-alpha",
    # 2026-09-10：Go 表格行名 "DeepSeek V4.1 Flash"，网关真实 id 是 deepseek-flash
    # （models.dev 同源；猜成 deepseek-v4.1-flash 会 401 Model not supported）
    "deepseek v4.1 flash": "deepseek-flash",
    "hy3": "hy3",
    "gpt 5.6 luna": "gpt-5.6-luna",
    "deepseek v4 flash vision exp": "deepseek-v4-flash-vision-exp",
    "qwen3.8 max": "qwen3.8-max",
}

def _norm_display(s):
    return re.sub(r"\s+", " ", s.strip().lower().replace("-", " ").replace("–", " ")).strip()

def _ctx_text(ctx):
    """上下文长度 → 人话（1000000 → 1M，262144 → 262K，缺了就不显示）"""
    if not isinstance(ctx, int) or ctx <= 0:
        return ""
    return f"{ctx/1_000_000:.0f}M" if ctx >= 1_000_000 else f"{ctx//1000}K"


def _describe_entry(e):
    """模型悬停提示（Codex 把 description 当 tooltip）。

    2026-10-14：以前每个模型都写 "OpenCode Go model (...), routed via opencode.ai Zen/Go proxy.
    auto-discovered <日期>" —— 纯英文样板、信息量低，用户看到一串黑框。现在给中文一行：
    「显示名 · Go/Zen · 上下文 1M · 档位 low/high/max」。
    """
    slug = e.get("slug") or ""
    name = e.get("display_name") or slug
    kind = "Zen" if slug.endswith("-zen") else "Go"
    if slug.endswith("-free") and kind == "Zen":
        kind = "Zen 免费"
    bits = [name]
    if "(go)" not in name.lower() and "(zen)" not in name.lower():
        bits.append(kind)   # 显示名里已带 (Go)/(Zen) 就别重复
    ctx = _ctx_text(e.get("context_window") or e.get("max_context_window"))
    if ctx:
        bits.append(f"上下文 {ctx}")
    levels = [lv.get("effort") for lv in (e.get("supported_reasoning_levels") or [])
              if isinstance(lv, dict) and lv.get("effort")]
    if levels:
        bits.append("档位 " + "/".join(levels))
    return " · ".join(bits)


def normalize_descriptions(models):
    """把每个模型的 description 重写成上面那种中文一行（顺带修掉历史上被截断的残字）。"""
    n = 0
    for e in models or []:
        if not isinstance(e, dict):
            continue
        new = _describe_entry(e)
        if e.get("description") != new:
            e["description"] = new
            n += 1
    return n

def _modelsdev_id_index():
    """models.dev 的「归一显示名 / 官方 id」-> 官方 id。用于把文档表格行名归一到网关真 id。"""
    idx = {}
    try:
        for mid, v in (fetch_modelsdev() or {}).items():
            idx.setdefault(_norm_display(str(mid)), mid)
            name = v[3] if len(v) > 3 else mid
            if name:
                idx.setdefault(_norm_display(str(name)), mid)
    except Exception:
        return {}
    return idx

def _align_remote_id(norm_display, guess):
    """把「猜出来的 id」跟 models.dev 对齐。猜错时（如 deepseek v4.1 flash）改回官方 id。"""
    idx = _modelsdev_id_index()
    if not idx:
        return guess
    known = set(idx.values())
    if guess in known:
        return guess
    hit = idx.get(norm_display) or idx.get(re.sub(r"\(.*\)", "", norm_display).strip())
    if hit:
        if hit != guess:
            _log(f"id 归一 {norm_display!r}: {guess} -> {hit} (models.dev)")
        return hit
    return guess

# 2026-09-17：Union Alpha Free 三格写「无限制」，白名单里只有「无限」-> 整行被当无效行丢掉，
# 连带 union-alpha-go 进不了 models.json。这里补上「无限制/不限/不限量」等写法。
FREE_TOKENS = {"-", "—", "", "限免", "免费", "无限", "无限制", "不限", "不限量",
               "∞", "不计配额", "限时免费", "限时免费不计配额", "free", "unlimited"}

def _is_free_val(v):
    t = v.strip().lower()
    return t in FREE_TOKENS or t == "无限" or "限免" in t or "免费" in t

def _log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)

def _atomic_write_text(path: Path, text: str) -> None:
    """原子写，且每次用唯一临时文件。

    2026-11-21：旧写法固定写 `<name>.tmp` 再 rename。ensure-relay 和安装器同时
    触发 model_discovery 时，先完成的进程会把 tmp rename 走，另一个进程随后
    `tmp.replace(path)` 必然 FileNotFoundError（discovery.err.log 里的那串
    models.tmp -> models.json 堆栈）。mkstemp 每次给独立文件名，rename 仍然
    是原子换入，并发写只会互相覆盖最终内容，不会丢文件。
    """
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass

QUOTA_CACHE_FILE = CACHE_DIR / "go_quota_cache.json"
# 最近一次成功抓到的配额页（剥标签、只留字母数字的归一化文本）。
# 用途：剪枝前的安全闸——文档里还写着这个模型，就说明是解析漏行而不是上游下架。
LAST_QUOTA_PAGE = ""
LAST_QUOTA_FETCH_VALID = False

_TAG_RE = re.compile(r"<[^>]*>")

def _norm_key(s):
    """归一化到只剩字母数字，用于「文档里还提不提到这个 id」的判断。"""
    return re.sub(r"[^a-z0-9]", "", str(s).lower())

def _strip_tags(s):
    return _TAG_RE.sub(" ", s)

def _cell_value(cell):
    """取单元格的「当前生效值」。

    配额表会给促销行加装饰：<del>旧值</del><br><strong>新值</strong>。
    有 <strong> 就取最后一个（当前值），否则整格剥标签。
    """
    strong = re.findall(r"<strong>(.*?)</strong>", cell, re.S | re.I)
    raw = strong[-1] if strong else cell
    return re.sub(r"\s+", " ", _strip_tags(raw)).strip()

def _cell_name(cell):
    """取行名：先丢掉 <br> 后面的促销备注（如 `4x · 9 月 20 日结束`）再剥标签。"""
    head = re.split(r"<br\s*/?>", cell, maxsplit=1, flags=re.I)[0]
    strong = re.findall(r"<strong>(.*?)</strong>", head, re.S | re.I)
    raw = strong[-1] if strong else head
    return re.sub(r"\s+", " ", _strip_tags(raw)).strip()

def parse_quota_rows(html):
    """解析配额表 -> [(名称, 5小时, 每周, 每月)]，容忍单元格里的任意嵌套标签。

    2026-09-14 事故：官方给 DeepSeek V4.1 Flash 那行加了
    `<br><small>4x · 9 月 20 日结束</small>` 和 `<del>6500</del><br><strong>26000</strong>`
    双值，旧正则 `<td>([^<]+)</td>` 匹配不到带标签的单元格 -> 整行消失 ->
    配额 id 27->26 -> 同步把 deepseek-v4.1-flash-go 当野模型剪掉，Codex 里再也选不到。
    所以这里一律「剥标签取文本」，不再假设单元格是纯文本。
    """
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)
        if len(cells) != 4:
            continue
        rows.append((_cell_name(cells[0]), _cell_value(cells[1]),
                     _cell_value(cells[2]), _cell_value(cells[3])))
    return rows


def parse_console_quota_ids(html):
    """Parse the current Console table's stable ``tr[data-model]`` ids."""
    if not isinstance(html, str) or "data-model" not in html:
        return []
    out = []
    for raw in re.findall(r'<tr\b[^>]*\bdata-model="([^"]+)"', html, re.IGNORECASE):
        rid = raw.strip().lower()
        if rid and re.fullmatch(r"[a-z0-9][a-z0-9._-]*", rid) and rid not in out:
            out.append(rid)
    return out

def _quota_page_key():
    """本次（或缓存里上次成功抓取）配额页的归一化文本。"""
    if LAST_QUOTA_PAGE:
        return LAST_QUOTA_PAGE
    try:
        return json.loads(QUOTA_CACHE_FILE.read_text()).get("page_norm") or ""
    except Exception:
        return ""

def _model_family(remote_id):
    """Stable family key used only for display ordering (deepseek/glm/qwen/...)."""
    s = str(remote_id or "").strip().lower()
    m = re.match(r"[a-z]+", s)
    if m:
        return m.group(0)
    return re.split(r"[-_.]", s, maxsplit=1)[0]

def _group_ids_by_family(ids):
    """Group same-family ids without inventing a global family ranking.

    A family's position is the position of its first model in the existing
    order; members stay in their original relative order inside the group.
    """
    rows = list(ids or [])
    first = {}
    for i, rid in enumerate(rows):
        first.setdefault(_model_family(rid), i)
    return [rid for _, rid in sorted(
        enumerate(rows),
        key=lambda pair: (first[_model_family(pair[1])], pair[0]),
    )]

def _load_prune_pending():
    """{bare_id: 首次发现缺席的时间戳}；读不到就当空。"""
    d = _read_json(PRUNE_PENDING_FILE, {})
    return d if isinstance(d, dict) else {}

def _save_prune_pending(d):
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PRUNE_PENDING_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
        tmp.replace(PRUNE_PENDING_FILE)
    except Exception as e:
        _log(f"prune_pending 写失败: {e!r}")

def _catalog_baseline_path():
    # Derive this from CACHE_DIR so isolated tests never touch the real baseline.
    return CACHE_DIR / CATALOG_BASELINE_NAME


def load_configured_default_model():
    """Return the top-level `model` from config.toml, before any [section]."""
    cfg = CODEX_HOME / "config.toml"
    try:
        text = cfg.read_text()
    except Exception:
        return None
    top_level = re.split(r"(?m)^\s*\[", text, maxsplit=1)[0]
    m = re.search(r'(?m)^\s*model\s*=\s*["\']([^"\']+)["\']', top_level)
    return m.group(1).strip() if m and m.group(1).strip() else None


def _load_catalog_baseline():
    data = _read_json(_catalog_baseline_path(), {})
    models = data.get("models") if isinstance(data, dict) else None
    return [copy.deepcopy(m) for m in models or []
            if isinstance(m, dict) and isinstance(m.get("slug"), str)]

def _save_catalog_baseline(models, allow_shrink=True):
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        final_models = copy.deepcopy(models or [])
        if not allow_shrink:
            by_slug = {m.get("slug") for m in final_models
                       if isinstance(m, dict) and isinstance(m.get("slug"), str)}
            for entry in _load_catalog_baseline():
                if entry.get("slug") not in by_slug:
                    final_models.append(entry)
                    by_slug.add(entry.get("slug"))
        payload = {"models": final_models}
        path = _catalog_baseline_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(path)
    except Exception as e:
        _log(f"catalog baseline 写失败: {e!r}")

def _cached_membership_ids():
    """IDs from the last structured endpoint/cache; None means "no safe filter"."""
    try:
        ids = json.loads(CACHE_FILE.read_text()).get("ids") or []
    except Exception:
        return None
    active = {str(x).strip().lower() for x in ids if isinstance(x, str) and str(x).strip()}
    if INCLUDE_ZEN:
        try:
            active |= {
                str(x).strip().lower()
                for x in (json.loads(ZEN_CACHE_FILE.read_text()).get("ids") or [])
                if isinstance(x, str) and str(x).strip()
            }
        except Exception:
            pass
    return active or None

def _catalog_heal_from_baseline(models):
    """Restore rows lost by a partial/external models.json overwrite."""
    baseline = _load_catalog_baseline()
    if not baseline:
        return models or [], []
    active = _cached_membership_ids()
    models = models or []
    by_slug = {m.get("slug"): m for m in models
               if isinstance(m, dict) and isinstance(m.get("slug"), str)}
    restored = []
    for entry in baseline:
        slug = entry.get("slug")
        if slug in by_slug:
            if by_slug[slug].get("visibility") != "list":
                by_slug[slug]["visibility"] = "list"
                restored.append(slug)
            continue
        if active is not None:
            bare = slug[:-3] if slug.endswith("-go") else (slug[:-4] if slug.endswith("-zen") else slug)
            if bare not in active:
                # The baseline may contain the historical superset. Restore only
                # rows still present in the last structured membership cache;
                # otherwise every sync resurrects models the API removed.
                continue
        restored_entry = copy.deepcopy(entry)
        restored_entry["visibility"] = "list"
        models.append(restored_entry)
        by_slug[slug] = restored_entry
        restored.append(slug)
    return models, restored

def fetch_quota_ids(timeout=TIMEOUT):
    """Fetch Go quota table as ids; auto-detect free rows (三列全 -/限免 => free) like Widget."""
    global LAST_QUOTA_PAGE, LAST_QUOTA_FETCH_VALID
    LAST_QUOTA_FETCH_VALID = False
    for url in GO_QUOTA_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0","Accept":"*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                html = r.read().decode(errors="replace")
            page_key = _norm_key(_strip_tags(html))
            console_ids = parse_console_quota_ids(html)
            if len(console_ids) >= 10:
                LAST_QUOTA_PAGE = page_key
                LAST_QUOTA_FETCH_VALID = True
                try:
                    CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    qc = {"ids": console_ids, "fetchedAt": int(time.time()), "page_norm": page_key}
                    (CACHE_DIR / "go_quota_cache.json").write_text(json.dumps(qc, ensure_ascii=False))
                except Exception:
                    pass
                _log(f"quota console {url} -> {len(console_ids)} ids")
                return console_ids
            rows = parse_quota_rows(html)
            # filter header row and price table
            filtered = []
            for x in rows:
                if x[0].strip().lower() in ("model","模型"):
                    continue
                if "$" in x[1] or "$" in x[2] or "$" in x[3]:
                    continue
                # quota row: at least h5 and weekly are numeric or free token
                h5, wk, mo = x[1].strip(), x[2].strip(), x[3].strip()
                h5_is = h5.replace(",","").replace("，","").isdigit() or _is_free_val(h5)
                wk_is = wk.replace(",","").replace("，","").isdigit() or _is_free_val(wk)
                mo_is = mo.replace(",","").replace("，","").isdigit() or _is_free_val(mo)
                # need at least h5 or wk is quota/free, and mo is quota/free (Widget requires h5+weekly)
                if not (h5_is and wk_is):
                    # allow free row where all three are free
                    if _is_free_val(h5) and _is_free_val(wk) and _is_free_val(mo):
                        pass
                    else:
                        continue
                filtered.append(x)
            rows = filtered
            ids = []
            for disp, h5, wk, mo in rows:
                norm = _norm_display(disp)
                rid = DISPLAY_TO_ID.get(norm)
                if not rid:
                    # handle "Ox Alpha Free" etc with parentheses
                    norm2 = re.sub(r"\(.*\)", "", norm).strip()
                    rid = DISPLAY_TO_ID.get(norm2)
                if not rid:
                    rid = re.sub(r"[^a-z0-9.\-]", "-", norm).strip("-")
                    rid = re.sub(r"-+", "-", rid).strip("-")
                    rid = rid.replace("gpt-5-6-luna","gpt-5.6-luna")
                # 归一：拿 models.dev 的官方 id 校正猜出来的 id（2026-09-10 加）
                rid = _align_remote_id(norm, rid)
                if rid and rid not in ids:
                    ids.append(rid)
            if len(ids) >= 10:
                LAST_QUOTA_PAGE = page_key
                LAST_QUOTA_FETCH_VALID = True
                # 与上次成功抓取对比：少了谁、少的那个是不是还在页面上（=解析漏行）
                prev_ids = []
                try:
                    prev_ids = json.loads((CACHE_DIR / "go_quota_cache.json").read_text()).get("ids") or []
                except Exception:
                    prev_ids = []
                gone = [i for i in prev_ids if i not in ids]
                if gone:
                    still = [i for i in gone if _norm_key(i) and _norm_key(i) in page_key]
                    _log(f"quota ids {len(prev_ids)} -> {len(ids)}，减少 {gone}"
                         + (f"；其中 {still} 在页面上仍出现 -> 判定解析漏行，剪枝已拦" if still else ""))
                try:
                    CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    qc = {"ids": ids, "fetchedAt": int(time.time()), "page_norm": page_key}
                    (CACHE_DIR / "go_quota_cache.json").write_text(json.dumps(qc, ensure_ascii=False))
                except Exception:
                    pass
                _log(f"quota table {url} -> {len(ids)} ids")
                return ids
        except Exception as e:
            _log(f"quota fetch {url} failed: {e!r}")
            continue
    try:
        qc = json.loads((CACHE_DIR / "go_quota_cache.json").read_text())
        if time.time() - qc.get("fetchedAt",0) < QUOTA_TTL:
            ids = qc["ids"]
            LAST_QUOTA_PAGE = qc.get("page_norm") or ""
            _log(f"quota cache -> {len(ids)} ids")
            return ids
    except Exception:
        pass
    return None

def _remote_catalog_from_payload(data):
    """Normalize `/zen/go/v1/models` shapes into model objects, preserving metadata."""
    if isinstance(data, list):
        raw_items = data
    elif isinstance(data, dict):
        raw_items = data.get("data")
        if not isinstance(raw_items, list):
            raw_items = data.get("models")
    else:
        raw_items = None
    if not isinstance(raw_items, list):
        return None
    out = []
    seen = set()
    for raw in raw_items:
        if isinstance(raw, str):
            item = {"id": raw}
        elif isinstance(raw, dict) and isinstance(raw.get("id"), str):
            item = copy.deepcopy(raw)
        else:
            continue
        rid = item["id"].strip().lower()
        if not rid or rid in seen:
            continue
        item["id"] = rid
        seen.add(rid)
        out.append(item)
    return out or None

def _remote_item_is_chat_model(item):
    """Accept chat models and legacy entries without type; reject explicit non-chat types."""
    if not isinstance(item, dict) or not item.get("id"):
        return False
    kind = str(item.get("type") or "").strip().lower()
    if kind in REMOTE_NON_CHAT_TYPES:
        return False
    if kind and kind != "chat":
        return False
    rid = str(item["id"]).lower()
    # Defensive fallback for old endpoints that omitted `type`.
    if re.search(r"(?:^|[-_])(decision|embedding)(?:[-_]|$)", rid):
        return False
    return True

def _remote_input_modalities(item):
    """Map endpoint MIME modalities to the Codex models.json whitelist."""
    modalities = item.get("modalities")
    if not isinstance(modalities, dict):
        return None
    inputs = modalities.get("input")
    if not isinstance(inputs, list):
        return None
    out = []
    for raw in inputs:
        value = str(raw).strip().lower()
        if value == "text" and "text" not in out:
            out.append("text")
        elif value.startswith("image/") and "image" not in out:
            out.append("image")
        elif value.startswith("audio/") and "audio" not in out:
            out.append("audio")
    return {"input": out} if out else None

def remote_metadata_map(modelsdev_map=None, catalog=None):
    """Overlay endpoint truth on models.dev metadata.

    The vendor `/models` response is authoritative for the model it just listed;
    models.dev fills only fields the endpoint omitted.
    """
    out = dict(modelsdev_map or {})
    for item in (catalog if catalog is not None else LAST_REMOTE_CATALOG) or []:
        if not isinstance(item, dict):
            continue
        rid = str(item.get("id") or "").strip().lower()
        if not rid:
            continue
        old = out.get(rid)
        ctx, levels, modalities, name, provider = (
            tuple(old) if isinstance(old, (list, tuple)) and len(old) >= 5
            else (0, [], {}, None, "opencode-go")
        )
        endpoint_ctx = ((item.get("limit") or {}).get("context"))
        if isinstance(endpoint_ctx, int) and endpoint_ctx > 0:
            ctx = endpoint_ctx
        caps = item.get("capabilities") or {}
        reasoning = caps.get("reasoning") or {}
        endpoint_levels = reasoning.get("effort")
        if isinstance(endpoint_levels, list):
            cleaned = [str(v).lower() for v in endpoint_levels
                       if isinstance(v, str) and v.lower() != "minimal"]
            if cleaned:
                levels = cleaned
        endpoint_modalities = _remote_input_modalities(item)
        if endpoint_modalities:
            modalities = endpoint_modalities
        endpoint_name = item.get("name")
        if isinstance(endpoint_name, str) and endpoint_name.strip():
            name = endpoint_name.strip()
        out[rid] = (int(ctx or 0), list(levels or []), modalities or {},
                    name or rid, provider or "opencode-go")
    return out

def fetch_remote_ids(timeout=TIMEOUT):
    """Fetch Go models and return chat-capable ids.

    Also stores the full normalized objects in ``LAST_REMOTE_CATALOG`` so sync
    can use endpoint context/reasoning/modality as authoritative metadata.
    """
    global LAST_REMOTE_CATALOG
    LAST_REMOTE_CATALOG = []
    req = urllib.request.Request(GO_MODELS_URL, headers={"Accept": "*/*", "User-Agent": "model-discovery/1.0"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
            data = json.loads(raw.decode())
    except Exception as e:
        _log(f"fetch failed: {e!r}")
        return None
    catalog = _remote_catalog_from_payload(data)
    if not catalog:
        return None
    LAST_REMOTE_CATALOG = catalog
    chat = [item for item in catalog if _remote_item_is_chat_model(item)]
    skipped = {}
    for item in catalog:
        if item in chat:
            continue
        kind = str(item.get("type") or "unknown").strip().lower()
        skipped[kind] = skipped.get(kind, 0) + 1
    if skipped:
        detail = ",".join(f"{k}={v}" for k, v in sorted(skipped.items()))
        _log(f"remote non-chat filtered: {detail}")
    ids = [item["id"] for item in chat]
    return ids or None

def load_cache():
    if not CACHE_FILE.exists():
        return None
    try:
        j = json.loads(CACHE_FILE.read_text())
        return j
    except Exception:
        return None

def save_cache(ids, catalog=None):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    j = {
        "ids": ids,
        "models": catalog or [],
        "fetchedAt": int(time.time()),
        "fetchedAtStr": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _atomic_write_text(CACHE_FILE, json.dumps(j, ensure_ascii=False, indent=2))

def is_cache_fresh(cache):
    if not cache:
        return False
    age = time.time() - cache.get("fetchedAt", 0)
    return age < TTL_SECONDS

def load_models_json():
    """Load models.json, recovering missing rows from the last-known-good baseline."""
    models = []
    parse_error = None
    if MODELS_JSON.exists():
        try:
            data = json.loads(MODELS_JSON.read_text())
            raw_models = data.get("models") if isinstance(data, dict) else None
            if isinstance(raw_models, list):
                models = [m for m in raw_models
                          if isinstance(m, dict) and isinstance(m.get("slug"), str)]
            else:
                parse_error = "models 不是数组"
        except Exception as e:
            parse_error = repr(e)
    if parse_error:
        _log(f"models.json 损坏（{parse_error}），按 last-known-good 基线恢复")
    models, restored = _catalog_heal_from_baseline(models)
    if restored:
        _log(f"catalog restored {len(restored)} model(s): {restored}")
    return {"models": models, "_catalog_recovered": restored}

def _reasoning_registry_path():
    return CACHE_DIR / "reasoning_registry.json"

def _reasoning_overrides_path():
    return CACHE_DIR / "reasoning_overrides.json"

def _read_json(path, default):
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        pass
    return default

def _effective_levels(bare, lookup, md_entry, up_entry, overrides):
    """档位优先级：覆盖层（手工实测）> models.dev > opencodex。

    返回 (levels, manual)。manual=True 表示这组档位来自 reasoning_overrides.json，
    同步时要把目录里的陈旧值纠回来（2026-09-17 修：以前有覆盖层的条目反而被目录反压，
    老机器上错档位永远修不好，registry 还会照着错的目录生成）。
    """
    manual = overrides.get(bare) or overrides.get(lookup)
    if manual:
        return list(manual), True
    from_remote = (md_entry[1] if md_entry else None) or (up_entry[1] if up_entry else None)
    return (list(from_remote) if from_remote else None), False


def load_reasoning_overrides():
    """手工实测档位覆盖层（唯一权威手工来源）。

    首次运行从旧的 reasoning_registry.json 迁移一次；此后 registry 是生成物
    （目录 + 覆盖层派生），要手改请改 reasoning_overrides.json。
    """
    path = _reasoning_overrides_path()
    if path.exists():
        return _read_json(path, {})
    legacy = _read_json(_reasoning_registry_path(), {})
    if legacy:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(legacy, ensure_ascii=False, indent=1) + "\n")
            tmp.replace(path)
            _log(f"迁移 {len(legacy)} 条手工档位 -> {path.name}（registry 从此自动生成）")
        except Exception as e:
            _log(f"override migration failed: {e!r}")
    return legacy

def fetch_upstream_details(timeout=TIMEOUT):
    """拉 opencodex 上游的 context / 档位，24h 缓存，失败回退。返回 {slug: (context, levels)}"""
    try:
        if UPSTREAM_CACHE.exists():
            try:
                j = json.loads(UPSTREAM_CACHE.read_text())
                if time.time() - j.get("fetchedAt", 0) < UPSTREAM_TTL and isinstance(j.get("map"), dict):
                    return {k: (v[0], v[1]) for k, v in j["map"].items()}
            except Exception:
                pass
        req = urllib.request.Request(UPSTREAM_URL, headers={"User-Agent": "model-discovery/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
        m = {}
        for mod in data.get("models", []):
            slug = (mod.get("slug") or "").strip().lower()
            if not slug:
                continue
            ctx = mod.get("context_window") or mod.get("max_context_window") or 0
            levels = []
            for lv in mod.get("supported_reasoning_levels") or []:
                eff = lv.get("effort") if isinstance(lv, dict) else str(lv)
                if eff:
                    levels.append(eff)
            if ctx or levels:
                m[slug] = (int(ctx) if ctx else 0, levels)
            if not slug.endswith("-go") and slug + "-go" not in m and (ctx or levels):
                m[slug + "-go"] = (int(ctx) if ctx else 0, levels)
        if m:
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                UPSTREAM_CACHE.write_text(json.dumps({"fetchedAt": int(time.time()), "map": {k: [v[0], v[1]] for k, v in m.items()}}, ensure_ascii=False))
            except Exception:
                pass
            _log(f"upstream context {len(m)} entries")
            return m
    except Exception as e:
        _log(f"upstream fetch failed: {e!r}")
    try:
        j = json.loads(UPSTREAM_CACHE.read_text())
        mm = j.get("map") or {}
        return {k: (v[0], v[1]) for k, v in mm.items()}
    except Exception:
        return {}

def fetch_modelsdev(timeout=30):
    """拉 models.dev（OpenCode 官方同源），返回 {bare_id: (context, levels, modalities, name, provider)}。
    levels 已过滤 minimal（Codex 端下不了，见 skill §15）。"""
    try:
        if MODELSDEV_CACHE.exists():
            try:
                j = json.loads(MODELSDEV_CACHE.read_text())
                # 旧缓存只有 3 个字段（无 name/provider），缺字段时视为过期，重新拉
                if (time.time() - j.get("fetchedAt", 0) < MODELSDEV_TTL
                        and isinstance(j.get("map"), dict)
                        and all(len(v) >= 5 for v in j["map"].values())):
                    return {k: tuple(v) for k, v in j["map"].items()}
            except Exception:
                pass
        req = urllib.request.Request(MODELSDEV_URL, headers={"User-Agent": "model-discovery/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
        m = {}
        for prov in ("opencode-go", "opencode"):  # opencode-go 优先
            p = data.get(prov) or {}
            for mid, mod in (p.get("models") or {}).items():
                if mid in m:
                    continue
                ctx = ((mod.get("limit") or {}).get("context")) or 0
                levels = []
                for opt in mod.get("reasoning_options") or []:
                    if opt.get("type") == "effort":
                        levels = [v for v in (opt.get("values") or []) if v != "minimal"]
                        break
                if ctx or levels:
                    m[mid] = (int(ctx) if ctx else 0, levels, mod.get("modalities") or {},
                              mod.get("name") or mid, prov)
        if m:
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                MODELSDEV_CACHE.write_text(json.dumps(
                    {"fetchedAt": int(time.time()), "map": {k: list(v) for k, v in m.items()}},
                    ensure_ascii=False))
            except Exception:
                pass
        _log(f"models.dev {len(m)} entries")
        return m
    except Exception as e:
        _log(f"models.dev fetch failed: {e!r}")
        try:
            j = json.loads(MODELSDEV_CACHE.read_text())
            return {k: tuple(v) for k, v in (j.get("map") or {}).items()}
        except Exception:
            return {}

def fetch_zen_free_ids(timeout=TIMEOUT):
    """实时拉 Zen Free，动态识别（-free 后缀），失败回退缓存/硬编码名单"""
    try:
        req = urllib.request.Request(ZEN_MODELS_URL, headers={"Accept":"*/*","User-Agent":"model-discovery/1.0"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
        # 3 shapes
        raw_ids = []
        if isinstance(data, list):
            for v in data:
                if isinstance(v, str): raw_ids.append(v)
                elif isinstance(v, dict) and isinstance(v.get("id"), str): raw_ids.append(v["id"])
        elif isinstance(data, dict):
            d = data.get("data")
            if isinstance(d, list):
                for v in d:
                    if isinstance(v, str): raw_ids.append(v)
                    elif isinstance(v, dict) and isinstance(v.get("id"), str): raw_ids.append(v["id"])
        raw_ids = [x.strip().lower() for x in raw_ids if x]
        # 动态识别：-free 后缀 + 历史特例，排除名单兜底（不再硬编码 7 个）
        ids = [i for i in raw_ids if (i.endswith("-free") or i in ZEN_FREE_EXTRA_IDS) and i not in ZEN_FREE_EXCLUDE]
        # 去重保序
        ids = list(dict.fromkeys(ids))
        if len(ids) >= 1:
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                qc={"ids":ids,"fetchedAt":int(time.time())}
                ZEN_CACHE_FILE.write_text(json.dumps(qc, ensure_ascii=False))
            except Exception:
                pass
            _log(f"zen free live {len(ids)} ids: {','.join(ids)}")
            return ids
    except Exception as e:
        _log(f"zen fetch failed: {e!r}")
    # fallback cache
    try:
        qc=json.loads(ZEN_CACHE_FILE.read_text())
        ids=qc.get("ids") or []
        _log(f"zen cache -> {len(ids)} ids")
        return ids if ids else ZEN_FREE_IDS
    except Exception:
        pass
    return ZEN_FREE_IDS

def find_template(models, remote_id):
    # pick best template by prefix
    slug_map = {m["slug"]: m for m in models}
    def get(slug):
        return slug_map.get(slug)
    if remote_id.startswith("deepseek-"):
        return get("deepseek-v4-flash-go") or get("deepseek-v4-pro-go") or models[0]
    if remote_id.startswith("gpt-"):
        return get("gpt-5.6-luna-go") or get("deepseek-v4-flash-go") or models[0]
    if remote_id.startswith("muse-"):
        return get("muse-spark-1.2-contributor-go") or models[0]
    if remote_id.startswith("mimo-"):
        return get("mimo-v2.5-go") or get("mimo-v2.5-pro-go") or models[0]
    if remote_id.startswith("subq-"):
        return get("subq-savant-1.4-free-go") or get("mimo-v2.5-go") or models[0]
    if remote_id.startswith("glm-"):
        return get("glm-5-go") or get("glm-5.3-go") or models[0]
    if remote_id.startswith("hy3"):
        # hy3 native responses
        return get("glm-5-go") or models[0]
    if remote_id.startswith("hy4"):
        return get("hy4-preview-go") or get("mimo-v2.5-go") or models[0]
    # generic chat-adapted fallback: use mimo template (supports tool call, image, no search)
    return get("mimo-v2.5-go") or get("glm-5-go") or models[0]

def _display_base_from_official(official_name, remote_id):
    """models.dev 官方 name -> 基名；拿不到（或只是 id 本身）返回 None。

    2026-09-11 加：显示名以官方 name 为权威。此前完全由 id 拼（id.replace("-", " ").title()），
    于是 deepseek-v4.1-flash 变成 "Deepseek-V4.1-Flash"、minimax 变成 "Minimax"，
    跟 OpenCode 客户端/新机器上看到的 "DeepSeek V4.1 Flash" 对不上。
    """
    if not isinstance(official_name, str):
        return None
    base = official_name.strip()
    # 官方给 deepseek-v4-pro 挂过 "(New)" 水印，展示层不需要
    base = re.sub(r"\s*\((?:new|beta|preview)\)\s*$", "", base, flags=re.IGNORECASE).strip()
    # 只挡掉「官方名就是 id 本身」的情况；大小写/连字符差异（Minimax-M3 -> MiniMax-M3）要保留
    if not base or base == str(remote_id):
        return None
    return base

def _gpt_safe(name):
    """Codex 桌面端的选择器会把开头的 "GPT-" 吃掉（并把剩下的连字符拍成空格）：
    models.json 里写 "GPT-6-Luna (Go)"，列表里显示成 "6 Luna (Go)"。

    2026-09-22 第一次遇到（5.6）时是给那一个模型加 override；2026-09-24 6 Luna 又犯了一次
    （用户第二次问"GPT 去哪了"）。所以改成**规则**：任何以 `GPT-` 开头的显示名一律换成
    "GPT " + 去连字符 的写法（和官方文档 "GPT 6 Luna" 一致），以后新增 GPT 模型不会再犯。
    """
    if isinstance(name, str) and name.startswith("GPT-"):
        return "GPT " + name[4:].replace("-", " ")
    return name


def _display_name_base(remote_id, suffix, official_name=None):
    # suffix = "Go" or "Zen"
    # 优先级：手工 override > models.dev 官方 name > 由 id 拼（老逻辑，兜底）
    # Zen: keep spaces e.g. "Muse Spark 1.2 Free (Zen)" to match screenshot
    # Go: keep hyphens for version e.g. "MiMo-V2.5 (Go)"
    if remote_id in DISPLAY_NAME_OVERRIDES:
        return f"{DISPLAY_NAME_OVERRIDES[remote_id]} ({suffix})"
    official = _display_base_from_official(official_name, remote_id)
    if official:
        if suffix != "Go":
            return f"{official} ({suffix})"
        if remote_id in SPACE_DISPLAY_IDS:
            return f"{official} ({suffix})"
        # 官方名照抄词序/大小写，只把空格换成连字符对齐 Go 组习惯；Muse 保留空格
        base = official.replace(" ", "-")
        base = base.replace("Muse-Spark", "Muse Spark").replace("Gpt-", "GPT-").replace("Glm-", "GLM-")
        return f"{base} ({suffix})"
    if suffix == "Go" and remote_id in SPACE_DISPLAY_FALLBACK:
        return f"{SPACE_DISPLAY_FALLBACK[remote_id]} ({suffix})"
    if suffix == "Zen":
        if remote_id == "big-pickle":
            base = "Big Pickle Free"
        elif remote_id == "muse-spark-1.2-contributor-free":
            base = "Muse Spark 1.2 Free"
        elif remote_id.endswith("-free"):
            base_raw = remote_id[:-5]
            base = base_raw.replace("-", " ").title()
            base = base.replace("Gpt ", "GPT ").replace("Muse ", "Muse ").replace("Mimo ", "MiMo ").replace("Glm ", "GLM ").replace("Nemotron ", "Nemotron ").replace("Deepseek ", "DeepSeek ")
            base = base + " Free"
        else:
            base = remote_id.replace("-", " ").title()
            base = base.replace("Gpt ", "GPT ").replace("Muse ", "Muse ").replace("Mimo ", "MiMo ").replace("Glm ", "GLM ")
        return f"{base} ({suffix})"
    else:
        if remote_id == "big-pickle":
            base = "Big Pickle Free"
        elif remote_id.endswith("-free"):
            base_raw = remote_id[:-5]
            base = base_raw.replace("-", " ").title().replace(" ", "-")
            base = base.replace("Gpt-", "GPT-").replace("Muse-", "Muse ").replace("Mimo-", "MiMo-").replace("Glm-", "GLM-").replace("Nemotron-", "Nemotron ").replace("Deepseek-", "DeepSeek-")
            base = base + " Free"
        else:
            base = remote_id.replace("-", " ").title().replace(" ", "-")
            base = base.replace("Gpt-", "GPT-").replace("Muse-", "Muse ").replace("Mimo-", "MiMo-").replace("Glm-", "GLM-")
        return f"{base} ({suffix})"


def _display_name_for(remote_id, suffix, official_name=None):
    """对外入口：基名 + GPT 前缀安全化（5.6/6 Luna 的教训写死在 _gpt_safe 里）。"""
    return _gpt_safe(_display_name_base(remote_id, suffix, official_name))


def build_entry(template, remote_id, priority, upstream_map=None, modelsdev_map=None, is_zen=None):
    e = copy.deepcopy(template)
    if is_zen is None:
        # 兼容旧调用：启发式判断（sync 主流程现在显式传 is_zen）
        is_zen = remote_id in ZEN_FREE_IDS or remote_id.endswith("-free") and remote_id in ZEN_FREE_IDS or remote_id == "big-pickle"
    suffix = "Zen" if is_zen else "Go"
    slug_suffix = "-zen" if is_zen else "-go"
    slug = remote_id + slug_suffix
    upstream_map = upstream_map or {}
    modelsdev_map = modelsdev_map or {}
    lookup = remote_id
    if is_zen and remote_id.endswith("-free"):
        lookup = remote_id[:-5]
    if lookup == "big-pickle":
        lookup = "big-pickle"
    md = modelsdev_map.get(remote_id) or modelsdev_map.get(lookup)
    e["slug"] = slug
    for field, value in MODEL_FIELD_OVERRIDES.get(remote_id, {}).items():
        e[field] = value
    # 官方 name 只在按真 id 命中时采信（避免拿非 free 条目的名字去命名 free 模型）
    e["display_name"] = _display_name_for(remote_id, suffix, (md[3] if (md and len(md) > 3 and remote_id in modelsdev_map) else None))
    e["description"] = _describe_entry(e)   # 2026-10-14：改中文一行（旧的英文样板见 _describe_entry 注释）
    e["priority"] = priority
    e["visibility"] = "list"
    if not is_zen and remote_id.startswith(("deepseek-", "gpt-5.6-luna", "muse-spark")):
        e["supports_search_tool"] = True
        if "web_search_tool_type" not in e:
            e["web_search_tool_type"] = "text"
    else:
        e["supports_search_tool"] = False
        e.pop("web_search_tool_type", None)
    # 上下文与档位：本地 registry 手工实测 > models.dev（OpenCode 官方同源）> opencodex 上游 > 模板现值
    # （md 已在函数开头解析，显示名与档位共用同一次查询）
    up_ctx, up_levels = 0, None
    for key in (remote_id, lookup, slug, remote_id + "-go", lookup + "-go"):
        if key in upstream_map:
            up_ctx, up_levels = upstream_map[key]
            break
    # context：手工覆盖 > models.dev > opencodex
    ctx_final = CONTEXT_OVERRIDES.get(lookup) or (md[0] if md else 0) or up_ctx
    if ctx_final and ctx_final > 0:
        e["context_window"] = ctx_final
        e["max_context_window"] = ctx_final
        e["effective_context_window_percent"] = e.get("effective_context_window_percent", 95)
    # modalities：models.dev 为准，但必须过 Codex 白名单（video/pdf 会炸整个 models.json）
    san = INPUT_MODALITY_OVERRIDES.get(remote_id) or INPUT_MODALITY_OVERRIDES.get(lookup)
    if san is None:
        san = _sanitize_modalities(md[2]) if md else None
    if san:
        e["input_modalities"] = san
    reg = load_reasoning_overrides()
    levels = reg.get(remote_id) or reg.get(lookup)
    if levels is None:
        md_levels = md[1] if md else None
        levels = md_levels or up_levels
    if levels is None:
        levels = GENERIC_REASONING
    descs = {
        "low": "Fast responses with lighter reasoning",
        "medium": "Balanced reasoning for everyday tasks",
        "high": "Extra high reasoning depth for complex problems",
        "xhigh": "Extended reasoning depth for harder tasks",
        "max": "Maximum reasoning depth for the hardest problems",
        "none": "No reasoning",
        "ultra": "Maximum reasoning with automatic task delegation",
    }
    e["supported_reasoning_levels"] = [{"effort": lv, "description": descs.get(lv, lv)} for lv in levels]
    e["default_reasoning_level"] = (
        DEFAULT_REASONING_OVERRIDES.get(remote_id)
        or DEFAULT_REASONING_OVERRIDES.get(lookup)
        or (levels[0] if levels else "high")
    )
    e["supported_in_api"] = True
    return e

def sync(force=False, dry_run=False):
    global LAST_REMOTE_CATALOG
    # Membership authority: structured `/zen/go/v1/models`.
    # Quota page: quotas/notes and a conservative first-install fallback only.
    qids = fetch_quota_ids()
    quota_fetch_valid = bool(qids) and LAST_QUOTA_FETCH_VALID
    if quota_fetch_valid:
        _log(f"quota page {len(qids)} ids (metadata/fallback only)")

    LAST_REMOTE_CATALOG = []
    try:
        rids = fetch_remote_ids()
    except Exception as e:
        _log(f"remote catalog fetch failed: {e!r}")
        rids = None
    remote_membership = bool(rids)
    membership_prunable = remote_membership
    if remote_membership:
        ids = _group_ids_by_family(rids)
        save_cache(ids, LAST_REMOTE_CATALOG)
        _log(f"catalog source /zen/go/v1/models {len(ids)} chat ids")
    elif qids:
        # A quota-only fallback is good enough to bootstrap, but cannot prune:
        # the structured endpoint failure must never delete the last-good list.
        ids = _group_ids_by_family(qids)
        _log(f"catalog fallback quota page {len(ids)} ids (prune disabled)")
    else:
        # No membership source at all: use the last successful quota cache and
        # keep the current catalog untouched.
        try:
            qc = json.loads(QUOTA_CACHE_FILE.read_text())
            ids = qc.get("ids") or []
            age = int(time.time() - qc.get("fetchedAt", 0))
            if ids and len(ids) >= 10:
                ids = _group_ids_by_family(ids)
                _log(f"quota fetch failed, use last quota cache {len(ids)} ids age {age}s (新模型等下次成功再进)")
                membership_prunable = False
            else:
                _log("quota fetch failed and quota cache invalid, skip sync (不回退到31野名单)")
                return 0
        except Exception as e:
            _log(f"quota fetch failed and no quota cache ({e!r}), skip sync (不回退到31)")
            return 0

    # also fetch Zen Free 7
    try:
        prev_zen = json.loads(ZEN_CACHE_FILE.read_text()).get("ids") or []
    except Exception:
        prev_zen = []
    zen_ids = fetch_zen_free_ids() if INCLUDE_ZEN else []
    zen_ids = _group_ids_by_family(zen_ids)
    if not INCLUDE_ZEN:
        _log("Zen 模型：按设置跳过（含免费 Zen），并从 models.json 里剪掉已有条目")
    gone_zen = [i for i in prev_zen if i not in set(zen_ids)]
    if gone_zen:
        _log(f"zen ids {len(prev_zen)} -> {len(zen_ids)}，减少 {gone_zen}（若上游只是抽风，下轮会自动回来）")
    zen_slugs = {i + "-zen" if i != "big-pickle" else "big-pickle-zen" for i in zen_ids}
    # treat Zen ids for template lookup (map to same)
    j = load_models_json()
    catalog_recovered = j.pop("_catalog_recovered", [])
    models = j.get("models", [])
    configured_default = load_configured_default_model()
    default_order_changed = bool(
        configured_default
        and models
        and models[0].get("slug") != configured_default
        and any(m.get("slug") == configured_default for m in models)
    )
    renamed_models, removed_duplicates = migrate_renamed_go_models(models)
    if renamed_models:
        _log(f"catalog rename {renamed_models}")
    if removed_duplicates:
        _log(f"catalog remove duplicate old ids {removed_duplicates}")
    existing_slugs = {m["slug"] for m in models}
    existing_go_count = sum(1 for s in existing_slugs if isinstance(s, str) and s.endswith("-go"))
    if (membership_prunable and existing_go_count >= 10
            and len(ids) < max(10, existing_go_count // 2)):
        _log(f"suspicious remote shrink {existing_go_count} -> {len(ids)}; prune disabled")
        membership_prunable = False
        if qids:
            ids = list(qids)
            _log(f"catalog fallback quota page {len(ids)} ids after suspicious remote shrink")
        else:
            ids = []
    max_prio = max((m.get("priority", 0) for m in models), default=0)

    upstream_map = fetch_upstream_details()
    modelsdev_map = remote_metadata_map(fetch_modelsdev(), LAST_REMOTE_CATALOG)
    # Membership comes from the endpoint (or documented quota fallback above).
    to_add = []
    for rid in ids:
        slug = rid + "-go"
        if slug in existing_slugs:
            continue
        tmpl = find_template(models, rid)
        if not tmpl:
            _log(f"no template for {rid}, skip")
            continue
        entry = build_entry(tmpl, rid, max_prio + len(to_add) + 1, upstream_map=upstream_map, modelsdev_map=modelsdev_map, is_zen=False)
        to_add.append(entry)
    # add Zen Free
    for rid in zen_ids:
        slug = rid + "-zen" if rid != "big-pickle" else "big-pickle-zen"
        if slug in existing_slugs or slug in {e["slug"] for e in to_add}:
            continue
        tmpl = find_template(models, rid)
        if not tmpl:
            _log(f"no template for zen {rid}, skip")
            continue
        entry = build_entry(tmpl, rid, max_prio + len(to_add) + 1, upstream_map=upstream_map, modelsdev_map=modelsdev_map, is_zen=True)
        to_add.append(entry)

    # Prune only from a valid structured endpoint observation. Quota-table
    # membership is no longer authoritative and may lag behind the API.
    active_bare = set(ids)
    zen_bare = set(zen_ids)
    pending = _load_prune_pending()
    for gone_slug in removed_duplicates:
        if gone_slug.endswith("-go"):
            pending.pop(gone_slug[:-3], None)
    now = int(time.time())
    to_keep = []
    pruned = []
    graced = []
    for m in models:
        slug = m.get("slug","")
        if slug.endswith("-zen"):
            bare = slug[:-4]
            if INCLUDE_ZEN and bare in zen_bare:
                to_keep.append(m)
            else:
                pruned.append(slug)
            continue
        if not slug.endswith("-go"):
            to_keep.append(m)
            continue
        bare = slug[:-3]
        if bare in active_bare:
            pending.pop(bare, None)
            to_keep.append(m)
        elif not membership_prunable:
            to_keep.append(m)
        else:
            # Same 12-hour protection as before, now keyed to the actual model
            # API rather than an HTML quota page.
            first = pending.get(bare)
            if first is None or now - int(first) < PRUNE_GRACE_SECONDS:
                if first is None:
                    pending[bare] = now
                graced.append(slug)
                to_keep.append(m)
            else:
                pruned.append(slug)
                pending.pop(bare, None)
    if graced:
        _log(f"catalog observe（API 未列出，未满 {PRUNE_GRACE_SECONDS // 3600}h）: {graced}")
    if pruned:
        _log(f"catalog remove（API 连续缺席满 {PRUNE_GRACE_SECONDS // 3600}h）: {pruned}")
    if not dry_run:
        _save_prune_pending(pending)

    # 存量模型的上下文/档位自动同步（registry 手工实测 > models.dev > opencodex；ultra 等无需发版）
    if modelsdev_map or upstream_map:
        _reg = load_reasoning_overrides()
        updated = 0
        for m in to_keep:
            slug = m.get("slug", "")
            bare = slug[:-3] if slug.endswith("-go") else (slug[:-4] if slug.endswith("-zen") else slug)
            lookup = bare[:-5] if bare.endswith("-free") else bare
            field_override = MODEL_FIELD_OVERRIDES.get(bare) or MODEL_FIELD_OVERRIDES.get(lookup)
            if field_override:
                for field, value in field_override.items():
                    if m.get(field) != value:
                        m[field] = value
                        updated += 1
            md = modelsdev_map.get(bare) or modelsdev_map.get(lookup)
            up = None
            for key in (slug, bare, lookup, bare + "-go", lookup + "-go"):
                if key in upstream_map:
                    up = upstream_map[key]
                    break
            # context：手工覆盖 > models.dev > opencodex
            ctx = CONTEXT_OVERRIDES.get(lookup) or (md[0] if md else 0) or (up[0] if up else 0)
            if ctx and m.get("context_window") != ctx:
                m["context_window"] = ctx
                m["max_context_window"] = ctx
                updated += 1
            # modalities：models.dev 为准，过 Codex 白名单（video/pdf 会炸整个 models.json）
            san = INPUT_MODALITY_OVERRIDES.get(bare) or INPUT_MODALITY_OVERRIDES.get(lookup)
            if san is None:
                san = _sanitize_modalities(md[2]) if md else None
            if san and m.get("input_modalities") != san:
                m["input_modalities"] = san
                updated += 1
            # 显示名：models.dev 官方 name 为准（手工 override 除外），改名无需发版
            disp_suffix = "Zen" if slug.endswith("-zen") else ("Go" if slug.endswith("-go") else None)
            md_exact = modelsdev_map.get(bare)
            if disp_suffix and md_exact and len(md_exact) > 3:
                want_name = _display_name_for(bare, disp_suffix, md_exact[3])
                if want_name and m.get("display_name") != want_name:
                    _log(f"显示名 {slug}: {m.get('display_name')!r} -> {want_name!r} (models.dev)")
                    m["display_name"] = want_name
                    updated += 1
            # 档位：覆盖层（手工实测）> models.dev > opencodex。
            # 2026-09-17 修：以前只在「目录里没有覆盖层条目」时才动档位，导致
            # 老机器上目录里的陈旧档位永远修不回来（覆盖层反而被目录覆盖——
            # registry 是按目录生成的，实测见假 HOME 回归：glm-5.3-go 卡在 ['medium']）。
            # 现在覆盖层说了算，目录跟它不一致就纠回来。
            levels, manual_levels = _effective_levels(bare, lookup, md, up, _reg)
            if levels and [lv.get("effort") for lv in m.get("supported_reasoning_levels", [])] != levels:
                descs = {
                    "low": "Fast responses with lighter reasoning",
                    "medium": "Balanced reasoning for everyday tasks",
                    "high": "Extra high reasoning depth for complex problems",
                    "xhigh": "Extended reasoning depth for harder tasks",
                    "max": "Maximum reasoning depth for the hardest problems",
                    "none": "No reasoning",
                    "ultra": "Maximum reasoning with automatic task delegation",
                }
                if manual_levels:
                    _log(f"档位 {slug}: {[lv.get('effort') for lv in m.get('supported_reasoning_levels', [])]}"
                         f" -> {levels} (覆盖层纠回)")
                m["supported_reasoning_levels"] = [{"effort": lv, "description": descs.get(lv, lv)} for lv in levels]
                updated += 1
            wanted_default = (
                DEFAULT_REASONING_OVERRIDES.get(bare)
                or DEFAULT_REASONING_OVERRIDES.get(lookup)
                or (levels[0] if levels else m.get("default_reasoning_level", "high"))
            )
            if wanted_default and m.get("default_reasoning_level") != wanted_default:
                m["default_reasoning_level"] = wanted_default
                updated += 1
        if updated:
            _log(f"auto context/reasoning updated {updated} fields (models.dev/registry)")

    # 悬停提示统一（2026-10-14 修）：以前只有「本轮新建的模型」走 _describe_entry，
    # 存量条目一直留着旧的英文样板（选择器里两种风格混着，用户看到一串无意义的
    # "auto-discovered …"）。现在每轮把目录里所有条目都归一化一遍，顺便修掉历史上
    # 被截断的残字；归一化也要算作「有变化」，否则下面会提前 return 不写盘。
    desc_norm = normalize_descriptions(to_keep + to_add)
    if desc_norm:
        _log(f"description normalized for {desc_norm} models（悬停提示统一为中文一行）")

    # 三层档位一致：目录 -> 代理档位表 + 桌面端档位白名单（2026-09-10 加）
    # 放在刷新之后：即使模型没增删、只有档位变化，这两层也会跟着同步。
    sync_derived(to_keep + to_add, dry_run=dry_run, metadata_map=modelsdev_map)

    final_models = to_keep + to_add
    # Re-assign priorities 1..N in the desired family-grouped order. Do this
    # before the early-return check so a pure reorder is actually persisted.
    quota_order = {rid: i for i, rid in enumerate(ids)}
    zen_order = {rid: 100 + i for i, rid in enumerate(zen_ids)}
    def prio_key(m):
        slug = m.get("slug", "")
        if slug.endswith("-zen"):
            bare = slug[:-4]
            return (zen_order.get(bare, 999), m.get("priority", 999))
        bare = slug[:-3] if slug.endswith("-go") else slug
        return (quota_order.get(bare, 999), m.get("priority", 999))

    ordered_models = sorted(final_models, key=prio_key)
    if configured_default:
        default_index = next(
            (i for i, m in enumerate(ordered_models) if m.get("slug") == configured_default),
            None,
        )
        if default_index is not None and default_index > 0:
            default_entry = ordered_models.pop(default_index)
            ordered_models.insert(0, default_entry)
            _log(f"catalog default {configured_default} moved to first priority")
    original_order = [m.get("slug") for m in models]
    desired_order = [m.get("slug") for m in ordered_models]
    order_changed = original_order != desired_order
    if order_changed and not to_add and not pruned:
        _log("catalog family order changed; rewriting priorities")

    if not dry_run and ordered_models:
        # A valid structured endpoint is authoritative. Failed/fallback fetches
        # must never shrink the baseline; a valid endpoint may, even when every
        # newly absent row is still inside the 12-hour grace window.
        _save_catalog_baseline(ordered_models, allow_shrink=membership_prunable)

    if not to_add and not pruned:
        # 即使无增删，也可能有上下文/档位更新或悬停提示归一化
        changed_fields = (
            (locals().get("updated", 0) or 0)
            + len(renamed_models)
            + len(removed_duplicates)
            + int(default_order_changed)
            + int(order_changed)
        )
        if changed_fields == 0 and desc_norm == 0 and not catalog_recovered:
            _log("no new models to add and no prune")
            return 0

    if to_add:
        _log(f"catalog add {len(to_add)} model(s):")
        for e in to_add:
            _log(f"  + {e['slug']} (priority {e['priority']}) vis={e['visibility']}")

    if dry_run:
        _log(f"dry-run, would prune {len(pruned)} and add {len(to_add)}, not writing")
        return len(to_add)

    # backup
    bak = CODEX_HOME / f"models.json.bak.{time.strftime('%Y%m%d%H%M%S')}"
    if MODELS_JSON.exists():
        bak.write_bytes(MODELS_JSON.read_bytes())
        _log(f"backup -> {bak}")

    j["models"] = ordered_models
    # re-number priorities sequentially
    for i,m in enumerate(j["models"], start=1):
        m["priority"]=i
        bare_go = m["slug"][:-3] if m["slug"].endswith("-go") else None
        bare_zen = m["slug"][:-4] if m["slug"].endswith("-zen") else None
        if bare_go and bare_go in active_bare:
            m["visibility"]="list"
        if bare_zen and bare_zen in zen_bare:
            m["visibility"]="list"
    _atomic_write_text(MODELS_JSON, json.dumps(j, ensure_ascii=False, indent=2) + "\n")
    _log(f"wrote {MODELS_JSON} ({len(j['models'])} total) pruned {len(pruned)} added {len(to_add)}")
    return len(to_add)

# ---------------------------------------------------------------------------
# 三层档位一致（2026-09-10）
#   目录层 models.json                                  <- models.dev / 覆盖层（上面主流程）
#   代理层 reasoning_registry.json                       <- 由目录生成（relay 读它 clamp）
#   桌面层 config.toml [desktop] enabled-reasoning-efforts <- 由目录生成（决定滑杆显示几档）
# 以前三层各写各的：目录声明 3 档、滑杆只显示 2 档、发出去还可能被压成第 2 档。
# ---------------------------------------------------------------------------

def _bare_id(slug):
    """slug 去掉 -go / -zen 后缀 = 发给网关的真实模型 id。"""
    if slug.endswith("-go"):
        return slug[:-3]
    if slug.endswith("-zen"):
        return slug[:-4]
    return slug

def _levels_of(m):
    return [lv.get("effort") for lv in (m.get("supported_reasoning_levels") or [])
            if isinstance(lv, dict) and lv.get("effort")]

def _toml_section_span(lines, section):
    """返回 [section] 段的行号范围 (start, end)；end = 下一段起始行或文件末尾。"""
    start = None
    for i, ln in enumerate(lines):
        if ln.strip() == f"[{section}]":
            start = i
            break
    if start is None:
        return None
    for j in range(start + 1, len(lines)):
        s = lines[j].strip()
        if s.startswith("[") and s.endswith("]"):
            return (start, j)
    return (start, len(lines))

def write_reasoning_registry(models, dry_run=False):
    """把目录里的档位表落成代理读的 reasoning_registry.json（生成物）。

    目录优先；旧文件里有、目录里已经没有的条目保留（不删数据，避免误伤隐藏模型）。
    """
    path = _reasoning_registry_path()
    old = _read_json(path, {})
    fresh = {}
    for m in models:
        slug = str(m.get("slug", ""))
        lv = _levels_of(m)
        if slug and lv:
            fresh[_bare_id(slug)] = lv
    merged = {k: v for k, v in old.items() if k not in fresh}
    merged.update(fresh)
    if merged == old:
        return 0
    if dry_run:
        _log(f"[dry-run] reasoning_registry.json: 目录档位 {len(fresh)} 条，"
             f"覆盖历史 {len(set(fresh) & set(old))} 条，新增 {len(set(fresh) - set(old))} 条")
        return len(fresh)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(path, json.dumps(merged, ensure_ascii=False, indent=1) + "\n")
        _log(f"reasoning_registry.json <- 目录生成 {len(fresh)} 条"
             f"（保留历史 {len(merged) - len(fresh)} 条）")
    except Exception as e:
        _log(f"reasoning_registry 写失败: {e!r}")
        return 0
    return len(fresh)

def _effective_whitelist(models):
    """桌面端应放开的档位：app 默认档 + 目录里出现过的全部档位（含 max）。"""
    union = set(APP_DEFAULT_EFFORTS)
    for m in models:
        union |= set(_levels_of(m))
    union.add("persistent")
    return [e for e in EFFORT_ORDER if e in union]

def _configured_whitelist():
    """读 config.toml [desktop] 里的白名单；没写或读不到返回 None（= 走 app 默认）。"""
    cfg = CODEX_HOME / "config.toml"
    try:
        if not cfg.exists():
            return None
        lines = cfg.read_text().splitlines()
    except Exception:
        return None
    span = _toml_section_span(lines, "desktop")
    if not span:
        return None
    start, end = span
    for i in range(start + 1, end):
        mm = re.match(r"\s*" + re.escape(DESKTOP_WHITELIST_KEY) + r"\s*=\s*(.+)$", lines[i])
        if mm:
            try:
                v = json.loads(mm.group(1).strip())
                return v if isinstance(v, list) else None
            except Exception:
                return None
    return None

def sync_desktop_whitelist(models, dry_run=False):
    """把白名单写进 config.toml [desktop]，让滑杆不再被默认值截掉 max 档。"""
    want = _effective_whitelist(models)
    cfg = CODEX_HOME / "config.toml"
    if not cfg.exists():
        _log("config.toml 不存在，跳过桌面档位白名单同步")
        return False
    try:
        text = cfg.read_text()
    except Exception as e:
        _log(f"config.toml 读取失败: {e!r}")
        return False
    lines = text.splitlines()
    span = _toml_section_span(lines, "desktop")
    if not span:
        _log("config.toml 没有 [desktop] 段，跳过桌面档位白名单同步")
        return False
    start, end = span
    newline = f"{DESKTOP_WHITELIST_KEY} = {json.dumps(want)}"
    target = None
    for i in range(start + 1, end):
        if re.match(r"\s*" + re.escape(DESKTOP_WHITELIST_KEY) + r"\s*=", lines[i]):
            target = i
            break
    if target is not None:
        if lines[target].strip() == newline:
            return False
        lines[target] = newline
    else:
        lines.insert(end, newline)
    out = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    if dry_run:
        _log(f"[dry-run] config.toml [desktop] {newline}")
        return True
    try:
        bak = cfg.parent / f"config.toml.bak.{time.strftime('%Y%m%d%H%M%S')}"
        bak.write_text(text)
        _atomic_write_text(cfg, out)
    except Exception as e:
        _log(f"config.toml 写入失败: {e!r}")
        return False
    _log(f"config.toml [desktop] {newline}（备份 {bak.name}）")
    return True

def validate_catalog(models, modelsdev_map=None):
    """一致性自检：网关 id 对不对、档位声明有没有、桌面白名单够不够。返回问题列表。"""
    issues = []
    md = modelsdev_map if modelsdev_map is not None else (fetch_modelsdev() or {})
    overrides = load_reasoning_overrides()
    for m in models:
        slug = str(m.get("slug", ""))
        if not slug:
            continue
        bare = _bare_id(slug)
        lv = _levels_of(m)
        info = md.get(bare)
        want_prov = "opencode" if slug.endswith("-zen") else "opencode-go"
        if info is None:
            issues.append(f"{slug}: 网关 id {bare!r} 在 models.dev 查不到，很可能 401 Model not supported")
        elif len(info) > 4 and info[4] != want_prov:
            issues.append(f"{slug}: id {bare!r} 在 {info[4]} 里，但这是 {want_prov} 的模型")
        if not lv:
            issues.append(f"{slug}: 没声明任何档位")
        unknown = [x for x in lv if x not in EFFORT_ORDER]
        if unknown:
            issues.append(f"{slug}: 档位 {unknown} 不在 Codex 有效档位表里")
        ov = overrides.get(bare)
        if ov and list(ov) != list(lv):
            # 2026-09-17：覆盖层是手工实测真源，目录跟它不一致时同步会纠目录（以前写反了）
            issues.append(f"{slug}: 覆盖层 {list(ov)} 与目录 {lv} 不一致（覆盖层优先，同步会纠正目录）")
    need = set()
    for m in models:
        need |= set(_levels_of(m))
    have = set(_configured_whitelist() or APP_DEFAULT_EFFORTS)
    missing = [e for e in EFFORT_ORDER if e in need and e not in have]
    if missing:
        issues.append(f"桌面白名单缺 {missing}：这些档位不会出现在滑杆上")
    return issues

def sync_derived(models, dry_run=False, metadata_map=None):
    """目录 -> 代理档位表 + 桌面白名单，并打印一致性自检。"""
    write_reasoning_registry(models, dry_run=dry_run)
    sync_desktop_whitelist(models, dry_run=dry_run)
    issues = validate_catalog(models, modelsdev_map=metadata_map)
    for it in issues:
        _log(f"[一致性] {it}")
    if not issues:
        _log("[一致性] 目录 / 代理 / 桌面三层档位一致")
    return issues

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sync", action="store_true", help="fetch and merge")
    ap.add_argument("--force", action="store_true", help="ignore TTL")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true", help="print remote ids and exit")
    ap.add_argument("--sync-derived", action="store_true",
                    help="only regenerate reasoning_registry.json + config.toml whitelist from models.json")
    args = ap.parse_args()
    if args.list:
        ids = fetch_remote_ids() or load_cache() or {"ids": FALLBACK_IDS}
        if isinstance(ids, dict):
            ids = ids["ids"]
        for i in ids:
            print(i)
        return
    if args.sync or args.dry_run:
        sync(force=args.force, dry_run=args.dry_run)
        return
    if args.sync_derived:
        j = load_models_json()
        issues = sync_derived(j.get("models", []), dry_run=args.dry_run)
        sys.exit(1 if issues else 0)
    ap.print_help()

if __name__ == "__main__":
    main()
