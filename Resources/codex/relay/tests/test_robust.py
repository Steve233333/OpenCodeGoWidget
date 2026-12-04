#!/usr/bin/env python3
"""鲁莽性/混沌测试 - 覆盖 relay 全量边界和异常路径.
Run: python3 tests/test_robust.py [--verbose]
No network required, all local fuzz.
"""
import importlib.util
import json
import os
import sys
import random
import string
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location("vp", os.path.join(ROOT, "relay.py"))
vp = importlib.util.module_from_spec(spec)
sys.modules["vp"] = vp
spec.loader.exec_module(vp)

PASS, FAIL, SKIP = [], [], []
VERBOSE = "--verbose" in sys.argv

def check(name, fn):
    try:
        fn()
        PASS.append(name)
        print(f"  PASS {name}")
        if VERBOSE:
            pass
    except AssertionError as e:
        FAIL.append((name, f"ASSERT: {e}"))
        print(f"  FAIL {name}: {e!r}")
        if VERBOSE:
            import traceback; traceback.print_exc()
    except Exception as e:
        FAIL.append((name, f"EXC: {e!r}"))
        print(f"  FAIL {name}: {e!r}")
        if VERBOSE:
            import traceback; traceback.print_exc()

def _rand_str(n=20, charset=None):
    charset = charset or string.ascii_letters + string.digits + "-_./:;[]{}"
    return "".join(random.choice(charset) for _ in range(n))

# ---------- 1. _responses_request_to_chat 鲁莽输入 ----------

def t_chat_none_input():
    for bad in [None, "", 123, {}, [], {"input": None}, {"input": 999}]:
        out = vp._responses_request_to_chat(bad if isinstance(bad, dict) else {"input": bad} if bad is not None else {})
        assert isinstance(out["messages"], list)

def t_chat_malformed_items():
    req = {"model": "mimo-v2.5", "input": [
        None, "string", 123,
        {"type": "message", "role": "user"},  # no content
        {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": None}]},
        {"type": "message", "role": "user", "content": "not-a-list-but-string"},
        {"type": "function_call", "name": "", "arguments": None},
        {"type": "function_call_output", "output": {"nested": {"a": 1}}},
        {"type": "reasoning", "summary": []},  # should be dropped
        {"type": "web_search_call", "action": {"type": "web_search"}},
    ]}
    out = vp._responses_request_to_chat(req)
    assert isinstance(out["messages"], list)
    # should not raise, even with completely broken items

def t_chat_huge_input():
    # 500 messages, each huge text 10k
    items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "x"*10000}]} for _ in range(100)]
    req = {"model": "glm-5.3-go", "input": items}
    out = vp._responses_request_to_chat(req)
    assert len(out["messages"]) == 100

def t_chat_image_variants():
    # data url, http url, missing url, dict url
    cases = [
        {"type": "input_image", "image_url": "data:image/png;base64,abc"},
        {"type": "input_image", "image_url": {"url": "https://example.com/a.png"}},
        {"type": "input_image", "image_url": ""},
        {"type": "input_image", "image_url": None},
        {"type": "input_image"},  # no url
        {"type": "image_url", "image_url": "data:image/png;base64,xxx"},
        {"type": "input_text", "text": ""},
    ]
    req = {"model": "mimo-v2.5", "input": [{"type": "message", "role": "user", "content": cases}]}
    out = vp._responses_request_to_chat(req)
    # should not crash, may produce 1-2 parts
    assert "messages" in out

def t_chat_tools_weird():
    for tools in [
        None, [], "not-a-list",
        [{"type": "function", "name": "", "parameters": None}],
        [{"type": "function", "function": {"name": "a"}}],
        [{"type": "web_search", "name": "search"}],
        [{"type": "function", "name": "shell", "parameters": {"type": "object", "properties": {"a": {"type": "string"}}}}, {"type": "function", "name": "shell2"}],
    ]:
        req = {"model": "mimo-v2.5", "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]}], "tools": tools}
        out = vp._responses_request_to_chat(req)
        assert isinstance(out, dict)

def t_chat_tool_choice_variants():
    for choice in [None, "auto", "none", "required", "invalid_choice", "", 123]:
        req = {"model": "mimo-v2.5", "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]}], "tools": [{"type": "function", "name": "a", "parameters": {}}], "tool_choice": choice}
        out = vp._responses_request_to_chat(req)
        assert out["tool_choice"] in ("auto", "none", "required")

def t_chat_reasoning_clamp_weird():
    # unknown effort, empty, alias
    for effort in [None, "", "unknown_effort", "minimal", "ultra", "none", "super_high", 123]:
        req = {"model": "mimo-v2.5-go", "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]}], "reasoning": {"effort": effort}}
        out = vp._responses_request_to_chat(req)
        # should not crash, may have reasoning_effort or not
        assert isinstance(out, dict)

def t_chat_multi_tool_merge_stress():
    # 20 parallel tool calls in history should merge into one assistant message with 20 calls
    items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "go"}]}]
    for i in range(20):
        items.append({"type": "function_call", "call_id": f"c{i}", "name": "shell", "arguments": '{"a":1}'})
    req = {"model": "mimo-v2.5", "input": items}
    out = vp._responses_request_to_chat(req)
    # should have user + assistant with 20 calls
    assert len(out["messages"]) == 2
    assert len(out["messages"][1]["tool_calls"]) == 20

# ---------- 2. _content_parts_to_chat 边界 ----------

def t_content_parts_edge():
    assert vp._content_parts_to_chat(None) is None
    assert vp._content_parts_to_chat("") == ""
    assert vp._content_parts_to_chat([]) is None
    assert vp._content_parts_to_chat([{"type": "unknown", "text": "hi"}]) is None
    # mixed valid + invalid
    out = vp._content_parts_to_chat([{"type": "input_text", "text": "a"}, {"type": "input_image", "image_url": "data:image/png;base64,xxx"}, None])
    assert isinstance(out, list) and len(out) == 2

# ---------- 3. Go/Zen 重写 鲁莽 ----------

def t_go_zen_rewrite_fuzz():
    cases = [None, "", "mimo-v2.5", "mimo-v2.5-go", "mimo-v2.5-zen", "-go", "go", "mimo-v2.5-go-go", "ox-alpha-go", "ox-alpha", "X-PREVIEW-F-FREE-zen", "grok-4.6-go", "deepseek-v4-flash-go", "123", "   mimo-v2.5-go  "]
    for m in cases:
        parsed = {"model": m}
        try:
            vp._rewrite_go_model(parsed)
            vp._rewrite_zen_model(parsed)
        except Exception as e:
            assert False, f"rewrite crash on {m!r}: {e}"
        assert isinstance(parsed["model"], (str, type(None)))

def t_go_alias_correctness():
    p = {"model": "ox-alpha-go"}
    vp._rewrite_go_model(p)
    assert p["model"] == "ox-alpha-free", p
    p = {"model": "ox-alpha-zen"}
    vp._rewrite_zen_model(p)
    # Zen alias ox-alpha -> x-preview-f-free
    assert p["model"] == "x-preview-f-free", p
    p = {"model": "longcat-2.5-preview-free-go"}
    vp._rewrite_go_model(p)
    assert p["model"] == "longcat-2.5", p
    p = {"model": "hy4-flash-free-go"}
    vp._rewrite_go_model(p)
    assert p["model"] == "hy4-flash", p
    for old, new in (
        ("beam-free-go", "beam-contributor"),
        ("longcat-2.0-go", "longcat-2.5"),
        ("longcat-2.5-free-go", "longcat-2.5"),
        ("step-5-preview-go", "step-5"),
        ("gemini-4-argon-contributor-go", "gemini-4-argon"),
    ):
        p = {"model": old}
        vp._rewrite_go_model(p)
        assert p["model"] == new, (old, p)


