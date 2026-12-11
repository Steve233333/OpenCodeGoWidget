"""工具调用修正：JSON 参数修复、历史里的坏参数、input_ids、tool_required。"""

from __future__ import annotations

import json
import re

from .config import (
    _log,
)


def _sanitize_fc_args(args):
    """Ensure tool-call arguments are valid JSON object bytes (fault 21 insurance).

    Also normalizes whole-number floats to int: Muse via Zen/Go emits e.g.
    yield_time_ms 30000.0 / max_output_tokens 8000.0 while the Codex Rust
    executor parses integer params as u64 and rejects the call, which the
    model then retries forever. Healthy args pass through byte-identical.
    """
    try:
        json.loads(args)
        repaired = args
    except Exception:
        repaired = _repair_json_object_args(args)
        if not repaired:
            return args
    return _coerce_float_ints_in_args_str(repaired)


def _coerce_float_ints(obj):
    """Recursively convert whole-number floats to int, in place.

    Returns True if anything changed. True floats (0.5, 2.5...), strings,
    bools and out-of-int64-range values are left untouched (fail-safe).
    """
    changed = False
    if isinstance(obj, dict):
        items = obj.items()
    elif isinstance(obj, list):
        items = enumerate(obj)
    else:
        return False
    for key, value in items:
        if isinstance(value, float):
            if value.is_integer() and abs(value) < 2 ** 53:
                obj[key] = int(value)
                changed = True
        elif isinstance(value, (dict, list)):
            if _coerce_float_ints(value):
                changed = True
    return changed


def _coerce_float_ints_in_args_str(args):
    """Coerce whole-number floats to int inside a tool-call arguments JSON string.

    Response-path counterpart of the request-history repair: the parsed shape
    is what the Codex executor validates, so normalizing here (before the
    client ever sees the bytes) breaks the Muse float retry loop at the source.
    Fail-safe: returns the input unchanged when it is not a JSON object string
    or when nothing needs fixing (no log spam, byte-identical passthrough).
    """
    if not isinstance(args, str) or not args:
        return args
    try:
        obj = json.loads(args)
    except Exception:
        return args
    if not isinstance(obj, dict):
        return args
    try:
        if not _coerce_float_ints(obj):
            return args
    except Exception:
        return args
    try:
        fixed = json.dumps(obj, ensure_ascii=False)
    except Exception:
        return args
    _log("[relay] coerced float->int in tool-call arguments for Codex u64 params")
    return fixed


def _repair_json_object_args(s):
    """Repair tool-call arguments mangled by chat->responses adapters.

    2026-08-23: the Go gateway's streaming adapter for ox-alpha-free / glm-5.3
    drops the leading `{"` of function-call argument chunks, so Codex receives
    e.g. `cmd":"pwd"}` instead of `{"cmd":"pwd"}`. Non-streaming output is
    intact. Strategy: validate first (healthy args pass through untouched);
    then try structural candidates -- bare first key (`^[A-Za-z_]\\w*\\s*:`)
    gets a `{"` prefix, plus brace-prefix/suffix combinations. Returns the
    input unchanged when nothing valid is found (fail-safe).
    """
    if not isinstance(s, str) or not s.strip():
        return s
    try:
        if isinstance(json.loads(s), dict):
            return s
    except Exception:
        pass
    t = s.strip()
    prefixes = ["", "{"]
    suffixes = ["", "}"]
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*\"?\s*:", t):
        prefixes.insert(0, '{"')
    for p in prefixes:
        for x in suffixes:
            cand = p + t + x
            if cand == s:
                continue
            try:
                if isinstance(json.loads(cand), dict):
                    return cand
            except Exception:
                continue
    return s


def _fc_args_broken(args):
    if not isinstance(args, str) or args == "":
        return False
    try:
        return not isinstance(json.loads(args), dict)
    except Exception:
        return True


