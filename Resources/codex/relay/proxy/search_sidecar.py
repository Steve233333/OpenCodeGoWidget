"""联网旁路：合成 web_search、shell 网络调用的 sidecar。"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib   # 2026-09-23 Phase 3：原单体文件漏了这行（被 except: pass 吞成静默失败）
import re
import time
import urllib.error
import urllib.request
import uuid

from .config import (
    _log,
)
from .policy import has_native_search


EXA_MCP_URL = "https://mcp.exa.ai/mcp"
PARALLEL_MCP_URL = "https://search.parallel.ai/mcp"
MCP_SEARCH_TIMEOUT = 5

_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_SYSTEM_OPENER = urllib.request.build_opener()

_ANTHROPIC_FUNCTION_BLOCK_RE = re.compile(
    r"<anthropic:function_calls\b[^>]*>.*?(?:</anthropic:function_calls>|$)",
    re.IGNORECASE | re.DOTALL,
)
_GENERIC_FUNCTION_BLOCK_RE = re.compile(
    r"<function_calls\b[^>]*>.*?(?:</function_calls>|$)",
    re.IGNORECASE | re.DOTALL,
)
_XML_TOOL_TAG_RE = re.compile(
    r"</?(?:anthropic:)?(?:function_calls|invoke|parameter)\b[^>]*>",
    re.IGNORECASE,
)
_WEB_SEARCH_MARKER_RE = re.compile(
    r"^\s*\[web_search_call\]\s*.*$",
    re.IGNORECASE | re.MULTILINE,
)
_SEARCH_REFUSAL_MARKERS = (
    "无法进行实时网络搜索",
    "无法进行联网搜索",
    "无法联网",
    "不能为你抓取",
    "不能联网",
    "没有联网",
    "i cannot search",
    "i can't search",
    "unable to search",
    "cannot browse",
    "can't browse",
    "do not have access to the internet",
    "don't have access to the internet",
)


def synthetic_web_search_tool():
    """合成 web_search 工具定义（Responses 格式）。

    唯一一份：边车注入（_inject_synthetic_web_search）与跨模型历史翻译
    （bridges_chat / bridges_messages）都用它，避免两处定义漂移。
    """
    return {
        "type": "function",
        "name": "web_search",
        "description": "Search the web for current information. Use this for news, weather, hot topics, or any question requiring recent/realtime data. Always prefer this over shell/Browser for web content.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query, e.g. 'today news' or 'weather Shanghai'"},
                "count": {"type": "integer", "description": "Number of results (1-10)", "minimum": 1, "maximum": 10}
            },
            "required": ["query"],
            "additionalProperties": False
        }
    }


def _parse_mcp_search_response(raw):
    """Extract the text block from an MCP JSON-RPC response (JSON or SSE)."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw:
        return None

    def text_from_obj(obj):
        if not isinstance(obj, dict):
            return None
        content = (obj.get("result") or {}).get("content") or []
        texts = [
            item.get("text")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip()
        ]
        return "\n".join(texts) if texts else None

    if raw.startswith("{"):
        try:
            direct = text_from_obj(json.loads(raw))
            if direct:
                return direct
        except Exception:
            pass
    for line in raw.splitlines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            parsed = text_from_obj(json.loads(data))
            if parsed:
                return parsed
        except Exception:
            continue
    return None


def _clean_search_result(text):
    """Remove third-party tool-call markup from a search result before replay."""
    if not isinstance(text, str):
        return ""
    cleaned = _ANTHROPIC_FUNCTION_BLOCK_RE.sub("", text)
    cleaned = _GENERIC_FUNCTION_BLOCK_RE.sub("", cleaned)
    cleaned = _XML_TOOL_TAG_RE.sub("", cleaned)
    cleaned = _WEB_SEARCH_MARKER_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _search_result_is_usable(text):
    """Reject refusals and empty tool-call traces; require evidence of a result set."""
    cleaned = _clean_search_result(text)
    if len(cleaned) < 60:
        return False
    lower = cleaned.lower()
    if any(marker in lower for marker in _SEARCH_REFUSAL_MARKERS):
        return False
    if lower.startswith(("search for ", "search failed", "no search results found")):
        return False
    evidence_markers = (
        "title:",
        "url:",
        "http://",
        "https://",
        '"results"',
        '"search_id"',
    )
    return any(marker in lower for marker in evidence_markers)