def t_beam_verbosity_clamped_to_medium():
    p = {"model": "beam-contributor", "text": {"verbosity": "low", "format": {"type": "text"}}}
    assert vp._normalize_verbosity_for_model(p) is True
    assert p["text"]["verbosity"] == "medium", p
    assert p["text"]["format"] == {"type": "text"}, p
    p = {"model": "beam-contributor", "text": {"verbosity": "medium"}}
    assert vp._normalize_verbosity_for_model(p) is False, p
    p = {"model": "glm-5.3", "text": {"verbosity": "low"}}
    assert vp._normalize_verbosity_for_model(p) is False, p
    assert p["text"]["verbosity"] == "low", p
    p = {"model": "beam-contributor", "text": {"verbosity": "high"}, "verbosity": "low"}
    assert vp._normalize_verbosity_for_model(p) is True
    assert p["text"]["verbosity"] == "medium" and p["verbosity"] == "medium", p

# ---------- 4. _parse_chat_stream_chunks 鲁莽 ----------

def t_parse_stream_malformed():
    # empty, no data, only [DONE], truncated json, invalid base64
    for raw in [
        b"",
        b"data: [DONE]\n\n",
        b"data: not-json\n\n",
        b"data: {\"choices\": [{\"delta\": {\"content\": null}}]}\n\n",
        b"data: {\"choices\": [{\"delta\": {\"content\": 123}}]}\n\n",
        b": comment\n\n",
        b"event: delta\ndata: {\"choices\":[]}\n\n",
        b"data: {\"choices\": [{\"delta\": {\"tool_calls\": [{\"index\": \"not-int\"}]}}]}\n\n",
        b"data: {\"usage\": {\"prompt_tokens\": 1}}\n\n",
    ]:
        text, calls, reason, usage = vp._parse_chat_stream_chunks(raw)
        assert isinstance(text, str)
        assert isinstance(calls, list)

def t_parse_stream_huge():
    # 1k chunks
    parts = []
    for _ in range(1000):
        parts.append(b'data: {"choices": [{"delta": {"content": "a"}}]}\n\n')
    raw = b"".join(parts) + b'data: {"choices": [{"finish_reason": "stop"}]}\n\n'
    text, calls, reason, usage = vp._parse_chat_stream_chunks(raw)
    assert len(text) == 1000

# ---------- 5. _sanitize / _repair 混沌 ----------

def t_sanitize_fuzz():
    cases = [
        '', '   ', 'not json', '{"a":1', '{"a":1,}', 'cmd":"pwd"}', '{"cmd":"pwd"}', '{"a":1, "b":2}', '[]', '123', 'null',
        '{"cmd": "echo \\"hi\\""}', '{"a": "b", "c":}',
        _rand_str(500), '{"' + _rand_str(100) + '}',
    ]
    for s in cases:
        out = vp._sanitize_fc_args(s)
        assert isinstance(out, str)
        # if it returns something, attempt to see it doesn't crash on json.loads downstream
        try:
            json.loads(out)
        except:
            pass
        # repair should not crash
        rep = vp._repair_json_object_args(s)
        assert isinstance(rep, str)

def t_repair_edge():
    assert vp._repair_json_object_args('cmd":"pwd"}') == '{"cmd":"pwd"}'
    assert vp._repair_json_object_args('{"a":1}') == '{"a":1}'
    assert vp._repair_json_object_args('') == ''
    assert vp._repair_json_object_args(None) is None or isinstance(vp._repair_json_object_args(None), str)

# ---------- 6. Translator 混沌 ----------

def t_translator_order_chaos():
    tr = vp.ChatBridgeTranslator("mimo-v2.5-go", byte_budget=1024*1024)
    tr.on_created()
    # random interleaving of content, reasoning, tool calls
    for _ in range(100):
        r = random.random()
        if r < 0.4:
            tr.on_content_delta(_rand_str(5))
        elif r < 0.6:
            tr.on_reasoning_delta(_rand_str(5))
        elif r < 0.8:
            idx = random.randint(0,3)
            tr.on_tool_delta(idx, f"call_{idx}_{_rand_str(2)}", "shell", _rand_str(10))
        else:
            # empty
            tr.on_content_delta("")
            tr.on_reasoning_delta("")
    tail = tr.on_finish("stop", {"prompt_tokens": 1, "completion_tokens": 1})
    assert b"response.completed" in tail

def t_translator_budget_panic():
    tr = vp.ChatBridgeTranslator("glm-5.3-go", byte_budget=10)  # tiny
    tr.on_created()
    out = b""
    for _ in range(5):
        chunk = tr.on_content_delta("x"*20)
        if chunk:
            out += chunk
        if tr.finished:
            break
    assert tr.truncated or tr.finished
    # on_finish is idempotent, so check combined buffer contains terminal
    tail = tr.on_finish("stop", None)
    combined = out + tail
    assert b"incomplete" in combined or b"completed" in combined

def t_translator_duplicate_tool_index():
    tr = vp.ChatBridgeTranslator("mimo-v2.5")
    tr.on_created()
    tr.on_tool_delta(0, "call_1", "shell", '{"a":')
    tr.on_tool_delta(0, None, None, '1}')
    tr.on_tool_delta(0, "call_1_dup", "shell2", '{"b":2}')  # same index, different name should be ignored second name
    tail = tr.on_finish("tool_calls", None)
    assert b"function_call" in tail

def t_translator_on_chat_frame_malformed():
    tr = vp.ChatBridgeTranslator("mimo-v2.5")
    tr.on_created()
    malformed_frames = [
        b"not a sse frame",
        b"data: not-json\n\n",
        b"data: {\"choices\": null}\n\n",
        b"data: {\"choices\": [{\"delta\": null}]}\n\n",
        b"data: {\"choices\": [{\"delta\": {\"content\": [123]}}]}\n\n",
        b"data: {\"choices\": [{\"delta\": {\"tool_calls\": \"not-a-list\"}}]}\n\n",
        b"data: [DONE]\n\n",
        b"",
    ]
    for f in malformed_frames:
        out = tr.on_chat_frame(f)
        assert isinstance(out, bytes)
    tail = tr.on_finish(None, None)
    assert b"response.completed" in tail

def t_translator_tool_broken_args():
    tr = vp.ChatBridgeTranslator("ox-alpha-free")
    tr.on_created()
    # feed broken JSON args like installer historically produced
    tr.on_tool_delta(0, "c1", "shell", 'cmd":"pwd"}')
    tail = tr.on_finish("tool_calls", None)
    assert b"cmd" in tail

# ---------- 7. synthetic web_search 注入 鲁莽 ----------
# 2026-09-05: t_strip_web_search_fuzz 退役（_strip 已删）；同等输入矩阵改测注入函数不断言崩溃