def _repair_history_args(args):
    """把回放历史里的 `arguments` 修成合法 JSON（2026-09-23）。

    上游（Go/Zen 网关）会直接 400：「`arguments` must be valid JSON」。而历史里真的会有坏值 ——
    实测本线程里就有 4 条：`proposed_plan` 的空串、`request_user_input` 被截断的 JSON、
    `write_stdin` 少半截的 JSON（都是某次工具调用没发完整留下的）。
    依次尝试：本来就合法 → 不动；补 `{"` 前缀；逐步补闭合符号；实在救不回来 → `{}`（丢这一条的参数，
    但比让整轮对话被上游拒掉强），并记一行日志。
    """
    if not isinstance(args, str):
        return args
    if not args.strip():
        return "{}"
    try:
        json.loads(args)
        return args
    except Exception:
        pass
    fixed = _repair_json_object_args(args)
    try:
        json.loads(fixed)
        return fixed
    except Exception:
        pass
    stripped = args.rstrip().rstrip(',').rstrip()          # 截断常见的尾逗号/半截冒号
    for base in (args, stripped):
        for suffix in ('"', '}', '"}', '"]}', '"}]}', '}]}}', '}}'):
            try:
                json.loads(base + suffix)
                return base + suffix
            except Exception:
                continue
    _log(f"[relay] unrecoverable history arguments, replaced with {{}}: {args[:60]!r}")
    return "{}"


def _coerce_arguments_to_string(args):
    """Turn any non-string `arguments` value into the JSON string the API wants.

    Codex usually stores `arguments` as a string, but history replayed after a
    model switch can carry the parsed object form (dict/list) — e.g. a chat
    bridge adapter that returned arguments as JSON instead of a JSON string.
    The Go/Zen validator rejects the whole turn before the model runs:

        Validation failed: input/200/arguments: must be string

    Dict/list are re-serialized; anything else (None, numbers, bools) becomes
    "{}" because a tool call cannot carry positional or empty parameters.
    """
    if isinstance(args, dict):
        try:
            return json.dumps(args, ensure_ascii=False)
        except Exception:
            return "{}"
    if isinstance(args, list):
        try:
            return json.dumps(args, ensure_ascii=False)
        except Exception:
            return "{}"
    return "{}"


# Tool-call item types and their matching output types.
_CALL_TO_OUTPUT_TYPE = {
    "function_call": "function_call_output",
    "custom_tool_call": "custom_tool_call_output",
    "local_shell_call": "local_shell_call_output",
    "computer_call": "computer_call_output",
}
_OUTPUT_TO_CALL_TYPE = {v: k for k, v in _CALL_TO_OUTPUT_TYPE.items()}

# 用户中途点停止后，调用没有结果；补一条如实的占位输出，保持历史自洽。
_ORPHAN_CALL_OUTPUT = "Tool call was interrupted before producing output."


def _pair_orphan_tool_calls(parsed):
    """Keep tool calls and outputs paired (2026-12-11).

    Two faults from replayed history, both rejected by Go/Zen:

    * 用户中途停止，assistant 已经发出 `function_call`，但对应的
      `function_call_output` 从未产生 → `Missing function_call_output for
      call_id 'call_x'`；
    * 历史裁剪/桥接把调用丢了，只剩输出 → `No matching function call for
      call_id 'call_x'`。

    Fix: 给没有输出的调用补一条如实占位输出（紧跟在调用之后），把找不到
    调用的孤立输出删掉。只在 zen/go 路由调用；成对的历史保持原样。

    2026-12-11 补充：线程 fork / 历史重放可能把同一个 call_id 的调用塞进来
    两次，而输出只有一份 —— 集合判断会以为"已配对"，上游却按出现次数配对，
    仍然报第二条缺输出。所以先去重（同类型同 call_id 只留第一条）。
    """
    input_items = parsed.get("input") if isinstance(parsed, dict) else None
    if not isinstance(input_items, list):
        return False

    changed = False

    # ① 去重：fork/replay 出来的重复 call / output 只保留第一份。
    seen = set()
    deduped = []
    for idx, item in enumerate(input_items):
        if isinstance(item, dict):
            itype = item.get("type")
            call_id = item.get("call_id")
            if (isinstance(call_id, str) and call_id
                    and (itype in _CALL_TO_OUTPUT_TYPE or itype in _OUTPUT_TO_CALL_TYPE)):
                key = (itype, call_id)
                if key in seen:
                    changed = True
                    _log(f"[relay] dropped duplicate {itype} at input/{idx} "
                         f"(call_id={call_id})")
                    continue
                seen.add(key)
        deduped.append(item)
    if changed:
        input_items[:] = deduped

    calls = {}      # output_type -> {call_id}
    outputs = {}    # output_type -> {call_id}
    for item in input_items:
        if not isinstance(item, dict):
            continue
        itype = item.get("type")
        call_id = item.get("call_id")
        if not isinstance(call_id, str) or not call_id:
            continue
        if itype in _CALL_TO_OUTPUT_TYPE:
            calls.setdefault(_CALL_TO_OUTPUT_TYPE[itype], set()).add(call_id)
        elif itype in _OUTPUT_TO_CALL_TYPE:
            outputs.setdefault(itype, set()).add(call_id)

    kept = []
    for idx, item in enumerate(input_items):
        if not isinstance(item, dict):
            kept.append(item)
            continue
        itype = item.get("type")
        call_id = item.get("call_id")
        if itype in _OUTPUT_TO_CALL_TYPE and isinstance(call_id, str) and call_id:
            if call_id not in calls.get(itype, set()):
                changed = True
                _log(f"[relay] dropped orphan {itype} at input/{idx} "
                     f"(call_id={call_id})")
                continue
        kept.append(item)
        if (itype in _CALL_TO_OUTPUT_TYPE and isinstance(call_id, str) and call_id
                and call_id not in outputs.get(_CALL_TO_OUTPUT_TYPE[itype], set())):
            out_type = _CALL_TO_OUTPUT_TYPE[itype]
            kept.append({"type": out_type, "call_id": call_id,
                         "output": _ORPHAN_CALL_OUTPUT})
            changed = True
            _log(f"[relay] added missing {out_type} after input/{idx} "
                 f"(call_id={call_id})")
    if changed:
        input_items[:] = kept
    return changed