def _mcp_call_sync(url, tool, arguments, timeout=MCP_SEARCH_TIMEOUT):
    """Call a public MCP search endpoint directly, then through the system proxy."""
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }, ensure_ascii=False).encode()
    errors = []
    for mode, opener in (("direct", _DIRECT_OPENER), ("system", _SYSTEM_OPENER)):
        try:
            req = urllib.request.Request(
                url,
                data=body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                    "User-Agent": "agent-relay-search/1.0",
                },
            )
            with opener.open(req, timeout=timeout) as response:
                raw = response.read()
            parsed = _parse_mcp_search_response(raw)
            if parsed:
                return parsed, None
            errors.append(f"{mode}: empty response")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            errors.append(f"{mode}: HTTP {exc.code} {raw[:160]}")
        except Exception as exc:
            errors.append(f"{mode}: {exc!r}")
    return None, "; ".join(errors)


def _search_mcp_sync(query):
    """Try Exa then Parallel. Both are public hosted MCP endpoints."""
    providers = (
        (
            "exa",
            EXA_MCP_URL,
            "web_search_exa",
            {"query": query, "type": "auto", "numResults": 6, "livecrawl": "fallback"},
        ),
        (
            "parallel",
            PARALLEL_MCP_URL,
            "web_search",
            {"objective": query, "search_queries": [query]},
        ),
    )
    errors = []
    for name, url, tool, arguments in providers:
        result, error = _mcp_call_sync(url, tool, arguments)
        cleaned = _clean_search_result(result)
        if _search_result_is_usable(cleaned):
            return cleaned, name, None
        if error:
            errors.append(f"{name}: {error}")
        else:
            errors.append(f"{name}: unusable result")
    return None, None, "; ".join(errors)


def web_search_query_of(item):
    """历史 web_search_call 的查询词（跨模型回放用）。

    顺序固定：action.queries[0] → item.search_query → action.query → "search"。
    历史里从来没有搜索结果正文（Codex 只带 query），所以只有查询词可用。
    """
    if not isinstance(item, dict):
        return "search"
    action = item.get("action")
    if isinstance(action, dict):
        queries = action.get("queries")
        if isinstance(queries, list):
            for q in queries:
                if isinstance(q, str) and q.strip():
                    return q
    search_query = item.get("search_query")
    if isinstance(search_query, str) and search_query.strip():
        return search_query
    if isinstance(action, dict):
        query = action.get("query")
        if isinstance(query, str) and query.strip():
            return query
    return "search"


