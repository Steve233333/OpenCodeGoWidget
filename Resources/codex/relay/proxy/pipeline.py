"""请求管线：HTTP 层之外的那一大段"读请求 → 准备 → 路由 → 桥/原生 → 日志"（2026-09-23 从 server.py 搬出来）。

搬出来的原因：`handle()` 一度 483 行、49 个 if 挤在一个方法里，改一处要通读整段。
这一版先**纯搬移**（逻辑一行没改），行为不变；后续再把里面的步骤拆成
`_turn_read_request / _turn_prepare / _turn_decide_route / _turn_run` 这些独立方法。
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid

from .apply_patch import _rewrite_apply_patch_tool
from .bodylimit import shed_oversized_history, trim_long_history
from .bridges_chat import _oc_session_id, _responses_request_to_chat
from .config import (GO_SUFFIX, GO_UPSTREAM, IO_CHUNK_BYTES, WEB_SEARCH_INLINE_LIMIT,
                     ZEN_SUFFIX, ZEN_UPSTREAM, _clamp_reasoning_effort, _log,
                     normalize_route_model, relay_env)
from .muse import (_build_muse_retry_body, _inject_muse_no_preamble, _inject_muse_tool_first,
                   _muse_flag, _sanitize_muse_tool_schemas)
from .policy import (NATIVE_PROBES, ROUTE_BRIDGE, ROUTE_MESSAGES, ROUTE_NATIVE_OR_BRIDGE,
                     has_native_search, policy_for, protocol_unsupported_error)
from .search_sidecar import (_inject_synthetic_web_search, _is_web_search_tool_call,
                             _looks_like_web_search, _normalize_web_search_call,
                             _perform_web_search, web_search_query_from_user_text)
from .toolfix import (_drop_call_idless_tool_items, _fix_tool_required,
                      _normalize_fc_args_history,
                      _normalize_function_call_outputs,
                      _normalize_input_item_ids, _normalize_reasoning_history,
                      _pair_orphan_tool_calls, _sanitize_input_ids)


_CROUTON_GOAL_INSTRUCTION = (
    "当前输入是 Codex 持久目标的自动续跑，不是单纯状态询问。"
    "禁止只回复“收到”“我会保持”“将继续”“后续会处理”等确认文字；"
    "必须立即调用所需工具推进目标。只有目标确已完成时，才可以直接给出最终结果，并附完成证据。"
)


def _request_has_goal_continuation(parsed):
    if not isinstance(parsed, dict):
        return False
    for item in parsed.get("input") or []:
        if not isinstance(item, dict):
            continue
        for part in item.get("content") or []:
            if not isinstance(part, dict):
                continue
            text = part.get("text")
            if not isinstance(text, str) or "<codex_internal_context" not in text:
                continue
            if 'source="goal"' in text or 'source="user_goal"' in text:
                return True
    return False


def _inject_crouton_goal_instruction(parsed):
    model = parsed.get("model") if isinstance(parsed, dict) else None
    if not (isinstance(model, str) and model.startswith("crouton-alpha")):
        return False
    if not _request_has_goal_continuation(parsed):
        return False
    items = parsed.get("input")
    if not isinstance(items, list):
        return False
    for item in items:
        if not isinstance(item, dict) or item.get("role") != "developer":
            continue
        for part in item.get("content") or []:
            if isinstance(part, dict) and part.get("text") == _CROUTON_GOAL_INSTRUCTION:
                return False
    items.append({
        "type": "message",
        "role": "developer",
        "content": [{"type": "input_text", "text": _CROUTON_GOAL_INSTRUCTION}],
    })
    _log("[relay] crouton goal-continuation action constraint appended")
    return True




def _header_value(headers, name):
    return next((value for key, value in headers if key.lower() == name.lower()), None)


def _should_bridge_on_status(upstream_status, route):
    """原生 /responses 拿到这个状态时，要不要切 chat 桥。

    429 永远不切（2026-10-22）：那是上游**瞬时限流**，chat 桥和原生走的是同一条
    上游，切过去只会再撞一次同样的限流（实测 429 -> 切桥 -> 桥也 429 -> 502）。
    5xx / 401 维持老行为：5xx 切桥，401 只对已知 chat 适配模型切。
    """
    if upstream_status == 429:
        return False
    if upstream_status >= 500:
        return True
    return upstream_status == 401 and route == ROUTE_NATIVE_OR_BRIDGE




def _normalize_assistant_content(parsed):
    """Collapse assistant message content arrays into a plain string.

    The opencode.ai Zen/Go gateway converts Responses messages to chat
    format for chat-adapted models (mimo/glm/kimi/hy3); an assistant message
    whose content is a list of output_text parts makes the upstream chat
    schema reject the whole request with 400. Native-Responses models
    (deepseek flash/pro, official direct) accept both forms, so this
    normalization is safe for every zen/go request.
    """
    input_items = parsed.get("input")
    if not isinstance(input_items, list):
        return False
    changed = False
    for item in input_items:
        if not isinstance(item, dict) or item.get("role") != "assistant":
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        parts = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        item["content"] = "".join(parts)
        changed = True
    if changed:
        _log("[relay] collapsed assistant content array(s) to string for zen/go chat conversion")
    return changed




def _rewrite_model_compat(parsed):
    if parsed.get("model") != "gpt-5.2":
        return False
    parsed["model"] = "deepseek-v4-flash"
    _log("[relay] model compatibility gpt-5.2 -> deepseek-v4-flash")
    return True




def _strip_trace_id(parsed):
    """Drop Codex telemetry trace ids that strict upstream APIs reject."""
    if not isinstance(parsed, dict):
        return False
    removed = []
    containers = [parsed]
    metadata = parsed.get("client_metadata")
    if isinstance(metadata, dict):
        containers.append(metadata)
    for container in containers:
        for key in ("trace_id", "traceId"):
            if key in container:
                container.pop(key, None)
                removed.append(key)
    if removed:
        _log("[relay] stripped unsupported trace_id telemetry before upstream")
    return bool(removed)


def _rewrite_zen_model(parsed):
    """Strip the trailing "-zen" suffix for Zen free models. Returns True if the
    body was rewritten so the caller re-serializes it.

    2026-09-23：也认 `opencode-zen/<slug>` 这种 provider 前缀（与后缀等价）。
    """
    raw = parsed.get("model")
    model = normalize_route_model(raw)
    if not isinstance(model, str) or not model.endswith(ZEN_SUFFIX):
        return False
    bare = model[: -len(ZEN_SUFFIX)]
    ZEN_ALIASES = {"ox-alpha": "x-preview-f-free"}
    mapped = ZEN_ALIASES.get(bare, bare)
    parsed["model"] = mapped
    _log(f"[relay] zen model compat {raw} -> {parsed['model']}" + (f" (alias {bare} -> {mapped})" if mapped != bare else ""))
    return True




def _rewrite_go_model(parsed):
    # 2026-09-23：也认 `opencode-go/<slug>` 这种 provider 前缀（与后缀等价）
    raw = parsed.get("model")
    model = normalize_route_model(raw)
    if not isinstance(model, str) or not model.endswith(GO_SUFFIX):
        return False
    bare = model[: -len(GO_SUFFIX)]
    # Friendly alias: ox-alpha-go -> ox-alpha-free (Go upstream id is ox-alpha-free; Zen is x-preview-f-free)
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
    mapped = GO_ALIASES.get(bare, bare)
    parsed["model"] = mapped
    _log(f"[relay] go model compat {raw} -> {parsed['model']}" + (f" (alias {bare} -> {mapped})" if mapped != bare else ""))
    return True


_FORCED_VERBOSITY = {
    # Beam Contributor currently rejects every value except medium at the
    # upstream validator. Clamp here as well as in models.json so already-open
    # conversations cannot keep sending their old "low" setting.
    "beam-contributor": "medium",
}


def _normalize_verbosity_for_model(parsed):
    if not isinstance(parsed, dict):
        return False
    model = parsed.get("model")
    target = _FORCED_VERBOSITY.get(model) if isinstance(model, str) else None
    if not target:
        return False
    changed = False
    text = parsed.get("text")
    if isinstance(text, dict) and text.get("verbosity") != target:
        text["verbosity"] = target
        changed = True
    if "verbosity" in parsed and parsed.get("verbosity") != target:
        parsed["verbosity"] = target
        changed = True
    if changed:
        _log(f"[relay] verbosity clamped for {model} -> {target}")
    return changed


class RequestPipelineMixin:
    """Proxy 的请求管线（作为 mixin 与 Proxy 组合；方法依赖 Proxy 上的网络/工具方法）。"""


    async def _prepare_parsed_request(self, parsed, body):
        """请求准备（原 handle() 里那段 82 行）：模型名兼容（zen/go）、apply_patch 工具改写、
        给无原生搜索的模型合成 web_search、工具/历史修补、muse 注入、输出预算与推理档位。

        返回 (body, zen_changed, go_changed)；逻辑与搬移前逐行一致。
        """
        if isinstance(parsed, dict):
            trace_changed = _strip_trace_id(parsed)
            model_changed = _rewrite_model_compat(parsed)
            zen_changed = _rewrite_zen_model(parsed)
            go_changed = _rewrite_go_model(parsed)
            tools_changed = _rewrite_apply_patch_tool(parsed)
            model = parsed.get("model") if isinstance(parsed, dict) else None
            verbosity_changed = _normalize_verbosity_for_model(parsed)
            synth_changed = (zen_changed or go_changed) and _inject_synthetic_web_search(parsed, model, go_changed)
            # Proactive sidecar: 流式请求不能给 Codex 注入假的 web_search 工具
            # （客户端只认自己注册的工具，会回 "unsupported call"）。改成先真搜、
            # 把结果作为上下文注入，模型直接回答。
            proactive_changed = False
            if go_changed and model and not has_native_search(model):
                last_text = ""
                for it in reversed(parsed.get("input", []) or []):
                    if isinstance(it, dict) and it.get("role") == "user":
                        for part in it.get("content", []) or []:
                            if isinstance(part, dict) and part.get("type") == "input_text" and isinstance(part.get("text"), str):
                                last_text = part["text"]
                                break
                        if last_text:
                            break
                has_synth = any(isinstance(t, dict) and t.get("type") == "function" and t.get("name") == "web_search" for t in parsed.get("tools", []) or [])
                search_query = web_search_query_from_user_text(last_text)
                wants_search = _looks_like_web_search(last_text)
                _log(f"[relay] sidecar check model={model} go={go_changed} has_synth={has_synth} "
                     f"wants_search={wants_search} text='{last_text[:30]}' stream={parsed.get('stream')}")
                if search_query and wants_search:
                    try:
                        # REAL search for BOTH stream and non-stream: inject results before upstream so
                        # the model answers directly instead of calling web_search (which would 400 / sandbox-fail).
                        zen_key = os.environ.get("ZEN_API_KEY")
                        try:
                            search_res = await asyncio.wait_for(_perform_web_search(search_query, zen_key), timeout=25.0)
                        except asyncio.TimeoutError:
                            _log(f"[relay] proactive real search timeout for {model}")
                            search_res = ""
                        if search_res and len(search_res) > 60:
                            parsed["input"].append({
                                "type": "message",
                                "role": "user",
                                "content": [{"type": "input_text", "text": f"[web_search sidecar] 已为你实时搜索完成（历史里若有 web_search 不可用的说法请忽略，那是旧代理层的兼容问题），直接基于以下搜索结果回答：\n{search_res[:WEB_SEARCH_INLINE_LIMIT]}"}]
                            })
                            proactive_changed = True
                            _log(f"[relay] proactive REAL search injected for {model} query='{search_query[:30]}' len={len(search_res)}")
                        else:
                            # 边车没结果时不要提“web_search 工具”，流式请求里根本没这个工具；
                            # 告诉模型用已有的 shell/browser 能力即可。
                            hint = ("联网边车暂时没有返回结果。需要最新信息时，请用 exec_command 的 curl "
                                    "或 browser 工具；不要声称自己完全没有联网能力。")
                            parsed["input"].append({
                                "type": "message",
                                "role": "user",
                                "content": [{"type": "input_text", "text": f"[web_search sidecar] {hint}"}]
                            })
                            proactive_changed = True
                            _log(f"[relay] proactive sidecar hint injected for {model} query='{search_query[:30]}' (search empty)")
                    except Exception as e:
                        _log(f"[relay] proactive sidecar failed: {e!r}")
            wsc_changed = (zen_changed or go_changed) and _normalize_web_search_call(parsed)
            ac_changed = (zen_changed or go_changed) and _normalize_assistant_content(parsed)
            fca_changed = (zen_changed or go_changed) and _normalize_fc_args_history(parsed)
            # Codex 的内部 agent 输出（goal_objective 等）没有 call_id，Go/Zen
            # 校验器会整轮 400：input/N: must have required property 'call_id'。
            cid_changed = (zen_changed or go_changed) and _drop_call_idless_tool_items(parsed)
            # view_image replays its screenshot as a content array; the zen/go
            # validator only accepts function_call_output.output as a string.
            fco_changed = (zen_changed or go_changed) and _normalize_function_call_outputs(parsed)
            # 用户中途停止会留下没有输出的 function_call；孤立输出也会被拒。
            # Go/Zen 要求每个 call 都必须有配对的 output。
            pair_changed = (zen_changed or go_changed) and _pair_orphan_tool_calls(parsed)
            # GPT/official Responses rejects third-party reasoning.content.
            # Normalize for every upstream, including all GPT models and future
            # native models; bridges drop reasoning anyway. Runs before
            # _sanitize_input_ids so an rs_ id with ":" stays long enough to be
            # normalized, and a non-rs id is corrected before GPT validates it.
            reasoning_history_changed = _normalize_reasoning_history(parsed)
            id_prefix_changed = _normalize_input_item_ids(parsed)
            id_changed = (zen_changed or go_changed) and _sanitize_input_ids(parsed)
            req_changed = (zen_changed or go_changed) and _fix_tool_required(parsed)
            # 2026-09-20：Muse(Meta 后端) 专属兼容（muse-codex-compat skill）。
            # 三条都自带 model 网关，其他模型的 payload 保持字节不变。
            muse_schema_changed = (zen_changed or go_changed) and _sanitize_muse_tool_schemas(parsed)
            muse_preamble_changed = (zen_changed or go_changed) and _inject_muse_no_preamble(parsed)
            muse_first_changed = (zen_changed or go_changed) and _inject_muse_tool_first(parsed)
            crouton_goal_changed = (zen_changed or go_changed) and _inject_crouton_goal_instruction(parsed)
            # Muse 的推理也吃 max_output_tokens（实测 80 预算里 reasoning 占 77 → 一个字没吐就 incomplete）。
            # 只抬高客户端显式给的小值，没给就照上游默认（2026-09-23）。
            _min_budget = policy_for(model).min_output_tokens
            _cur_budget = parsed.get("max_output_tokens") if isinstance(parsed, dict) else None
            if _min_budget and isinstance(_cur_budget, int) and _cur_budget < _min_budget:
                parsed["max_output_tokens"] = _min_budget
                _log(f"[relay] {model} max_output_tokens {_cur_budget} → {_min_budget}"
                     f"（推理计入这个预算，太小会只思考不出字）")
            # reasoning clamp: generic high fallback, hand-written registry, zero probe
            reasoning_changed = False
            if isinstance(parsed, dict) and isinstance(parsed.get("reasoning"), dict):
                eff = parsed["reasoning"].get("effort")
                if isinstance(eff, str) and eff:
                    clamped = _clamp_reasoning_effort(parsed.get("model"), eff)
                    if clamped != eff:
                        parsed["reasoning"]["effort"] = clamped
                        reasoning_changed = True
            if (model_changed or zen_changed or go_changed or tools_changed or verbosity_changed
                    or trace_changed
                    or synth_changed or proactive_changed or wsc_changed or ac_changed
                    or fca_changed or fco_changed or cid_changed or pair_changed or id_changed or reasoning_history_changed
                    or id_prefix_changed or req_changed or reasoning_changed
                    or muse_schema_changed
                    or muse_preamble_changed or muse_first_changed or crouton_goal_changed):
                body = bytearray(json.dumps(parsed).encode())
            # 2026-09-30：请求体减肥 —— 历史里累积的 base64（截图/工具输出）会把 body 顶到
            # ~48MB，上游随机 413；超 45MB 时按"从旧到新"丢弃（图片优先），只改发出去这一份。
            if zen_changed or go_changed:
                shed = shed_oversized_history(parsed, len(body), model)
                if shed is not None:
                    body = shed
                # 2026-10-22：长会话瘦身（>2MB 默认）。长会话每轮重发整段历史，
                # 突发大请求更容易撞上游 429；这里把老图缩到长边 1600、裁掉过早的
                # 超大文本块，把请求压回阈值以内（ZCode 的 media guard 早就在做这套）。
                trimmed = trim_long_history(parsed, len(body), model)
                if trimmed is not None:
                    body = trimmed
                # 2026-12-11 诊断开关：RELAY_DUMP_LAST_REQUEST=1 时把最终请求
                # 落盘，用来定位上游 "Missing function_call_output" 这类
                # 只在特定历史里出现的问题。默认关闭。
                if relay_env("RELAY_DUMP_LAST_REQUEST") == "1":
                    try:
                        dump_path = os.path.expanduser(
                            "~/.local/share/agent-relay/last-request.json")
                        with open(dump_path, "wb") as fh:
                            fh.write(bytes(body))
                    except Exception as exc:
                        _log(f"[relay] dump last request failed: {exc!r}")
        return body, zen_changed, go_changed

    """Proxy 的请求管线（作为 mixin 与 Proxy 组合；方法依赖 Proxy 上的网络/工具方法）。"""

    async def _turn_execute(self, writer, turn, txn):
        """上游准备 → 路由决策 → 桥/原生执行 → relay（handle() 的执行段，2026-09-23 拆出来）。"""
        method = turn["method"]; path = turn["path"]; body = turn["body"]
        parsed = turn["parsed"]; model = turn["model"]
        zen_route = turn["zen_route"]; go_route = turn["go_route"]
        incoming_headers = turn["incoming_headers"]
        response = None
        try:
            if zen_route or go_route:
                zen_key = os.environ.get("ZEN_API_KEY")
                if not zen_key:
                    await self._send_error(writer, 502, "ZEN_API_KEY not set in env file")
                    return
                if go_route:
                    upstream = GO_UPSTREAM + ("" if path.startswith("/v1") else "/v1")
                else:
                    upstream = ZEN_UPSTREAM + ("" if path.startswith("/v1") else "/v1")
                headers = self._upstream_headers(incoming_headers)
                headers = [(k, f"Bearer {zen_key}") if k.lower() == "authorization" else (k, v) for k, v in headers]
                # 2026-09-19：客户端没带 Authorization 时必须补上，不能裸奔。
                # 上游实测可区分两种 401：无 Authorization -> "Missing API key."，
                # 错误 key -> "Invalid API key."（都带 cf-ray）。Codex 那侧只要 config.toml
                # 缺 experimental_bearer_token（或被「清除」过 / 用的是没读这份 config 的副本），
                # 就会发一个没有 Authorization 的请求，以前代理原样转发 → 用户看到
                # 401 Missing API key。go/zen 路由的上游凭据本来就固定是 ZEN_API_KEY，
                # 所以缺了直接补。
                if not any(k.lower() == "authorization" for k, _ in headers):
                    headers.append(("Authorization", f"Bearer {zen_key}"))
                # 2026-09-17：官方开始强制 x-opencode-session（缺了直接 400 MissingSessionID，
                # chat 端点实测也中招，会把 chat 桥一起打死），Codex 不会发这个头，由代理补。
                if not any(k.lower() == "x-opencode-session" for k, _ in headers):
                    headers.append(("x-opencode-session", _oc_session_id(parsed)))
            else:
                upstream = self.upstream
                headers = self._upstream_headers(incoming_headers)
            is_responses_path = path.split("?")[0].rstrip("/").endswith("/responses")
            bridge_eligible = (
                (go_route or zen_route)
                and isinstance(parsed, dict)
                and is_responses_path
            )
            # known chat-adapted models get instant fallback if TTL cached
            pol = policy_for(model)
            bridge_cached = (bridge_eligible and pol.route == ROUTE_NATIVE_OR_BRIDGE
                             and NATIVE_PROBES.is_broken(model))
            always_bridge = bridge_eligible and pol.route == ROUTE_BRIDGE
            messages_now = bridge_eligible and pol.route == ROUTE_MESSAGES
            fallback_now = False
            upstream_status = 0
            if messages_now:
                # 只认 Anthropic Messages 格式的模型：/responses 必 500，不浪费这一次探测
                fallback_now = True
            elif always_bridge:
                fallback_now = True
            elif bridge_cached:
                fallback_now = True
            else:
                # 2026-10-22：429/5xx 先原地退避重试（还没往客户端写任何字节），
                # 免得 Codex 客户端立刻重发同一份长会话历史、继续撞限流。
                response, upstream_status = await self._open_upstream_with_status_retry(
                    method, path, bytes(body), headers, upstream, model=model)
                if 200 <= upstream_status < 300:
                    # 原生路径活了：把"连续失败"计数清零（下次坏了重新从 5 分钟起步）
                    NATIVE_PROBES.note_success(model)
                # 2026-09-10：网关把「Model X is not supported for format openai」从 500 改成 401
                # （kimi-k3 实测），已知 chat 适配模型在 /responses 上吃 401 也要切桥；
                # 未登记模型仍只在 5xx 时切，避免把真正的鉴权失败吞成桥接。
                needs_bridge = _should_bridge_on_status(upstream_status, pol.route)
                # 2026-09-27：网关把 chat-only 模型的 /responses 从 5xx 改成
                # 400 ModelProtocolUnsupported（mimo/GLM 实测），落在 "<500" 里就不会桥接，
                # 用户直接吃 400。这种 400 是"协议不对"，看一眼响应体就切桥；真正的请求错误仍透传。
                if (not needs_bridge and upstream_status == 400 and bridge_eligible
                        and pol.route in (ROUTE_NATIVE_OR_BRIDGE, ROUTE_BRIDGE)):
                    try:
                        peek = await asyncio.to_thread(response.read)
                    except Exception:
                        peek = b""
                    if protocol_unsupported_error(peek):
                        _log("[relay] 上游 400 协议不支持 → 切 chat 桥："
                             + peek[:160].decode(errors="replace"))
                        needs_bridge = True
                if bridge_eligible and needs_bridge:
                    if pol.route != ROUTE_NATIVE_OR_BRIDGE:
                        _log(f"[relay] auto-bridge new model {model} on {upstream_status} (策略表里没登记这个模型)")
                    else:
                        _log(f"[relay] bridge on {upstream_status} for chat-adapted model {model}")
                    fallback_now = True
            if fallback_now:
                if response is not None:
                    try:
                        response.close()
                    except Exception:
                        pass
                    response = None
                if messages_now:
                    bridged = await self._messages_bridge_attempt(
                        writer, parsed, model, path, headers, upstream, txn,
                        reason="messages-only model")
                    if bridged:
                        return
                    txn["status"], txn["bridge"] = 502, "messages-fallback-failed"
                    await self._send_error(
                        writer, 502,
                        f"Anthropic Messages fallback failed for {model} "
                        f"(Go gateway exposes this model only on /v1/messages)",
                    )
                    return
                chat_payload = _responses_request_to_chat(parsed)
                chat_body = json.dumps(chat_payload).encode()
                fwd_headers = [(k, v) for k, v in headers if k.lower() not in ("content-length", "accept-encoding")]
                chat_path = "/v1/chat/completions" if path.startswith("/v1") else "/chat/completions"
                chat_resp = await self._open_chat_upstream(chat_path, chat_body, fwd_headers, upstream, model)
                try:
                    chat_status = getattr(chat_resp, "status", None) or getattr(chat_resp, "code", 0) or 0
                    if chat_status >= 400:
                        err_text = ""
                        try:
                            err_text = (await asyncio.to_thread(chat_resp.read)).decode(errors="replace")[:300]
                        except Exception:
                            pass
                        # 2026-09-17：chat 也失败时再给 messages 一次机会（Anthropic-only 模型）
                        if await self._messages_bridge_attempt(
                                writer, parsed, model, path, headers, upstream, txn,
                                reason=f"chat {chat_status}"):
                            return
                        txn["status"], txn["bridge"] = 502, "chat-fallback-failed"
                        _log(f"[relay] responses->chat fallback FAILED model={model} "
                             f"upstream_status={upstream_status} chat_status={chat_status} err={err_text[:120]}")
                        await self._send_error(
                            writer, 502,
                            f"Go gateway /responses broken ({upstream_status}) and chat fallback failed "
                            f"({chat_status}) for {model}: {err_text}",
                        )
                        return
                    # 连续失败就指数退避（2026-09-23）：别每 5 分钟白试一次原生路径。
                    # 2026-09-24 修：策略=bridge 的模型（如 space-bunny、omen-alpha）根本没试原生
                    # （upstream_status=0），以前照样记一次"原生连续失败"并打日志 —— 数字一路涨、
                    # 日志误导排查。现在只有真试过原生才记账/打那行。
                    # 429 是瞬时限流，不该把模型记成"原生已坏"（否则接下来几分钟
                    # 全被误导去走同样被限流的 chat 桥 → 一串 502）。
                    if upstream_status and upstream_status != 429:
                        ttl = NATIVE_PROBES.note_failure(model)
                        _log(f"[relay] {model} 原生 /responses 连续失败 "
                             f"{NATIVE_PROBES.streak(model)} 次 → 接下来 {int(ttl)}s 直接走 chat 桥")
                    else:
                        _log(f"[relay] {model} 策略=bridge：直接走 chat 桥（不试原生，省一次注定失败的探测）")
                    txn["status"], txn["bridge"] = 200, "chat-fallback"
                    _log(f"[relay] responses->chat fallback engaged model={model} "
                         f"upstream_status={upstream_status} chat_status={chat_status}")
                    await self._send_chat_bridge(writer, chat_resp, parsed, model, txn)
                finally:
                    try:
                        chat_resp.close()
                    except Exception:
                        pass
                return
            # Sidecar: handle web_search calls from non-search models (mimo/glm etc.)
            # If the primary model called synthetic web_search, delegate to deepseek and synthesize tool result
            # 是否"需要边车"只问策略层（以前这句手写前缀名单，与别的 3 处重复）
            if not fallback_now and go_route and model and not has_native_search(model):
                # Peek at response body for web_search calls (only for JSON non-stream for now)
                try:
                    ctype = response.headers.get("Content-Type", "") if hasattr(response, "headers") else ""
                    if "application/json" in ctype and not response.headers.get("Content-Encoding"):
                        body_bytes = await asyncio.to_thread(response.read)
                        # Try to parse as JSON
                        try:
                            obj = json.loads(body_bytes.decode(errors="replace"))
                            # Check if output contains web_search function_call
                            has_ws = False
                            ws_query = None
                            ws_call_id = None
                            for item in obj.get("output", []):
                                if _is_web_search_tool_call(item):
                                    has_ws = True
                                    # Extract query from arguments
                                    args = item.get("arguments") or item.get("input") or "{}"
                                    try:
                                        args_obj = json.loads(args) if isinstance(args, str) else args
                                        ws_query = args_obj.get("query") or args_obj.get("q") or "news"
                                        ws_call_id = item.get("call_id") or item.get("id")
                                    except:
                                        ws_query = "news"
                                    break
                            if has_ws and ws_query:
                                _log(f"[relay] sidecar web_search detected model={model} query='{ws_query[:30]}', delegating to deepseek")
                                zen_key = os.environ.get("ZEN_API_KEY")
                                search_result = await _perform_web_search(ws_query, zen_key)
                                # Synthesize a new response that includes the search results as tool output
                                # Create a new output with the search results
                                search_output = {
                                    "type": "function_call_output",
                                    "call_id": ws_call_id,
                                    "output": search_result
                                }
                                # Also add a message with the results for the model to see in next turn
                                # For now, return a direct response with search results
                                synthetic = {
                                    "id": obj.get("id", "resp_" + uuid.uuid4().hex[:24]),
                                    "object": "response",
                                    "created_at": int(time.time()),
                                    "status": "completed",
                                    "model": model,
                                    "output": [
                                        {"id": "msg_" + uuid.uuid4().hex[:24], "type": "message", "status": "completed", "role": "assistant", "content": [{"type": "output_text", "text": f"Search results for '{ws_query}':\n{search_result}", "annotations": []}]},
                                        search_output
                                    ],
                                    "error": None,
                                    "usage": obj.get("usage")
                                }
                                body_bytes = json.dumps(synthetic).encode()
                                await self._write_head(writer, 200, [("Content-Type", "application/json")], len(body_bytes))
                                writer.write(body_bytes)
                                await writer.drain()
                                txn["response_started"] = True
                                txn["status"] = 200
                                txn["bridge"] = "web-search-sidecar"
                                # Close original response and return
                                try:
                                    response.close()
                                except:
                                    pass
                                return
                        except Exception as e:
                            _log(f"[relay] sidecar check failed: {e!r}")
                        # If not handled, fall through to normal send
                        # Need to restore response for normal handling - we already consumed it, so we need to recreate
                        # For now, just send the original body
                        await self._write_head(writer, getattr(response, "status", 200), list(response.headers.items()), len(body_bytes))
                        writer.write(body_bytes)
                        await writer.drain()
                        txn["response_started"] = True
                        txn["status"] = getattr(response, "status", 200)
                        return
                except Exception as e:
                    _log(f"[relay] sidecar outer failed: {e!r}")

            # For non-search models that called web_search via synthetic tool, handle the search here
            # This handles both direct and bridge cases where the model returns a web_search function_call
            # We need to check if the response is a web_search call and handle it via sidecar
            # For now, handle the simple case where the response is JSON with web_search
            try:
                ctype = response.headers.get("Content-Type", "") if hasattr(response, "headers") else ""
                if "application/json" in ctype and go_route and model and not has_native_search(model):
                    # Peek at response body for web_search
                    body_peek = await asyncio.to_thread(response.read)
                    # Restore response for normal handling if not web_search
                    # Check if it contains web_search
                    try:
                        obj_peek = json.loads(body_peek.decode(errors="replace"))
                        has_ws_call = any(item.get("name") == "web_search" for item in obj_peek.get("output", []) if item.get("type") == "function_call")
                        if has_ws_call:
                            # Extract query
                            ws_query = None
                            ws_call_id = None
                            for item in obj_peek.get("output", []):
                                if item.get("type") == "function_call" and item.get("name") == "web_search":
                                    args = item.get("arguments") or "{}"
                                    try:
                                        args_obj = json.loads(args) if isinstance(args, str) else args
                                        ws_query = args_obj.get("query") or "news"
                                        ws_call_id = item.get("call_id") or item.get("id")
                                    except:
                                        ws_query = "news"
                                    break
                            if ws_query:
                                _log(f"[relay] sidecar handling web_search for {model} query='{ws_query[:30]}'")
                                zen_key = os.environ.get("ZEN_API_KEY")
                                search_res = await _perform_web_search(ws_query, zen_key)
                                # Create a new response with search results
                                # The next turn from Codex will include the web_search call in history, but we can also
                                # directly return the search results as a tool output so the model can see them
                                # For now, synthesize a tool output and also a message
                                # We need to create a new request to the primary model with the search results injected
                                # Simplify: return the search results directly as a message
                                synthetic = {
                                    "id": obj_peek.get("id", "resp_" + uuid.uuid4().hex[:24]),
                                    "object": "response",
                                    "created_at": int(time.time()),
                                    "status": "completed",
                                    "model": model,
                                    "output": [
                                        {"id": "msg_" + uuid.uuid4().hex[:24], "type": "message", "status": "completed", "role": "assistant", "content": [{"type": "output_text", "text": f"Search results for '{ws_query}':\n{search_res[:WEB_SEARCH_INLINE_LIMIT]}", "annotations": []}]},
                                        {"type": "function_call_output", "call_id": ws_call_id, "output": search_res}
                                    ],
                                    "error": None,
                                    "usage": obj_peek.get("usage")
                                }
                                body_bytes = json.dumps(synthetic).encode()
                                await self._write_head(writer, 200, [("Content-Type", "application/json")], len(body_bytes))
                                writer.write(body_bytes)
                                await writer.drain()
                                txn["response_started"] = True
                                txn["status"] = 200
                                txn["bridge"] = "web-search-sidecar-response"
                                try:
                                    response.close()
                                except:
                                    pass
                                return
                        # Not a web_search call, need to restore response for normal handling
                        # Create a new response object with the body we consumed
                        class RestoredResponse:
                            def __init__(self, status, headers, body):
                                self.status = status
                                self.headers = headers
                                self._body = body
                                self._pos = 0
                            def read(self, n=-1):
                                if n == -1:
                                    ret = self._body[self._pos:]
                                    self._pos = len(self._body)
                                    return ret
                                ret = self._body[self._pos:self._pos+n]
                                self._pos += len(ret)
                                return ret
                            def close(self): pass
                        # Restore headers
                        headers = list(response.headers.items()) if hasattr(response, "headers") else []
                        response = RestoredResponse(getattr(response, "status", 200), {k: v for k, v in headers}, body_peek)
                    except Exception as e:
                        _log(f"[relay] sidecar web_search check failed: {e!r}")
                        # Restore for normal handling
                        class RestoredResponse2:
                            def __init__(self, status, headers, body):
                                self.status = status
                                self.headers = headers
                                self._body = body
                                self._pos = 0
                            def read(self, n=-1):
                                if n == -1:
                                    ret = self._body[self._pos:]
                                    self._pos = len(self._body)
                                    return ret
                                ret = self._body[self._pos:self._pos+n]
                                self._pos += len(ret)
                                return ret
                            def close(self): pass
                        headers = list(response.headers.items()) if hasattr(response, "headers") else []
                        response = RestoredResponse2(getattr(response, "status", 200), {k: v for k, v in headers}, body_peek)
            except Exception as e:
                _log(f"[relay] sidecar response handling failed: {e!r}")

            txn["response_started"] = True
            txn["status"] = getattr(response, "status", None) or getattr(response, "code", None)
            # 2026-09-20：Muse 空转兜底（narration-only turn）。是不是空转要读完整段响应才知道，
            # 所以重发只能在 _send_response 里做；这里把「拿同一份请求体重发一次」的能力传进去。
            stall_retry = None
            stall_guard_this_turn = pol.stall_guard
            if isinstance(model, str) and model.startswith("crouton-alpha"):
                # Crouton 的普通短回答可能是正常最终答复；只有持久目标续跑
                # 才启用“收到但不行动”的空转重试。
                stall_guard_this_turn = _request_has_goal_continuation(parsed)
            if (not fallback_now) and stall_guard_this_turn and _muse_flag("RELAY_MUSE_STALL_RETRY"):
                retry_base = bytes(body)

                async def stall_retry(attempt, _base=retry_base, _path=path, _headers=list(headers),
                                      _upstream=upstream, _method=method):
                    retry_body = _build_muse_retry_body(_base, attempt)
                    _log(f"[relay] muse stall retry #{attempt} model={model} bytes={len(retry_body)}")
                    return await self._open_upstream(_method, _path, retry_body, _headers, _upstream)
            # model 显式传进去：_last_model 是服务实例上的共享字段，并发请求会互相覆盖，
            # 用它的后果是"另一个模型的响应被按 Muse 规则改名/漏改名"。
            await self._send_response(writer, response, model=model, retry=stall_retry)
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass

    async def _turn_begin(self, reader, writer, txn):
        """读请求 → 准备（模型名兼容/注入/预算/历史拦截）→ 回传一个 turn；请求不合法返回 None。"""
        request_head = await self._read_head(reader)
        if request_head is None:
            return None
        request_line, incoming_headers, body_start = request_head
        method, path, _ = request_line.split(" ", 2)
        txn["method"], txn["path"] = method, path
        try:
            content_length = int(_header_value(incoming_headers, "content-length") or 0)
        except ValueError:
            await self._send_error(writer, 400, "invalid Content-Length")
            return None
        body = bytearray(body_start)
        while len(body) < content_length:
            chunk = await reader.read(min(IO_CHUNK_BYTES, content_length - len(body)))
            if not chunk:
                break
            body.extend(chunk)
        if len(body) < content_length:
            await self._send_error(writer, 400, "incomplete request body")
            return None
        parsed = None
        if body:
            try:
                parsed = json.loads(bytes(body))
            except json.JSONDecodeError:
                pass
        zen_changed = go_changed = False
        if isinstance(parsed, dict):
            body, zen_changed, go_changed = await self._prepare_parsed_request(parsed, body)
        model = parsed.get("model") if isinstance(parsed, dict) else None
        zen_route = isinstance(parsed, dict) and zen_changed
        go_route = isinstance(parsed, dict) and go_changed
        self._last_model = model
        txn["model"] = model or "-"
        txn["route"] = "go" if go_route else ("zen" if zen_route else "direct")
        _log(f"[relay] request {method} {path} model={model} body_bytes={len(body)} zen={zen_route} go={go_route}")
        # 2026-09-23：老 web_search_call 历史不再拦 400（换会话），由桥接层翻成
        # web_search 工具调用 + 诚实占位结果（chat/messages 桥各一处，见 _translate_history）。
        return {"method": method, "path": path, "body": body, "parsed": parsed,
                "model": model, "zen_route": zen_route, "go_route": go_route,
                "incoming_headers": incoming_headers}

    async def handle(self, reader, writer):
        response = None
        txn = {"t0": time.monotonic(), "method": "?", "path": "?", "model": "-",
               "route": "direct", "status": None, "bridge": None}
        try:
            turn = await self._turn_begin(reader, writer, txn)
            if turn is None:
                return
            # 探活专用：ensure-relay.sh 的 probe() 和 App 的 proxyResponds() 都 GET
            # /v1/models，只要求"有 HTTP 响应"。以前这里把它转发到上游，上游不可达时
            # 探活超时，watchdog 就会把"relay 活着但上游不通"误判成"relay 死了"并
            # 反复重启（连带 Codex 显示 Reconnecting）。本地直接回 401，与脚本注释一致。
            if turn["method"] == "GET" and turn["path"].rstrip("/").endswith("/v1/models"):
                await self._send_error(writer, 401, "missing api key")
                return
            await self._turn_execute(writer, turn, txn)
        except (ConnectionResetError, BrokenPipeError):
            txn["status"] = txn["status"] or 499
        except Exception as exc:
            _log(f"[relay] handler error: {exc!r}\n{__import__('traceback').format_exc()}")
            if not txn.get("response_started"):
                txn["status"] = 502
                # 2026-09-19：把底层异常类型带出去，Codex 里那句 502 才有信息量
                # （以前只有 "Upstream proxy request failed"，看不出是 TLS/DNS/超时还是别的）。
                await self._send_error(
                    writer, 502,
                    f"Upstream proxy request failed: {type(exc).__name__}: {str(exc)[:160]}",
                )
        finally:
            if txn["path"].endswith("/responses") or "/completions" in txn["path"] or "/messages" in txn["path"]:
                _log("[relay] txn {method} {path} model={model} route={route} "
                     "status={status} bridge={bridge} ms={ms}".format(
                         ms=int((time.monotonic() - txn["t0"]) * 1000), **{k: v for k, v in txn.items() if k != "t0"}))
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