# Tool-call item types that require a string call_id in the Responses schema.
_CALL_ID_REQUIRED_TYPES = frozenset({
    "function_call", "function_call_output",
    "custom_tool_call", "custom_tool_call_output",
    "local_shell_call", "local_shell_call_output",
    "computer_call", "computer_call_output",
})


def _drop_call_idless_tool_items(parsed):
    """Drop tool items that have no usable `call_id` (2026-12-10).

    Codex injects internal agent outputs — e.g.
    `{"type":"function_call_output","name":"goal_objective",
      "namespace":"agent","output":"..."}` — that carry no `call_id`.  The
    Responses validator requires one, so replaying such an item kills the
    whole turn before the model runs:

        Validation failed: input/2044: must have required property 'call_id'

    These items have no originating call to attach to, so dropping them from
    the upstream request loses nothing (the text is already in the thread).
    Note: `mcp_call` is deliberately excluded — it uses `id`, not `call_id`.
    """
    input_items = parsed.get("input") if isinstance(parsed, dict) else None
    if not isinstance(input_items, list):
        return False
    kept = []
    changed = False
    for idx, item in enumerate(input_items):
        if isinstance(item, dict) and item.get("type") in _CALL_ID_REQUIRED_TYPES:
            call_id = item.get("call_id")
            if not isinstance(call_id, str) or not call_id.strip():
                changed = True
                _log(f"[relay] dropped {item.get('type')} at input/{idx} "
                     f"without call_id (name={item.get('name')!r})")
                continue
        kept.append(item)
    if changed:
        input_items[:] = kept
    return changed