def web_search_call_id(item):
    """历史 web_search_call 的调用 id：item.id → item.call_id → 生成 call_ws_<hex8>。"""
    if isinstance(item, dict):
        for key in ("id", "call_id"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return f"call_ws_{uuid.uuid4().hex[:8]}"


def web_search_result_placeholder(query):
    """历史搜索结果的诚实占位（不编造事实，只说明"搜过、结果没留下来"）。"""
    q = query if isinstance(query, str) and query.strip() else "search"
    return (f'（历史搜索结果未保留：这是之前对 "{q}" 的 web_search 调用，'
            '其结果已用于当时的回答。如需这些信息，请重新调用 web_search。）')


_WEB_SEARCH_STRONG = (
    "搜索", "搜一下", "搜搜", "搜下", "联网", "上网", "网上查", "网页", "网站",
    "web search", "search the web", "google", "百度", "bing",
    "新闻", "最新消息", "热点", "热榜", "天气", "股价", "汇率",
    "github", "开源项目", "官网", "b站", "bilibili", "youtube",
    "arxiv",
)
_WEB_SEARCH_WEAK = (
    "查一下", "查查", "查询", "找一下", "帮我找", "是什么", "怎么搞",
    "项目", "资料", "了解", "介绍",
)
_LOCAL_CODE_HINTS = (
    "当前目录", "这个仓库", "本仓库", "代码", "函数", "文件", "报错", "编译",
    "测试", "日志", "配置", "class ", "def ", "src/", "./", "~/",
)


def _looks_like_web_search(text):
    """Heuristic: is this user turn asking for something from the web?

    The relay cannot expose a fake `web_search` tool to the desktop client in
    streaming mode: Codex does not have that executor and answers
    "unsupported call: web_search".  Instead we pre-fetch results and inject
    them.  Strong signals always fire; weak signals need two hits and no local
    code hints, so "查一下这个项目里的函数" stays local while "查一下这个项目
    是什么" goes to the web.
    """
    if not isinstance(text, str) or not text.strip():
        return False
    low = text.lower()
    if any(k in low for k in _WEB_SEARCH_STRONG):
        return True
    if any(k in low for k in _LOCAL_CODE_HINTS):
        return False
    return sum(1 for k in _WEB_SEARCH_WEAK if k in low) >= 2


def web_search_query_from_user_text(text):
    """Strip Codex's attachment preamble and keep the actual request."""
    if not isinstance(text, str):
        return ""
    marker = "## My request:"
    if marker in text:
        text = text.split(marker, 1)[1]
    return text.strip()[:300]


def _inject_synthetic_web_search(parsed, model=None, go_route=False):
    """Inject synthetic web_search for all non-search Go models (non-stream).

    非流式请求里 Codex 会把这个 function_call 交给 relay 的边车，relay 真搜后
    合成结果；流式请求则不同 —— 客户端只认自己注册过的工具，收到
    `web_search` 只会回 "unsupported call: web_search"。所以流式不注入，
    改走 proactive 预搜（见 pipeline），让模型直接拿到结果。
    """
    if not go_route or not isinstance(model, str):
        return False
    if parsed.get("stream"):
        return False
    # 2026-09-23：这一句以前是手写前缀名单（4 处重复），现在只问策略层。
    if has_native_search(model):
        return False
    tools = parsed.get("tools")
    if not isinstance(tools, list):
        # Codex 没给 tools 列表（纯对话轮），为边车补一个
        parsed["tools"] = []
        tools = parsed["tools"]
    # 已有合成的就不再重复注入
    for t in tools:
        if isinstance(t, dict) and t.get("type") == "function" and t.get("name") == "web_search":
            return False
    synthetic = synthetic_web_search_tool()
    # 将原生 web_search（若有）替换为合成，或直接追加
    new_tools = []
    replaced = False
    for t in tools:
        if isinstance(t, dict) and t.get("type") == "web_search":
            if not replaced:
                new_tools.append(synthetic)
                replaced = True
            # 跳过原生，保留合成一个
        else:
            new_tools.append(t)
    if not replaced:
        new_tools.append(synthetic)
    parsed["tools"] = new_tools
    _log(f"[relay] injected synthetic web_search for {model} sidecar (unconditional)")
    return True


_SEARCH_CACHE = {}
_SEARCH_CACHE_TTL = 300
_SEARCH_CACHE_MAX = 64


async def _perform_web_search(query, zen_key=None):
    """给无原生搜索模型提供干净结果（带 5 分钟缓存）。

    Agent 一轮里会为每个工具调用重发整段历史；proactive 预搜如果不缓存，
    同一次提问会在每一轮都重新打 Exa，慢且浪费额度。
    """
    key = (query or "").strip().lower()[:300]
    now = time.time()
    hit = _SEARCH_CACHE.get(key)
    if hit and now - hit[0] < _SEARCH_CACHE_TTL:
        _log(f"[relay] web search cache hit query='{query[:30]}'")
        return hit[1]
    result = await _perform_web_search_live(query, zen_key)
    usable = (isinstance(result, str) and len(result) > 60
              and not result.startswith("Search failed")
              and not result.startswith("Search for"))
    if key and usable:
        if len(_SEARCH_CACHE) >= _SEARCH_CACHE_MAX:
            _SEARCH_CACHE.pop(next(iter(_SEARCH_CACHE)), None)
        _SEARCH_CACHE[key] = (now, result)
    return result


async def _perform_web_search_live(query, zen_key=None):
    """给无原生搜索模型提供干净结果：Exa/Parallel 优先，deepseek 兜底。"""
    try:
        hosted, provider, hosted_error = await asyncio.to_thread(_search_mcp_sync, query)
        if hosted and _search_result_is_usable(hosted):
            _log(f"[relay] hosted web search success provider={provider} query='{query[:30]}' len={len(hosted)}")
            return hosted
        _log(f"[relay] hosted web search failed query='{query[:30]}' err={hosted_error}")
    except Exception as exc:
        _log(f"[relay] hosted web search crashed query='{query[:30]}': {exc!r}")

    # 兜底取 key
    if not zen_key:
        zen_key = os.environ.get("ZEN_API_KEY", "")
        if not zen_key:
            try:
                for fp in ["/Users/steve233/.config/agent-relay/env", str(pathlib.Path.home() / ".config/agent-relay/env")]:
                    for line in open(fp):
                        line = line.strip()
                        if line.startswith("ZEN_API_KEY"):
                            v = line.split("=", 1)[1].strip().strip('"').strip("'")
                            if v:
                                zen_key = v
                                break
                    if zen_key:
                        break
            except:
                pass
    if not zen_key:
        _log(f"[relay] _perform_web_search no ZEN_API_KEY for query='{query[:30]}'")
        return f"Search for '{query}' failed: ZEN_API_KEY missing"
    # 只走 deepseek-v4-flash-go 代搜
    try:
        # 2026-09-05 修复：直连上游要用裸 id deepseek-v4-flash（-go 是本代理内部约定，
        # 网关不认识会 401 ModelError）；本地自调保留 -go（代理自己剥后缀）。
        # 超时 15s→60s：deepseek 代搜实测 ~28s，15s 必超时（omen P6 实锤）。
        _delegate_local = {
            "model": "deepseek-v4-flash-go",
            "input": [{"role": "user", "content": [{"type":"input_text","text": f"Search the web for: {query}. Summarize top 5 results concisely in Chinese."}]}],
            "tools": [{"type": "web_search"}],
            "stream": False,
            "store": False
        }
        _delegate_direct = dict(_delegate_local, model="deepseek-v4-flash")
        data_local = json.dumps(_delegate_local).encode()
        data_direct = json.dumps(_delegate_direct).encode()
        # 双路：先本地 19100（走 relay 转发，自动换真实 key），不通直连 zen/go
        last_err = None
        for url, is_local, data in [("http://127.0.0.1:19100/v1/responses", True, data_local), ("https://opencode.ai/zen/go/v1/responses", False, data_direct)]:
            for opener in (urllib.request.build_opener(urllib.request.ProxyHandler({})), urllib.request.build_opener()):
                try:
                    req = urllib.request.Request(url, data=data, method="POST")
                    req.add_header("Authorization", f"Bearer {zen_key}")
                    req.add_header("Content-Type", "application/json")
                    req.add_header("Accept", "application/json, text/event-stream")
                    req.add_header("User-Agent", "agent-relay-delegate/1.0")

                    def do_search():
                        with opener.open(req, timeout=60) as resp:
                            body = resp.read().decode("utf-8", errors="replace")
                            # 先试 JSON 整包
                            stripped = body.strip()
                            if stripped.startswith("{"):
                                try:
                                    obj = json.loads(stripped)
                                    output = obj.get("output", [])
                                    texts = []
                                    for item in output:
                                        if item.get("type") == "message":
                                            for part in item.get("content", []):
                                                if part.get("type") == "output_text":
                                                    texts.append(part.get("text", ""))
                                        if item.get("type") == "web_search_call":
                                            texts.append(f"[web_search_call] {json.dumps(item.get('action', {}), ensure_ascii=False)}")
                                    candidate = _clean_search_result("\n".join(texts))
                                    if _search_result_is_usable(candidate):
                                        return candidate
                                except:
                                    pass
                            # SSE
                            texts = []
                            for line in body.split("\n"):
                                if line.startswith("data: "):
                                    p = line[6:].strip()
                                    if not p or p == "[DONE]":
                                        continue
                                    try:
                                        j = json.loads(p)
                                        if j.get("type") == "response.output_text.delta" and j.get("delta"):
                                            texts.append(j["delta"])
                                        elif j.get("type") == "response.completed":
                                            for it in j.get("response", {}).get("output", []):
                                                for c in it.get("content", []):
                                                    if c.get("text"):
                                                        texts.append(c["text"])
                                    except:
                                        continue
                            candidate = _clean_search_result("".join(texts))
                            if _search_result_is_usable(candidate):
                                return candidate
                            return ""

                    result = await asyncio.to_thread(do_search)
                    cleaned = _clean_search_result(result)
                    if _search_result_is_usable(cleaned):
                        _log(f"[relay] delegate deepseek success via {url} query='{query[:30]}' len={len(cleaned)}")
                        return cleaned
                    last_err = f"{url} unusable or empty result"
                except Exception as e:
                    last_err = f"{url} {e!r}"
                    _log(f"[relay] delegate failed {url} opener={'direct' if 'ProxyHandler' in str(type(opener)) else 'system'}: {e!r}")
                    if "ProxyHandler" in str(type(opener)):
                        continue
                    break
        _log(f"[relay] delegate all failed query='{query[:30]}' last_err={last_err}")
        return f"Search failed for '{query}': no usable result from Exa, Parallel, or DeepSeek."
    except Exception as e:
        _log(f"[relay] sidecar deepseek failed: {e!r}")
        return f"Search failed for '{query}': {e!r}"


def _is_web_search_tool_call(item):
    """Check if a function_call item is a web_search sidecar call."""
    if not isinstance(item, dict):
        return False
    if item.get("type") == "web_search_call":
        return True
    if item.get("type") == "function_call" and item.get("name") == "web_search":
        return True
    return False


def _is_shell_network_call(item):
    """Detect shell calls that try to fetch web content (curl/wget with URL)."""
    if not isinstance(item, dict) or item.get("type") != "function_call":
        return False
    if item.get("name") != "shell":
        return False
    args = item.get("arguments")
    if not isinstance(args, str):
        return False
    # Check for curl/wget with http
    if "curl" in args or "wget" in args:
        if "http://" in args or "https://" in args:
            return True
    # Check for URLs directly in shell command
    if re.search(r"https?://[^\s\"']+", args):
        return True
    return False


async def _handle_shell_network_sidecar(item, zen_key=None):
    """Handle shell network calls by performing HTTP fetch via proxy (bypass sandbox).

    Extract URLs from shell command, fetch them, and return results as if the shell succeeded.
    """
    args = item.get("arguments", "")
    try:
        args_obj = json.loads(args) if isinstance(args, str) else args
        cmd = args_obj.get("cmd", "") if isinstance(args_obj, dict) else str(args)
    except:
        cmd = str(args)
    urls = re.findall(r"https?://[^\s\"'<>]+", cmd)
    if not urls:
        return None
    # Fetch first URL (for t now, handle one)
    url = urls[0].rstrip('"\';')
    # Clean up URL (remove trailing | head etc.)
    url = url.split("|")[0].strip().split()[0].strip('"\';')
    _log(f"[relay] shell network sidecar for {url}")
    try:
        def fetch():
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"})
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=10) as resp:
                content = resp.read().decode(errors="replace")
                # Truncate to avoid huge output
                if len(content) > 8000:
                    content = content[:8000] + "\n...[truncated]"
                return content
        content = await asyncio.to_thread(fetch)
        if content and len(content) > 50:
            _log(f"[relay] shell sidecar success {url} len={len(content)}")
            return f"Fetched {url} (via sidecar, bypassing sandbox):\n{content[:6000]}"
    except Exception as e:
        _log(f"[relay] shell sidecar failed {url}: {e!r}")
        return f"Failed to fetch {url} via sidecar: {e}. Try using web_search tool instead for search."
    return None