def t_synthetic_web_search_fuzz():
    for model in [None, "", "mimo-v2.5", "deepseek-v4-flash", "gpt-5.6-luna", "muse-spark-1.2", "omen-alpha", "unknown-model", "ox-alpha-free"]:
        for tools in [None, [], [{"type": "web_search"}], [{"type": "function", "name": "a"}], [{"type": "web_search"}, {"type": "function", "name": "b"}], "not-a-list"]:
            parsed = {"model": model, "tools": tools}
            orig_has_ws = isinstance(tools, list) and any(isinstance(t, dict) and t.get("type") == "web_search" for t in tools)
            # go_route random
            try:
                vp._inject_synthetic_web_search(parsed, model, go_route=random.choice([True, False]))
            except Exception as e:
                assert False, f"synth crash {model} {tools}: {e}"
            # 不变量：原生模型的 web_search 不应被替换（仅当 tools 本来就是 list 才断言）
            if orig_has_ws and model in ("deepseek-v4-flash", "gpt-5.6-luna", "muse-spark-1.2"):
                assert {"type": "web_search"} in (parsed.get("tools") or []), f"native stripped {model}"

def t_normalize_web_search_call_fuzz():
    cases = [
        {"input": None},
        {"input": []},
        {"input": [{"type": "web_search_call", "action": None}]},
        {"input": [{"type": "web_search_call", "action": {"type": "web_search", "queries": None}}]},
        {"input": [{"type": "web_search_call", "action": {"type": "search", "query": ""}}]},
        {"input": [{"type": "web_search_call", "action": {"type": "unknown", "query": "hi"}}]},
        {"input": [{"type": "web_search_call", "search_query": "hello"}]},
        {"input": [{"type": "message", "role": "user", "content": []}]},
    ]
    for p in cases:
        out = vp._normalize_web_search_call(p)
        assert isinstance(out, bool)

def t_sanitize_input_ids_fuzz():
    # rs_ with colon should be dropped
    parsed = {"input": [
        {"type": "message", "id": "rs_abc:rs_def", "role": "user"},
        {"type": "message", "id": "msg_123", "role": "user"},
        {"type": "message", "id": "rs_single", "role": "user"},
        None, "string",
    ]}
    vp._sanitize_input_ids(parsed)
    # should have dropped 2 (colon and rs_)
    assert len(parsed["input"]) == 2 or len(parsed["input"]) <= 3

def _assert_reasoning_replay_valid(items):
    """实测（2026-10-15，网关 store=false）：reasoning 必须只剩 summary。

    带 id -> "Item with id 'rs_…' not found"；带 encrypted_content -> GPT 报
    invalid_encrypted_content；带 content -> array_above_max_length。
    八个模型上 summary-only 都是 200，所以这三样都必须摘掉。
    """
    for item in items:
        if not isinstance(item, dict) or item.get("type") != "reasoning":
            continue
        assert "content" not in item, item
        assert "signature" not in item, item
        assert "id" not in item, item
        assert "encrypted_content" not in item, item
        summary = item.get("summary", [])
        assert isinstance(summary, list), item
        assert all(isinstance(part, dict) and part.get("type") == "summary_text"
                   and isinstance(part.get("text"), str) for part in summary), item

def t_reasoning_history_gpt_input158_shape():
    """GPT 6 Luna 的 input[158] 同形状：content 必须翻进 summary_text。"""
    parsed = {"model": "gpt-6-luna-go", "input": [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
        {"type": "reasoning", "id": "rs_158", "summary": [],
         "content": [{"type": "reasoning_text", "text": "先核对请求历史"}],
         "encrypted_content": None, "signature": "provider-signature"},
    ]}
    assert vp._normalize_reasoning_history(parsed) is True
    reasoning = parsed["input"][1]
    assert reasoning["summary"] == [{"type": "summary_text", "text": "先核对请求历史"}]
    _assert_reasoning_replay_valid(parsed["input"])

def t_reasoning_history_non_rs_id_gets_reprefixed():
    """实测上游：reasoning.id 不以 rs 开头直接 400 invalid_value；现在由统一前缀校正补 rs_。"""
    parsed = {"model": "gpt-6-luna-go", "input": [
        {"type": "reasoning", "id": "reason_smoke", "summary": [],
         "content": [{"type": "reasoning_text", "text": "t"}]},
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
    ]}
    assert vp._normalize_reasoning_history(parsed) is True
    assert "id" not in parsed["input"][0]
    assert parsed["input"][0]["summary"] == [{"type": "summary_text", "text": "t"}]
    _assert_reasoning_replay_valid(parsed["input"])
    _assert_input_item_ids_valid(parsed["input"])

def t_reasoning_history_normalizes_all_gpt_models():
    """GPT 家族走同一个公共清洗口；5.6/6 Luna 及未来 gpt-* 不各写规则。"""
    for model in ("gpt-5.6-luna-go", "gpt-6-luna-go", "gpt-7-future-go"):
        parsed = {"model": model, "stream": True, "input": [
            {"type": "reasoning", "id": "reasoning_1", "summary": [],
             "content": [{"type": "reasoning_text", "text": "old provider thinking"}],
             "signature": "opaque"},
            {"type": "message", "role": "user",
             "content": [{"type": "input_text", "text": "hello"}]},
        ]}
        __import__("asyncio").run(vp.RequestPipelineMixin()._prepare_parsed_request(parsed, b""))
        _assert_reasoning_replay_valid(parsed["input"])
        _assert_input_item_ids_valid(parsed["input"])
        assert "old provider thinking" in json.dumps(parsed["input"], ensure_ascii=False)

def t_reasoning_history_native_vs_bridge_policy():
    """管线顺序 + 策略分流：原生模型保留 reasoning，chat 桥模型照旧丢弃。

    2026-10-15：原来的"看到 rs_ 就丢"规则对 GPT 是错的 —— gpt-5.6/6 luna 走原生
    Responses，rs_ 正是它要的形状，丢光等于每次切模型都丢整段推理历史。
    """
    for model in ("gpt-5.6-luna-go", "gpt-6-luna-go"):
        # 原生：三种 id 形态都要留下，且都是合法 rs_ 前缀、无 content/signature
        for label, rsid in (("rs", "rs_1"), ("rs-colon", "rs_a:rs_b"),
                            ("reason", "reasoning_1"), ("uuid", "uuid-1234")):
            parsed = {"model": model, "stream": True, "input": [
                {"type": "reasoning", "id": rsid, "summary": [],
                 "content": [{"type": "reasoning_text", "text": "thinking"}],
                 "signature": "sig"},
                {"type": "message", "role": "user",
                 "content": [{"type": "input_text", "text": "hi"}]},
            ]}
            __import__("asyncio").run(vp.RequestPipelineMixin()._prepare_parsed_request(parsed, b""))
            items = [i for i in parsed["input"] if i.get("type") == "reasoning"]
            assert len(items) == 1, (model, label, items)
            assert items[0]["summary"] == [
                {"type": "summary_text", "text": "thinking"}], (model, label, items)
            _assert_reasoning_replay_valid(parsed["input"])
            _assert_input_item_ids_valid(parsed["input"])
    # 桥接族同样保留 summary-only（实测 mimo/glm/space-bunny 都接受 200），
    # 但绝不能带 id / encrypted_content —— 那才是 "expired reasoning" 400 的来源。
    for model in ("mimo-v2.6-pro-go", "glm-5.3-go", "space-bunny-go", "deepseek-v4.1-flash-go"):
        parsed = {"model": model, "stream": True, "input": [
            {"type": "reasoning", "id": "rs_1", "summary": [],
             "content": [{"type": "reasoning_text", "text": "thinking"}]},
            {"type": "message", "role": "user",
             "content": [{"type": "input_text", "text": "hi"}]},
        ]}
        __import__("asyncio").run(vp.RequestPipelineMixin()._prepare_parsed_request(parsed, b""))
        items = [i for i in parsed["input"] if i.get("type") == "reasoning"]
        assert len(items) == 1, (model, items)
        assert "id" not in items[0] and "encrypted_content" not in items[0], (model, items)
        _assert_reasoning_replay_valid(parsed["input"])