def _normalize_fc_args_history(parsed):
    """Repair broken assistant function_call arguments in replayed history.

    Same root cause as _repair_json_object_args: sessions that ran while the
    upstream adapter was dropping `{"` carry malformed arguments items; the
    model imitates its own malformed history when they are replayed verbatim.
    Whole-number floats are coerced to int for the same imitation reason
    (Muse re-emits yield_time_ms 30000.0 seen in its own history).

    Non-string arguments are a separate fault (2026-12-10): switching models
    mid-thread replays items whose arguments arrived as an object, and the
    Go/Zen validator answers `input/N/arguments: must be string`.  Coerce
    those to JSON strings before the type check so every call site benefits.

    Only zen/go routes call this; healthy history is left byte-identical.
    """
    input_items = parsed.get("input") if isinstance(parsed, dict) else None
    if not isinstance(input_items, list):
        return False
    changed = False
    for idx, item in enumerate(input_items):
        if not isinstance(item, dict) or "arguments" not in item:
            continue
        args = item["arguments"]
        if not isinstance(args, str):
            fixed = _coerce_arguments_to_string(args)
            item["arguments"] = fixed
            changed = True
            _log(f"[relay] coerced non-string arguments at input/{idx} "
                 f"({type(args).__name__}) to JSON string for upstream")
            args = fixed
        if item.get("type") != "function_call":
            continue
        fixed = _repair_history_args(args)              # 合法 JSON 是上游硬要求（截断/空串都会 400）
        if fixed != args:
            item["arguments"] = fixed
            changed = True
        args = item["arguments"]
        if isinstance(args, str):
            coerced = _coerce_float_ints_in_args_str(args)
            if coerced != args:
                item["arguments"] = coerced
                changed = True
    if changed:
        _log("[relay] repaired malformed function_call arguments in zen/go request history")
    return changed


def _normalize_function_call_outputs(parsed):
    """Turn non-string tool outputs into the string the Go/Zen gateway accepts.

    Codex's `view_image` returns its screenshot as a modern Responses content
    array (`function_call_output.output = [{type: input_image, ...}]`).  The
    opencode.ai Go/Zen validator only accepts a plain string there, so replaying
    the history dies before the model runs:

        Validation failed: input/14/output: must be string; ...

    Dropping the image would make the model blind, so keep the text in the
    output and move image parts into a synthetic user message right after the
    whole tool-result group.  That is the same shape a user-attached screenshot
    uses, which the gateway accepts.  Only zen/go routes call this; strings pass
    untouched.

    2026-12-11: the message MUST come after the *entire* run of tool outputs.
    Parallel calls (`call A, call B, call C, out A, out B, out C`) are validated
    as a group; a user message inserted between `out A` and `out B` makes the
    gateway stop pairing and answer `Missing function_call_output for call_id
    'B'`.  So images are buffered and flushed only when the group ends.
    """
    if not isinstance(parsed, dict):
        return False
    input_items = parsed.get("input")
    if not isinstance(input_items, list):
        return False
    changed = False
    out = []
    pending_images = []

    def flush_images():
        if pending_images:
            out.append({"type": "message", "role": "user",
                        "content": list(pending_images)})
            pending_images.clear()

    for item in input_items:
        if (not isinstance(item, dict)
                or item.get("type") not in ("function_call_output", "custom_tool_call_output")
                or isinstance(item.get("output"), str)):
            # 已转好的输出仍属于同一个工具结果组，不能在这里插图片消息。
            if not (isinstance(item, dict) and item.get("type") in (
                    "function_call_output", "custom_tool_call_output")):
                flush_images()
            out.append(item)
            continue
        output = item.get("output")
        parts = output if isinstance(output, list) else [output]
        texts, images, skipped = [], [], []
        for part in parts:
            if isinstance(part, str):
                texts.append(part)
                continue
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype in ("input_text", "output_text", "text"):
                text = part.get("text")
                if isinstance(text, str):
                    texts.append(text)
            elif ptype in ("input_image", "image_url"):
                url = part.get("image_url")
                if isinstance(url, dict):
                    url = url.get("url")
                if isinstance(url, str) and url:
                    kept = {"type": "input_image", "image_url": url}
                    if isinstance(part.get("detail"), str):
                        kept["detail"] = part["detail"]
                    images.append(kept)
                else:
                    skipped.append("input_image")
            else:
                skipped.append(str(ptype or "unknown"))
        text = "\n".join(t for t in texts if t).strip()
        if images:
            marker = "[image attached in the next message]"
            text = f"{text}\n{marker}".strip() if text else marker
        elif skipped and not text:
            text = "[tool output omitted: unsupported content]"
        new_item = dict(item)
        new_item["output"] = text
        out.append(new_item)
        pending_images.extend(images)
        changed = True
    flush_images()
    if changed:
        parsed["input"] = out
        _log("[relay] moved non-string tool output (view_image) into a user image message for zen/go")
    return changed