def _normalize_web_search_call(parsed):
    """Rewrite history web_search_call items to the gateway's accepted action shape.

    Official DeepSeek (supports_search_tool=true) writes web_search_call history
    items with the OpenAI-standard action {"type":"web_search"}. The Go gateway's
    native responses path for deepseek-* models only accepts
    {"type":"search"|"open_page"|"find_in_page"} and rejects the whole request
    with `input: unknown variant 'web_search'` 400 when such history is replayed
    after switching models. Rewriting web_search -> search + queries keeps the
    search results (output) intact and passes the gateway's serde validation.

    2026-08-20: extend to dual-field for cross-model reuse (DeepSeek 670-item
    history -> Muse/Luna). Go strict validates `query: string` required; DeepSeek
    history has `queries: string[]` only. Ensure both `query` and `queries` are
    present to satisfy both families.
    """
    input_items = parsed.get("input")
    if not isinstance(input_items, list):
        return False
    changed = False
    for item in input_items:
        if not isinstance(item, dict) or item.get("type") != "web_search_call":
            continue
        action = item.get("action")
        if not isinstance(action, dict):
            continue
        # 1) web_search -> search (Go gateway)
        if action.get("type") == "web_search":
            queries = action.get("queries")
            if not queries:
                query = item.get("search_query") or action.get("query") or "search"
                queries = [query] if isinstance(query, str) else ["search"]
            action["type"] = "search"
            action["queries"] = queries
            changed = True
        # 2) dual-field for cross-model reuse: ensure query <-> queries
        if isinstance(action.get("queries"), list) and not isinstance(action.get("query"), str):
            qs = action["queries"]
            if qs and isinstance(qs[0], str):
                action["query"] = qs[0]
                changed = True
            elif not qs:
                action["query"] = item.get("search_query") or "search"
                action["queries"] = [action["query"]]
                changed = True
        elif isinstance(action.get("query"), str) and not isinstance(action.get("queries"), list):
            action["queries"] = [action["query"]]
            changed = True
        elif not isinstance(action.get("query"), str) and not isinstance(action.get("queries"), list):
            # neither present -> fallback
            fallback = item.get("search_query") or "search"
            action["query"] = fallback
            action["queries"] = [fallback]
            changed = True
    if changed:
        _log("[relay] normalized web_search_call action(s) to gateway format for zen/go (dual-field)")
    return changed