def t_reasoning_history_drops_unverifiable_state():
    """带 opaque encrypted_content 的条目只留 summary；纯加密无文字的条目整条丢弃。"""
    parsed = {"input": [
        {"type": "reasoning", "id": "rs_enc", "summary": [],
         "content": [], "encrypted_content": "opaque-state", "signature": "drop-me"},
        {"type": "reasoning", "id": "rs_summary", "summary": [
            {"type": "summary_text", "text": "existing"}],
         "content": [{"type": "reasoning_text", "text": "extra"}]},
    ]}
    assert vp._normalize_reasoning_history(parsed) is True
    # 只有加密态、没有可见文字 -> 没有任何可回放内容，整条丢弃
    assert [i["type"] for i in parsed["input"]] == ["reasoning"]
    assert [p["text"] for p in parsed["input"][0]["summary"]] == ["existing", "extra"]
    _assert_reasoning_replay_valid(parsed["input"])

def t_reasoning_history_empty_items():
    """没有可见文字、只剩 id 或加密态的条目一律丢弃（网关 store=false 无法解析）。"""
    parsed = {"input": [
        {"type": "reasoning", "summary": [], "content": [], "signature": "x"},
        {"type": "reasoning", "id": "rs_keep", "summary": []},
        {"type": "reasoning", "summary": [], "encrypted_content": "keep-state"},
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
    ]}
    assert vp._normalize_reasoning_history(parsed) is True
    assert [item["type"] for item in parsed["input"]] == ["message"]

def t_reasoning_history_cross_model_replay():
    for model in ("deepseek-v4.1-flash-go", "mimo-v2.6-pro-go", "gpt-6-luna-go"):
        parsed = {"model": model, "input": [
            {"type": "reasoning", "id": "rs_cross", "summary": [],
             "content": [{"type": "reasoning_text", "text": "cross-model state"}],
             "signature": "signed-by-other-provider"},
            {"type": "message", "role": "user",
             "content": [{"type": "input_text", "text": "continue"}]},
        ]}
        vp._normalize_reasoning_history(parsed)
        _assert_reasoning_replay_valid(parsed["input"])
        chat = vp._responses_request_to_chat(parsed)
        assert chat["messages"] == [{"role": "user", "content": "continue"}]

def _assert_input_item_ids_valid(items):
    """上游实测（2026-10-15）：id 前缀由条目类型决定，不是 id 原本长什么样。
    function_call/function_call_output -> fc；custom_tool_call -> ctc；
    custom_tool_call_output -> ctco；reasoning -> rs；message -> msg。
    """
    prefix_by_type = {
        "function_call": "fc", "function_call_output": "fc",
        "custom_tool_call": "ctc", "custom_tool_call_output": "ctco",
        "reasoning": "rs", "message": "msg",
        "tool_search_call": "tsc", "tool_search_output": "tso",
    }
    for item in items:
        if not isinstance(item, dict):
            continue
        want = prefix_by_type.get(item.get("type"))
        rid = item.get("id")
        if want and isinstance(rid, str) and rid:
            assert rid.startswith(want), (item.get("type"), rid, want)


def t_input_item_ids_reprefixed_by_type():
    """真机事故 input[2522].id 'fc_…' 期望 'ctc'：apply_patch 改写留下了旧前缀。"""
    parsed = {"model": "gpt-6-luna-go", "input": [
        {"type": "reasoning", "id": "b68f6c28-978e-4ea6-9d45-642b6b580a85", "summary": [],
         "content": [{"type": "reasoning_text", "text": "thinking"}]},
        {"type": "function_call", "id": "fc_dd7f8c3b", "call_id": "c1",
         "name": "exec_command", "arguments": "{}"},
        {"type": "function_call_output", "id": "fco_01a11977", "call_id": "c1", "output": "ok"},
        {"type": "custom_tool_call", "id": "fc_dd7f8c3b", "call_id": "c2",
         "name": "apply_patch", "input": "*** Begin Patch"},
        {"type": "custom_tool_call_output", "id": "ctco_01a11977", "call_id": "c2", "output": "ok"},
        {"type": "message", "id": "msg_01a116aa", "role": "user",
         "content": [{"type": "input_text", "text": "hi"}]},
    ]}
    assert vp._normalize_input_item_ids(parsed) is True
    ids = {i["type"]: i["id"] for i in parsed["input"] if isinstance(i, dict) and "id" in i}
    assert ids["custom_tool_call"].startswith("ctc_"), ids
    assert not ids["reasoning"].startswith("rs_rs_"), ids
    assert not ids["custom_tool_call"].startswith("ctc_fc_"), ids
    assert ids["custom_tool_call_output"].startswith("ctco_"), ids
    assert ids["reasoning"].startswith("rs_"), ids
    assert ids["function_call"].startswith("fc_"), ids
    # 实测 fco_ 原样通过（上游只要求以 fc 开头），所以不该被改写成 fc_fco_
    assert ids["function_call_output"] == "fco_01a11977", ids
    assert ids["message"].startswith("msg_"), ids
    _assert_input_item_ids_valid(parsed["input"])


def t_input_item_ids_tool_search_prefixes():
    """真机复放命中：tool_search_call 的 UUID id 期望 'tsc'、输出期望 'tso'。"""
    parsed = {"input": [
        {"type": "tool_search_call", "id": "def647da-5587-4909-bf34-807d8e02948c",
         "call_id": "call_a", "execution": "client", "arguments": {"query": "web search"}},
        {"type": "tool_search_output", "id": "01a11adc-8230-7ec0-ae1b-646f4bfb6e07",
         "call_id": "call_a", "tools": []},
        {"type": "tool_search_call", "id": "tsc_ok", "call_id": "c", "execution": "client"},
        {"type": "tool_search_output", "id": "tso_ok", "call_id": "c", "tools": []},
    ]}
    assert vp._normalize_input_item_ids(parsed) is True
    ids = [i["id"] for i in parsed["input"]]
    assert ids[0] == "tsc_def647da-5587-4909-bf34-807d8e02948c", ids
    assert ids[1] == "tso_01a11adc-8230-7ec0-ae1b-646f4bfb6e07", ids
    assert ids[2] == "tsc_ok", ids            # 幂等：合法 id 不动
    assert ids[3] == "tso_ok", ids
    _assert_input_item_ids_valid(parsed["input"])


def t_input_item_ids_idempotent_and_compound():
    """合法 id 原样不动（幂等）；Codex 复合 id "rs_a:rs_b" 取首段并补正确前缀。"""
    parsed = {"input": [
        {"type": "function_call", "id": "fc_ok", "name": "x", "arguments": "{}"},
        {"type": "custom_tool_call", "id": "ctc_ok", "name": "apply_patch", "input": "x"},
        {"type": "reasoning", "id": "rs_a:rs_b", "summary": []},
        {"type": "function_call", "id": "uuid-1234", "name": "y", "arguments": "{}"},
        {"type": "message", "role": "user", "content": "no id"},
    ]}
    vp._normalize_input_item_ids(parsed)
    ids = [i.get("id") for i in parsed["input"] if isinstance(i, dict)]
    assert ids[0] == "fc_ok", ids
    assert ids[1] == "ctc_ok", ids
    assert ids[2] == "rs_a", ids          # 复合 id "rs_a:rs_b" 取首段 rs_a
    assert ids[3] == "fc_uuid-1234", ids
    assert ids[4] is None, ids
    assert vp._normalize_input_item_ids(parsed) is False, "第二次必须幂等"