def _sanitize_input_ids(parsed):
    """Fix Zen/Go gateway 400 for store=false reasoning expiry.

    Codex can emit rs_ IDs joined with ':' (e.g. 'rs_aaa:rs_bbb') when reasoning
    summaries are replayed. OpenAI accepts it; opencode.ai Go/Zen gateway validates
    id as ^[a-zA-Z0-9_-]+$ and rejects ':' with 400, or with 'Referenced reasoning
    item ... was not found or has expired' when the encrypted reasoning item has
    expired (store=false). The safest fix for those gateways is to drop the item.

    2026-10-15: reasoning items are no longer in scope here — _normalize_reasoning_history
    strips their id/encrypted_content outright because the gateway never persists
    items with store=false, so any replayed reasoning id is unresolvable. This
    filter now only catches other item types carrying compound ':' or rs_ ids.
    """
    input_items = parsed.get("input")
    if not isinstance(input_items, list):
        return False
    orig_len = len(input_items)

    def _drop(it):
        if not (isinstance(it, dict) and isinstance(it.get("id"), str)):
            return False
        return ":" in it["id"] or it["id"].startswith("rs_")

    filtered = [it for it in input_items if not _drop(it)]
    if len(filtered) != orig_len:
        parsed["input"] = filtered
        _log(f"[relay] dropped {orig_len - len(filtered)} input item(s) with compound ':' "
             f"or rs_ prefix in id for Zen/Go store=false 400")
        return True
    return False


def _normalize_reasoning_history(parsed):
    """Make replayed reasoning items valid Responses input history.

    Two live measurements (2026-10-15, opencode.ai Go gateway, store=false):

    1. `content` must be empty.  Third-party adapters persist the visible
       reasoning as a `reasoning_text` array, and GPT rejects it with
       `array_above_max_length` ("Expected an array with maximum length 0").
       The text is folded into `summary_text` instead.
    2. `id` and `encrypted_content` must go.  The gateway never persists items
       when `store` is false, so a replayed id can never resolve ("Item with id
       'rs_...' not found"), and the `encrypted_content` third-party providers
       write is a short placeholder that GPT rejects with
       `invalid_encrypted_content`.  Measured on gpt-6-luna, gpt-5.6-luna,
       deepseek-v4.1-flash, muse-spark-1.3, mimo-v2.6-pro, glm-5.3, kimi-k3 and
       space-bunny: summary-only is 200 on all eight, id+encrypted_content is a
       400 on the two GPT models.

    Items that end up with no summary at all carry nothing to replay and are
    dropped.  Only the outgoing request is touched; rollout files are untouched.
    """
    input_items = parsed.get("input") if isinstance(parsed, dict) else None
    if not isinstance(input_items, list):
        return False
    changed = False
    kept = []
    for item in input_items:
        if not isinstance(item, dict) or item.get("type") != "reasoning":
            kept.append(item)
            continue

        original = item
        item = dict(item)
        summary_parts = []
        summary = item.get("summary")
        if isinstance(summary, str):
            if summary.strip():
                summary_parts.append(summary.strip())
        elif isinstance(summary, list):
            for part in summary:
                if isinstance(part, dict):
                    text = part.get("text")
                    if isinstance(text, str) and text.strip():
                        summary_parts.append(text.strip())
        content = item.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") in ("reasoning_text", "summary_text"):
                    text = part.get("text")
                    if isinstance(text, str) and text.strip():
                        summary_parts.append(text.strip())
        elif isinstance(content, str) and content.strip():
            summary_parts.append(content.strip())

        summary_parts = list(dict.fromkeys(summary_parts))
        for key in ("content", "signature", "id", "encrypted_content"):
            item.pop(key, None)
        item["summary"] = [{"type": "summary_text", "text": text}
                           for text in summary_parts]
        if not summary_parts:
            # Nothing replayable (no id, no encrypted state, no text) -> drop.
            changed = True
            continue
        if item != original:
            changed = True
        kept.append(item)
    if changed:
        parsed["input"] = kept
        _log("[relay] normalized incompatible reasoning history for Responses replay")
    return changed