def t_input_item_ids_fuzz():
    """随机 id 形状不许崩，且处理后一定满足类型前缀规则。"""
    kinds = ["fc", "ctc", "ctco", "fco", "rs", "msg", "uuid", "", "with:colon", "tool_00"]
    types = ["function_call", "function_call_output", "custom_tool_call",
             "custom_tool_call_output", "reasoning", "message"]
    for _ in range(60):
        items = []
        for _ in range(random.randint(1, 6)):
            t = random.choice(types)
            rid = random.choice(kinds) + "_" + _rand_str(4)
            item = {"type": t, "id": rid}
            if t == "message":
                item["role"] = "user"
                item["content"] = "hi"
            items.append(item)
        parsed = {"input": items}
        try:
            vp._normalize_input_item_ids(parsed)
        except Exception as exc:
            assert False, f"crash on {items}: {exc}"
        _assert_input_item_ids_valid(parsed["input"])


def t_input_item_ids_applied_for_every_upstream():
    """公共入口：非 Go/Zen 路由（官方直连等）也必须校正 id 前缀。"""
    parsed = {"model": "gpt-6-luna-go", "stream": True, "input": [
        {"type": "custom_tool_call", "id": "fc_dd7f8c3b", "call_id": "c2",
         "name": "apply_patch", "input": "*** Begin Patch"},
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
    ]}
    __import__("asyncio").run(vp.RequestPipelineMixin()._prepare_parsed_request(parsed, b""))
    _assert_input_item_ids_valid(parsed["input"])


# 2026-09-23：t_intercept_unsupported_history_fuzz 退役（400 拦截已删，改翻译）。
# 下面这批测试锁的是新行为：历史里的 web_search_call 必须被翻成工具调用 + 诚实占位结果。

def t_web_search_query_of_fallback():
    assert vp.web_search_query_of({"action": {"queries": ["q1", "q2"]}}) == "q1"
    assert vp.web_search_query_of({"action": {"queries": []}, "search_query": "sq"}) == "sq"
    assert vp.web_search_query_of({"action": {"query": "aq"}}) == "aq"
    assert vp.web_search_query_of({"action": {"type": "search"}}) == "search"
    assert vp.web_search_query_of({"action": None}) == "search"
    assert vp.web_search_query_of({}) == "search"
    assert vp.web_search_query_of(None) == "search"
    assert vp.web_search_query_of({"action": {"queries": [None, "ok"]}}) == "ok"
    # 空白串不算查询词，继续往后兜底
    assert vp.web_search_query_of({"action": {"queries": ["   "], "query": "q"}}) == "q"
    assert vp.web_search_query_of({"action": {"queries": "not-a-list"}, "search_query": " s "}) == " s "

def t_web_search_call_id_fallback():
    assert vp.web_search_call_id({"id": "ws_1", "call_id": "ws_x"}) == "ws_1"
    assert vp.web_search_call_id({"call_id": "ws_x"}) == "ws_x"
    assert vp.web_search_call_id({"id": ""}).startswith("call_ws_")
    assert vp.web_search_call_id(None).startswith("call_ws_")

def t_web_search_history_chat_bridge():
    req = {"model": "mimo-v2.6-flash-go", "stream": False, "input": [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "换壳教程"}]},
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "web_search_call", "id": "ws_1", "status": "completed",
         "action": {"type": "search", "query": "iPhone 12 mini 换壳", "queries": ["iPhone 12 mini 换壳"]}},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "答案"}]},
    ], "tools": [{"type": "function", "name": "shell", "parameters": {"type": "object", "properties": {}}}]}
    out = vp._responses_request_to_chat(req)
    msgs = out["messages"]
    assert msgs[0]["role"] == "user"
    call_msg = msgs[1]
    assert call_msg["role"] == "assistant" and call_msg["content"] is None
    call = call_msg["tool_calls"][0]
    assert call["id"] == "ws_1" and call["type"] == "function"
    assert call["function"]["name"] == "web_search"
    assert json.loads(call["function"]["arguments"]) == {"query": "iPhone 12 mini 换壳"}
    tool_msg = msgs[2]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "ws_1"
    assert "iPhone 12 mini 换壳" in tool_msg["content"] and "结果未保留" in tool_msg["content"]
    # 回放过搜索调用就必须有对应工具声明（否则上游认为调用了未声明的工具）
    names = [t["function"]["name"] for t in out["tools"]]
    assert names.count("web_search") == 1, names
    # 幂等：已经声明过就不重复
    req2 = dict(req, tools=[{"type": "function", "name": "web_search",
                             "parameters": {"type": "object", "properties": {}}}])
    out2 = vp._responses_request_to_chat(req2)
    assert [t["function"]["name"] for t in out2["tools"]].count("web_search") == 1


def t_bridged_agent_message_and_tool_history_chat_bridge():
    """Strict native converters reject empty assistant content in tool history.
    The chat bridge must preserve a child task and use null assistant content."""
    for model in ("beam-contributor-go", "iceman-contributor-free-go"):
        req = {
            "model": model,
            "input": [
                {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "rules"}]},
                {"type": "agent_message", "content": [{"type": "input_text", "text": "run the queue"}]},
                {"type": "reasoning", "summary": []},
                {"type": "function_call", "call_id": "call_1", "name": "exec_command", "arguments": '{"cmd":"pwd"}'},
                {"type": "function_call_output", "call_id": "call_1", "output": "/tmp"},
                {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "continue"}]},
            ],
        }
        msgs = vp._responses_request_to_chat(req)["messages"]
        assert msgs[0] == {"role": "system", "content": "rules"}, (model, msgs)
        assert msgs[1] == {"role": "user", "content": "run the queue"}, (model, msgs)
        assert msgs[2]["role"] == "assistant" and msgs[2]["content"] is None, (model, msgs)
        assert msgs[2]["tool_calls"][0]["id"] == "call_1", (model, msgs)
        assert msgs[3]["role"] == "tool" and msgs[3]["content"] == "/tmp", (model, msgs)
        assert msgs[4] == {"role": "user", "content": "continue"}, (model, msgs)


def t_web_search_history_chat_consecutive():
    # 连续两条搜索 → 一条 assistant 带 2 个 tool_calls + 紧随两条 tool 结果
    items = [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "go"}]},
        {"type": "web_search_call", "id": "ws_1", "action": {"type": "search", "queries": ["a"]}},
        {"type": "web_search_call", "id": "ws_2", "action": {"type": "search", "queries": ["b"]}},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "ok"}]},
    ]
    out = vp._responses_request_to_chat({"model": "mimo-v2.5", "input": items})
    msgs = out["messages"]
    assert len(msgs) == 5, msgs
    assert [c["id"] for c in msgs[1]["tool_calls"]] == ["ws_1", "ws_2"]
    assert [m["tool_call_id"] for m in msgs[2:4]] == ["ws_1", "ws_2"]
    assert msgs[4] == {"role": "assistant", "content": "ok"}
    # 搜索连击不能吞掉后面的 function_call（两种 call 各自成格）
    items.append({"type": "function_call", "call_id": "fc_1", "name": "shell", "arguments": '{"a":1}'})
    msgs2 = vp._responses_request_to_chat({"model": "mimo-v2.5", "input": items})["messages"]
    assert msgs2[-1]["tool_calls"][0]["id"] == "fc_1"

def t_web_search_history_messages_bridge():
    req = {"model": "union-alpha", "stream": False, "input": [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "q"}]},
        {"type": "web_search_call", "id": "ws_1", "action": {"type": "search", "queries": ["hello"]}},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "答案"}]},
    ]}
    out = vp._responses_request_to_messages(req)
    msgs = out["messages"]
    assert msgs[0]["role"] == "user"
    tool_use = msgs[1]["content"][0]
    assert tool_use["type"] == "tool_use" and tool_use["name"] == "web_search"
    assert tool_use["id"] == "ws_1" and tool_use["input"] == {"query": "hello"}
    tool_result = msgs[2]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "ws_1"
    assert "hello" in tool_result["content"]
    assert [t["name"] for t in out["tools"]] == ["web_search"]
    assert "input_schema" in out["tools"][0]

def t_history_replay_stats_reasoning():
    # reasoning 仍不回放，但必须计数（以前是静默丢弃）
    items = [
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
        {"type": "reasoning", "id": "rs_2", "summary": []},
    ]
    msgs, stats = vp._bridges_chat._translate_history(items)
    assert stats["dropped_reasoning"] == 2 and stats["web_search_replayed"] == 0
    assert len(msgs) == 1 and msgs[0]["role"] == "user"
    msgs2, stats2 = vp._bridges_messages._translate_history(items, [])
    assert stats2["dropped_reasoning"] == 2 and len(msgs2) == 1

def t_web_search_history_fuzz():
    for _ in range(100):
        items = []
        for _ in range(random.randint(1, 8)):
            kind = random.choice(["message", "web_search_call", "reasoning", "function_call",
                                  "function_call_output", "unknown_xyz"])
            if kind == "message":
                items.append({"type": "message", "role": random.choice(["user", "assistant", "developer"]),
                              "content": [{"type": "input_text", "text": _rand_str(8)}]})
            elif kind == "web_search_call":
                items.append({"type": "web_search_call",
                              "action": random.choice([None, {"type": "search", "queries": ["a"]},
                                                       {"type": "search", "query": "b"},
                                                       {"type": "search", "queries": []}])})
            else:
                items.append({"type": kind})
        req = {"model": random.choice(["mimo-v2.6-flash-go", "glm-5.3-go", "union-alpha", None]),
               "input": items, "tools": random.choice([None, [], [{"type": "function", "name": "shell"}]]), }
        try:
            chat = vp._responses_request_to_chat(req)
            _msgs, stats = vp._bridges_chat._translate_history(items)
            _msgs2, stats2 = vp._bridges_messages._translate_history(items, [])
        except Exception as e:
            assert False, f"history translation crash {items}: {e}"
        assert isinstance(chat["messages"], list)
        assert stats["web_search_replayed"] == stats2["web_search_replayed"]
        assert stats["dropped_reasoning"] == stats2["dropped_reasoning"]


def t_search_result_cleaning_removes_anthropic_markup():
    raw = """
Search results for '北京天气':
<anthropic:function_calls>
<anthropic:invoke name="web_search">
<anthropic:parameter name="query">北京天气</anthropic:parameter>
</anthropic:invoke>
</anthropic:function_calls>
Title: 北京天气
URL: https://www.weather.com.cn/weather/101010100.shtml
Highlights: 今天北京最高温 17°C，最低温 7°C。
"""
    cleaned = vp._clean_search_result(raw)
    assert "anthropic:" not in cleaned
    assert "function_calls" not in cleaned
    assert "今天北京最高温 17°C" in cleaned
    assert "https://www.weather.com.cn/" in cleaned
    assert vp._search_result_is_usable(cleaned)


def t_search_result_rejects_refusals_and_tool_traces():
    refusal = "我无法进行实时网络搜索，因此不能为你抓取并总结北京今天天气。"
    markup_only = (
        "<anthropic:function_calls><anthropic:invoke name=\"web_search\">"
        "<anthropic:parameter name=\"query\">北京天气</anthropic:parameter>"
        "</anthropic:invoke></anthropic:function_calls>"
    )
    assert not vp._search_result_is_usable(refusal)
    assert not vp._search_result_is_usable(markup_only)
    assert not vp._search_result_is_usable("")
    assert not vp._search_result_is_usable(None)


def t_mcp_search_response_parser_json_and_sse():
    json_body = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"content": [{"type": "text", "text": "Title: x\nURL: https://example.com"}]},
    })
    sse_body = (
        "event: message\n"
        "data: " + json.dumps({
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"content": [{"type": "text", "text": "Title: y\nURL: https://example.org"}]},
        }) + "\n"
    )
    assert vp._parse_mcp_search_response(json_body) == "Title: x\nURL: https://example.com"
    assert vp._parse_mcp_search_response(sse_body) == "Title: y\nURL: https://example.org"
    assert vp._parse_mcp_search_response("{bad json") is None


def t_bodylimit_under_limit_untouched():
    """2026-09-30：没超限就一个字都不许改。"""
    os.environ["RELAY_MAX_BODY_MB"] = "10"
    try:
        parsed = {"input": [{"type": "message", "role": "user",
                             "content": [{"type": "input_text", "text": "hi"}]}]}
        assert vp.shed_oversized_history(parsed, 100, "m") is None
        assert vp.shed_oversized_history(parsed, 10 * 1024 * 1024, "m") is None  # 正好等于上限
    finally:
        os.environ.pop("RELAY_MAX_BODY_MB", None)


def t_bodylimit_sheds_oldest_images():
    """超限时按时间丢最老的图片，保住最新的几张（上游 ~48MB 会随机 413）。"""
    os.environ["RELAY_MAX_BODY_MB"] = "1"
    try:
        big = "data:image/png;base64," + "A" * 400_000      # 每张约 0.4MB
        items = []
        for i in range(6):
            items.append({"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": f"看图 {i}"},
                {"type": "input_image", "image_url": big},
            ]})
        parsed = {"model": "deepseek-v4.1-flash-go", "input": items}
        body = len(json.dumps(parsed).encode())
        out = vp.shed_oversized_history(parsed, body, "deepseek-v4.1-flash-go")
        assert out is not None, "超限必须动手"
        assert len(out) <= 1024 * 1024, f"减完还超：{len(out)} > 1MB"
        kept = [p for it in items for p in it["content"]
                if isinstance(p, dict) and p.get("type") in ("input_image", "image_url", "output_image")]
        # 「最近 2 条的图留到最后」只是偏好：还不够就继续丢，但最新那张永远保留
        assert 1 <= len(kept) < 6, f"应丢掉了若干旧图，实际留下 {len(kept)} 张"
        assert items[-1]["content"][1].get("type") == "input_image", "最新一张被误丢"
        # 被丢的位置留下占位文字
        texts = [p.get("text", "") for it in items for p in it["content"]
                 if isinstance(p, dict) and p.get("type") == "input_text"]
        assert any("省略" in t for t in texts), "丢弃处应留占位说明"
    finally:
        os.environ.pop("RELAY_MAX_BODY_MB", None)


def t_bodylimit_keeps_recent_two_items_images():
    """只超一点点时，丢的应该全是"最近 2 条之外"的老图 —— 视觉迭代靠的就是当前这张截图。"""
    os.environ["RELAY_MAX_BODY_MB"] = "1"
    try:
        big = "data:image/png;base64," + "C" * 400_000
        items = [{"type": "message", "role": "user",
                  "content": [{"type": "input_image", "image_url": big}]} for _ in range(6)]
        parsed = {"input": items}
        body = len(json.dumps(parsed).encode())          # 约 2.4MB：比上限多 1.4MB
        out = vp.shed_oversized_history(parsed, body, "m")
        assert out is not None
        kinds = [it["content"][0]["type"] for it in items]
        assert kinds[-2:] == ["input_image", "input_image"], f"最近两条的图被误丢：{kinds}"
        assert kinds[:4] == ["input_text"] * 4, f"应只丢老图：{kinds}"
    finally:
        os.environ.pop("RELAY_MAX_BODY_MB", None)