# item type -> required id prefix.  Measured against the live gateway (2026-10-15):
#   function_call / function_call_output       -> "fc"
#   custom_tool_call / custom_tool_call_output -> "ctc" / "ctco"
#   reasoning                                  -> "rs"
# Codex writes UUID ids for some items, and the apply_patch response rewrite turns a
# `fc_...` call into a `custom_tool_call` while keeping the old id, so a cross-model
# replay hit "Expected an ID that begins with 'ctc'".  Re-prefixing keeps the item's
# identity instead of dropping it.
_INPUT_ID_PREFIX = {
    "function_call": "fc",
    "function_call_output": "fc",
    "custom_tool_call": "ctc",
    "custom_tool_call_output": "ctco",
    "reasoning": "rs",
    "message": "msg",
    "tool_search_call": "tsc",
    "tool_search_output": "tso",
}


def _normalize_input_item_ids(parsed):
    """Re-prefix replayed input item ids to the prefix their item type requires."""
    input_items = parsed.get("input") if isinstance(parsed, dict) else None
    if not isinstance(input_items, list):
        return False
    changed = 0
    for item in input_items:
        if not isinstance(item, dict):
            continue
        prefix = _INPUT_ID_PREFIX.get(item.get("type"))
        rid = item.get("id")
        if not prefix or not isinstance(rid, str) or not rid:
            continue
        if rid.startswith(prefix) and ":" not in rid:
            continue
        # Keep the tail so ids stay traceable; only the leading marker changes.
        # ":rs_a:rs_b" (Codex compound ids) collapses to its first segment, and a
        # stale foreign marker ("fc_x" -> "ctc_x") is stripped instead of stacked.
        tail = rid.split(":", 1)[0]
        for known in ("fc", "fco", "ctc", "ctco", "rs", "msg", "tsc", "tso"):
            if tail == known or tail.startswith(known + "_"):
                tail = tail[len(known):].lstrip("_")
                break
        item["id"] = prefix + "_" + tail if tail else prefix
        changed += 1
    if changed:
        _log(f"[relay] re-prefixed {changed} replayed input item id(s) for Responses validation")
    return bool(changed)


def _fix_tool_required(parsed):
    """Fix Zen/Go gateway 400 for strict JSON-schema validation.

    OpenAI strict mode requires every key in `properties` to appear in
    `required` (and `additionalProperties: false`). Codex emits `list_threads`
    with `properties:{limit:{...}}` but `required:[]`, which Luna/Muse reject
    with 400 'Missing limit'. Patch only that case; previous generalized
    patch made shell's optional `budget/workdir/timeout` required and broke
    Muse (loop on integer budget).
    """
    tools = parsed.get("tools")
    if not isinstance(tools, list):
        return False
    changed = False
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        for holder in (tool, tool.get("function") if isinstance(tool.get("function"), dict) else None):
            if not isinstance(holder, dict):
                continue
            params = holder.get("parameters")
            if not isinstance(params, dict):
                continue
            props = params.get("properties")
            if not isinstance(props, dict) or not props:
                continue
            # Only patch the known strict case: `limit` missing
            if "limit" not in props:
                continue
            req = params.get("required")
            if not isinstance(req, list):
                # Keep original required if missing, but ensure limit is present
                # Most tools have required = ["limit"] or [], we set to ["limit"]
                if "limit" in props:
                    params["required"] = ["limit"]
                    changed = True
            else:
                if "limit" not in req:
                    req.append("limit")
                    changed = True
    if changed:
        _log("[relay] patched tool required[] to include limit for Zen/Go strict 400")
    return changed


# ---------------------------------------------------------------------------
# MiMo 原生 XML 工具调用（2026-09-23，抄 opencodex #5611/#5637 的作业）
#
# 实测（本机 9/22 的会话记录里真漏过）：MiMo 有自己的工具调用语法，网关没能把它转成
# function_call，就把这段 markup 当正文吐出来了 ——
#   <tool_call><function=write_stdin><parameter=session_id>77397</parameter>
#   <parameter=chars>x</parameter></tool_call>
# 形态还可能残缺（网关不补 </function>、多了孤立的 </parameter>），解析器要容错，
# 解析不出来就把原文当普通文本（宁可漏一次修补，也不能把正文吃掉）。
# ---------------------------------------------------------------------------
MIMO_TOOL_CALL_OPEN = "<tool_call>"