def t_bodylimit_sheds_view_image_outputs():
    """2026-09-30：view_image 的结果是 function_call_output.output 里的【列表形态】input_image
    （真实会话里 58 条、26MB）。只认消息里的图片会漏掉它 —— 这条锁住"两种形态都要认"，
    并且替换后必须还是列表（网关只认数组时不至于翻车）。"""
    os.environ["RELAY_MAX_BODY_MB"] = "1"
    try:
        big = "data:image/png;base64," + "B" * 400_000
        items = [{"type": "function_call_output", "call_id": f"c{i}",
                  "output": [{"type": "input_image", "image_url": big}]} for i in range(6)]
        parsed = {"input": items}
        body = len(json.dumps(parsed).encode())
        out = vp.shed_oversized_history(parsed, body, "m")
        assert out is not None and len(out) <= 1024 * 1024, f"没减下来：{len(out)}"
        for it in items:
            assert isinstance(it["output"], list), "本来列表形态的必须保持列表"
            assert it["output"][0]["type"] in ("input_text", "input_image")
        left = sum(1 for it in items if it["output"][0]["type"] == "input_image")
        assert 1 <= left < 6, f"应丢掉若干老的 view_image 结果，实际留下 {left}"
    finally:
        os.environ.pop("RELAY_MAX_BODY_MB", None)


def t_bodylimit_sheds_outputs_then_text_when_no_images():
    """没有图片可丢时：先丢老的大块工具输出，再截断超大文本。"""
    os.environ["RELAY_MAX_BODY_MB"] = "1"
    try:
        parsed = {"input": [
            {"type": "function_call_output", "call_id": "c1", "output": "y" * 900_000},
            {"type": "function_call_output", "call_id": "c2", "output": "z" * 900_000},
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "w" * 900_000}]},
        ]}
        body = len(json.dumps(parsed).encode())
        out = vp.shed_oversized_history(parsed, body, "m")
        assert out is not None and len(out) <= 1024 * 1024, "应减到上限以内"
        assert parsed["input"][0]["output"] != "y" * 900_000 or parsed["input"][2]["content"][0]["text"] != "w" * 900_000
    finally:
        os.environ.pop("RELAY_MAX_BODY_MB", None)


def t_bodylimit_malformed_never_crashes():
    """畸形 payload 不许把请求搞崩（宁可原样放行）。"""
    os.environ["RELAY_MAX_BODY_MB"] = "1"
    try:
        cases = [
            {},
            {"input": None},
            {"input": ["string", 123, None]},
            {"input": [{"type": "message", "content": "not-a-list"}]},
            {"input": [{"type": "message", "content": [None, 7, {"type": "input_image"}]}]},
            {"input": [{"type": "function_call_output", "output": None}]},
        ]
        for p in cases:
            vp.shed_oversized_history(p, 5 * 1024 * 1024, "m")   # 不该抛
    finally:
        os.environ.pop("RELAY_MAX_BODY_MB", None)


def t_protocol_unsupported_error_detect():
    """2026-09-27：网关把 chat-only 模型的 /responses 从 5xx 改成 400 ModelProtocolUnsupported，
    这种 400 必须被认出来并切 chat 桥（否则 mimo/GLM 会直接把 400 透传给用户）。"""
    assert vp.protocol_unsupported_error(
        b'{"type":"error","error":{"type":"ModelProtocolUnsupported","message":"Model does not support this protocol."}}')
    assert vp.protocol_unsupported_error(
        b'{"error":{"type":"server_error","message":"Upstream request failed: Endpoint is unavailable."}}')
    assert not vp.protocol_unsupported_error(b'{"error":{"message":"invalid request: model is required"}}')
    assert not vp.protocol_unsupported_error(b'{"error":{"type":"authentication_error"}}')
    assert not vp.protocol_unsupported_error(b"")


def t_history_interception_removed():
    # 回归锁：旧的 400「换会话」拦截已删（历史里有 web_search_call 不再被拦）
    assert not hasattr(vp, "_intercept_unsupported_history")
    assert not hasattr(vp, "_SEARCH_TRUE_PREFIXES")
    for name in ("pipeline.py", "toolfix.py", "config.py"):
        src = open(os.path.join(ROOT, "proxy", name), encoding="utf-8").read()
        assert "Cross-model history blocked" not in src, f"{name} 还留着 400 文案"