_MIMO_FUNCTION_RE = re.compile(r"<function\s*=\s*([A-Za-z_][\w.\-]*)>|<function\s+name\s*=\s*\"([^\"]+)\"\s*>")
_MIMO_PARAM_RE = re.compile(
    r"<parameter\s*=\s*([A-Za-z_][\w.\-]*)\s*>(.*?)</parameter>"
    r"|<parameter\s+name\s*=\s*\"([^\"]+)\"\s*>(.*?)</parameter>",
    re.S,
)


def _coerce_param_value(raw, want_type):
    """按调用方给的 schema 类型转一下（工具参数写在请求的 tools 里，别靠名字猜）。"""
    text = raw.strip()
    if want_type == "integer":
        try:
            return int(text)
        except ValueError:
            return text
    if want_type == "number":
        try:
            return float(text)
        except ValueError:
            return text
    if want_type == "boolean":
        if text.lower() in ("true", "false"):
            return text.lower() == "true"
        return text
    return raw          # string / 未知类型：原样，注意不要 strip（chars 里的空格有意义）


def parse_mimo_tool_markup(text, tool_param_types=None):
    """把正文里的 MiMo XML 工具调用摘出来。

    返回 (clean_text, calls)：
      clean_text = 去掉 markup 之后的可见正文；
      calls      = [{"id": None, "name": ..., "args": <JSON 字符串>}]（与 chat 的 tool_calls 同形状）。
    `tool_param_types` 形如 {"write_stdin": {"session_id": "integer", ...}}，来自请求里的 tools；
    没给就全部当字符串（宁可不猜）。
    """
    if not isinstance(text, str) or MIMO_TOOL_CALL_OPEN not in text:
        return text, []
    clean = []
    calls = []
    cursor = 0
    while True:
        start = text.find(MIMO_TOOL_CALL_OPEN, cursor)
        if start < 0:
            clean.append(text[cursor:])
            break
        end = text.find("</tool_call>", start)
        if end < 0:
            # 没有闭合：整段留在正文里（交给流式那层按超时/上限决定，静态解析不猜）
            clean.append(text[cursor:])
            break
        block = text[start + len(MIMO_TOOL_CALL_OPEN):end]
        m = _MIMO_FUNCTION_RE.search(block)
        if not m:
            clean.append(text[cursor:end + len("</tool_call>")])
            cursor = end + len("</tool_call>")
            continue
        name = m.group(1) or m.group(2)
        args = {}
        for pm in _MIMO_PARAM_RE.finditer(block):
            key = pm.group(1) or pm.group(3)
            raw = pm.group(2) if pm.group(2) is not None else pm.group(4)
            want = ((tool_param_types or {}).get(name) or {}).get(key)
            args[key] = _coerce_param_value(raw if raw is not None else "", want)
        clean.append(text[cursor:start])
        calls.append({"id": None, "name": name, "args": json.dumps(args, ensure_ascii=False)})
        cursor = end + len("</tool_call>")
    clean_text = "".join(clean)
    if calls:
        _log(f"[relay] MiMo XML 工具调用已从正文摘出 {len(calls)} 个：{[c['name'] for c in calls]}")
    return clean_text, calls


def mimo_markup_hold_len(text):
    """流式用：正文尾巴是不是"可能是 <tool_call> 的开头"，是就返回要扣住几个字符。

    例：尾巴 "<tool" → 3；"<tool_call>xx" 里含完整开标签 → 0（那由块扫描处理）。
    """
    if not text:
        return 0
    max_len = min(len(text), len(MIMO_TOOL_CALL_OPEN) - 1)
    for n in range(max_len, 0, -1):
        if MIMO_TOOL_CALL_OPEN.startswith(text[-n:]):
            return n
    return 0


def find_mimo_block(text):
    """流式用：找一个**完整**的 `<tool_call>…</tool_call>` 块。

    返回 (start, end, name, args_json) 或 None。
    """
    if not isinstance(text, str):
        return None
    start = text.find(MIMO_TOOL_CALL_OPEN)
    if start < 0:
        return None
    end = text.find("</tool_call>", start)
    if end < 0:
        return None
    block = text[start + len(MIMO_TOOL_CALL_OPEN):end]
    m = _MIMO_FUNCTION_RE.search(block)
    if not m:
        return None
    name = m.group(1) or m.group(2)
    return (start, end + len("</tool_call>"), name, block)