def t_fix_tool_required_fuzz():
    cases = [
        {"tools": None},
        {"tools": []},
        {"tools": [{"type": "function", "name": "a", "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}}}]},
        {"tools": [{"type": "function", "function": {"name": "b", "parameters": {"type": "object", "properties": {"a": {}, "b": {}}, "required": ["a"]}}}]},
        {"tools": [{"type": "function", "function": {"name": "c", "parameters": {"type": "object", "properties": {}}}}]},
        {"tools": [{"type": "function", "parameters": "not-a-dict"}]},
        {"tools": "not-a-list"},
    ]
    for p in cases:
        try:
            vp._fix_tool_required(p)
        except Exception as e:
            assert False, f"fix_tool_required crash {p}: {e}"

def t_normalize_assistant_collapse_fuzz():
    parsed = {"input": [
        {"role": "assistant", "content": [{"text": "a"}, {"text": "b"}]},
        {"role": "assistant", "content": "already string"},
        {"role": "user", "content": [{"type": "input_text", "text": "hi"}]},
        None,
    ]}
    vp._normalize_assistant_content(parsed)
    # first item should now be string
    assert isinstance(parsed["input"][0]["content"], str)

# ---------- 8. reasoning registry 混沌 ----------

def t_reasoning_registry_missing():
    # temporarily move file if exists
    p = vp._REASONING_REGISTRY_PATH
    exist = os.path.exists(p)
    bak = p + ".bak.robust"
    if exist:
        os.rename(p, bak)
    try:
        # should not crash, fallback to ["high"]
        out = vp._clamp_reasoning_effort("mimo-v2.5-go", "high")
        assert out in ("high", "low", "max", None)
        out2 = vp._clamp_reasoning_effort("unknown-model", "ultra")
        assert isinstance(out2, (str, type(None)))
    finally:
        if exist:
            os.rename(bak, p)

def t_reasoning_clamp_random():
    for _ in range(100):
        model = random.choice(["mimo-v2.5-go", "glm-5.3-go", "grok-4.6-go", "unknown-xyz", "", None])
        effort = random.choice(["low", "medium", "high", "xhigh", "max", "minimal", "ultra", "none", "", "weird", None, 123])
        try:
            out = vp._clamp_reasoning_effort(model, effort)
            # raw int effort is returned as-is (early return)
            assert isinstance(out, (str, type(None), int))
        except Exception as e:
            assert False, f"clamp crash {model} {effort}: {e}"

# ---------- 9. _build_ fallbacks 大数据 ----------

def t_build_events_huge_text():
    # 5MB text should be handled (16MB budget)
    big = "a"* (5*1024*1024)
    obj = {"choices": [{"message": {"role": "assistant", "content": big}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    out = vp._build_chat_fallback_json("mimo-v2.5", obj)
    assert out["status"] == "completed"

def t_build_events_many_tools():
    calls = [{"id": f"c{i}", "type": "function", "function": {"name": f"tool{i}", "arguments": '{"x":1}'}} for i in range(50)]
    obj = {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": calls}, "finish_reason": "tool_calls"}], "usage": {}}
    out = vp._build_chat_fallback_json("glm-5.3", obj)
    assert len(out["output"]) == 50

# ---------- 10. Header helpers 边界 ----------

def t_header_value_fuzz():
    headers = [("Content-Type", "application/json"), ("X-Custom", "value"), ("content-type", "lower")]
    assert vp._header_value(headers, "content-type") is not None
    assert vp._header_value([], "anything") is None
    assert vp._header_value([("a","1")], "b") is None
    # case insensitive
    assert vp._header_value([("Authorization", "Bearer xxx")], "authorization") == "Bearer xxx"

# ---------- 11. 长会话 429 退避重试（2026-10-22） ----------

class _FakeResp:
    def __init__(self, status, body=b'{"error":{"type":"server_error"}}', headers=None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    def read(self):
        return self._body

    def close(self):
        pass


def _run_native_retry(responses, model="deepseek-v4.1-flash"):
    import asyncio
    calls = []

    class _P:
        async def _open_upstream(self, method, path, body, headers, upstream=None):
            calls.append(1)
            return responses[min(len(calls) - 1, len(responses) - 1)]

    old_delay = vp._server.native_retry_delay
    vp._server.native_retry_delay = lambda *a, **k: 0.0
    try:
        resp, status = asyncio.run(
            vp._server.Proxy._open_upstream_with_status_retry(
                _P(), "POST", "/v1/responses", b"{}", [], None, model=model)
        )
    finally:
        vp._server.native_retry_delay = old_delay
    return calls, status, resp


def t_native_retry_429_retries_until_success():
    calls, status, resp = _run_native_retry([_FakeResp(429), _FakeResp(429), _FakeResp(200, b'{"ok":1}')])
    assert status == 200
    assert len(calls) == 3, calls
    assert resp.status == 200


def t_native_retry_429_gives_up_after_attempts():
    calls, status, _resp = _run_native_retry([_FakeResp(429)])
    assert status == 429
    # 1 次原始 + 4 次重试 = 5 次
    assert len(calls) == vp.NATIVE_RETRY_ATTEMPTS, calls


def t_native_retry_5xx_only_one_extra_try():
    calls, status, _resp = _run_native_retry([_FakeResp(503)])
    assert status == 503
    assert len(calls) == vp.NATIVE_5XX_RETRY_ATTEMPTS, calls


def t_native_retry_403_is_not_retried():
    calls, status, _resp = _run_native_retry([_FakeResp(403)])
    assert status == 403
    assert len(calls) == 1, calls


def t_429_never_switches_to_chat_bridge():
    for route in ("native", "native-or-bridge", "bridge", "messages"):
        assert not vp._pipeline._should_bridge_on_status(429, route), route
    assert vp._pipeline._should_bridge_on_status(503, "native")
    assert vp._pipeline._should_bridge_on_status(401, "native-or-bridge")
    assert not vp._pipeline._should_bridge_on_status(401, "native")


def t_429_does_not_poison_native_probe_cache():
    src = open(os.path.join(ROOT, "proxy", "pipeline.py"), encoding="utf-8").read()
    assert "upstream_status != 429" in src
    assert "NATIVE_PROBES.note_failure" in src


def t_native_retry_delay_caps_retry_after():
    assert vp.native_retry_delay("3600", 1) == vp.NATIVE_RETRY_MAX_DELAY
    assert vp.native_retry_delay("3", 1) == 3.0
    assert vp.native_retry_delay(None, 2) == vp.NATIVE_RETRY_BACKOFF * 2
    assert vp.native_retry_delay("not-a-number", 1) == vp.NATIVE_RETRY_BACKOFF


# ---------- 12. 长会话瘦身（2026-10-22） ----------

def _png_data_uri(width=1700, height=1000):
    import base64
    import io as _io
    import os as _os
    from PIL import Image as _PILImage
    # 随机噪声：PNG 压不动（~1 字节/像素），JPEG 压得动 → 缩放后一定更小
    raw = _os.urandom(width * height * 3)
    img = _PILImage.frombytes("RGB", (width, height), raw)
    buf = _io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def t_trim_long_history_shrinks_old_image_and_text():
    uri = _png_data_uri()
    big_text = "x" * 2_200_000
    parsed = {"input": [
        {"role": "user", "content": [{"type": "input_image", "image_url": uri}]},
        {"role": "user", "content": [{"type": "input_text", "text": big_text}]},
    ] + [
        {"role": "user", "content": [{"type": "input_text", "text": f"最近第 {i} 条"}]}
        for i in range(20)
    ]}
    body = json.dumps(parsed).encode()
    out = vp.trim_long_history(parsed, len(body), "test-model")
    assert out is not None, "超阈值的长会话应该被瘦身"
    assert len(out) < len(body)
    old_image = parsed["input"][0]["content"][0]["image_url"]
    assert old_image.startswith("data:image/jpeg;base64,"), old_image[:40]
    assert len(old_image) < len(uri)
    assert len(parsed["input"][1]["content"][0]["text"]) < len(big_text)
    # 最近 12 条不动
    assert parsed["input"][-1]["content"][0]["text"] == "最近第 19 条"


def t_trim_long_history_drops_image_as_text_block():
    # 体积远超阈值 → 老图只能丢；丢的时候必须整块换成文本，
    # 只把 image_url 写成占位文字的话上游会回 400（影子实测踩到过）。
    uri = _png_data_uri()
    big_text = "x" * 12_000_000
    parsed = {"input": [
        {"role": "user", "content": [{"type": "input_image", "image_url": uri}]},
        {"role": "user", "content": [{"type": "input_text", "text": big_text}]},
    ] + [
        {"role": "user", "content": [{"type": "input_text", "text": f"最近第 {i} 条"}]}
        for i in range(20)
    ]}
    body = json.dumps(parsed).encode()
    # 把缩图关掉，确保一定走到"丢图"这一步（否则缩完就够了）
    old_shrink = vp._bodylimit._shrink_data_uri
    vp._bodylimit._shrink_data_uri = lambda u, *a, **k: u
    try:
        out = vp.trim_long_history(parsed, len(body), "test-model")
    finally:
        vp._bodylimit._shrink_data_uri = old_shrink
    assert out is not None
    part = parsed["input"][0]["content"][0]
    assert part.get("type") == "input_text", part.get("type")
    assert "image_url" not in part
    assert "较早的截图" in part.get("text", "")


def t_trim_long_history_below_threshold_is_noop():
    parsed = {"input": [{"role": "user", "content": [{"type": "input_text", "text": "hi"}]}]}
    body = json.dumps(parsed).encode()
    assert vp.trim_long_history(parsed, len(body), "m") is None


def t_trim_long_history_keeps_recent_images():
    uri = _png_data_uri(400, 300)
    parsed = {"input": [
        {"role": "user", "content": [{"type": "input_image", "image_url": uri}]},
    ] + [
        {"role": "user", "content": [{"type": "input_image", "image_url": uri}]}
        for _ in range(3)
    ]}
    body = json.dumps(parsed).encode()
    # 体积不到阈值 → 完全不动
    assert vp.trim_long_history(parsed, len(body), "m") is None
    assert parsed["input"][0]["content"][0]["image_url"] == uri

# ---------- runner ----------
for name, fn in list(globals().items()):
    if name.startswith("t_"):
        check(name, fn)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    for n, e in FAIL:
        print(f"  !! {n}: {e}")
    sys.exit(1)
