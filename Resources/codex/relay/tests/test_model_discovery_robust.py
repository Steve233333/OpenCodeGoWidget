#!/usr/bin/env python3
"""鲁莽性测试 - model_discovery / patch / installer / config
Run: python3 tests/test_model_discovery_robust.py
"""
import json, os, sys, tempfile, pathlib, re, copy, subprocess, shutil, time, random, string
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import importlib.util
spec = importlib.util.spec_from_file_location("md", os.path.join(ROOT, "model_discovery.py"))
md = importlib.util.module_from_spec(spec)
spec.loader.exec_module(md)

PASS, FAIL = [], []

def check(name, fn):
    try:
        fn()
        PASS.append(name)
        print(f"  PASS {name}")
    except AssertionError as e:
        FAIL.append((name, f"ASSERT {e}"))
        print(f"  FAIL {name}: {e!r}")
        import traceback; traceback.print_exc()
    except Exception as e:
        FAIL.append((name, f"EXC {e!r}"))
        print(f"  FAIL {name}: {e!r}")
        import traceback; traceback.print_exc()

# ---------- quota table fuzz ----------

def _fake_html(rows):
    # rows: list of (disp, h5, wk, mo)
    html = "<table>"
    for r in rows:
        html += f"<tr><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td><td>{r[3]}</td></tr>"
    html += "</table>"
    return html

def t_quota_parse_malformed():
    # monkey patch urlopen to return our fake html
    orig = md.urllib.request.urlopen
    orig_cache_dir = md.CACHE_DIR
    cache_dir = tempfile.mkdtemp(prefix="md-quota-parse-")
    md.CACHE_DIR = pathlib.Path(cache_dir)
    def fake_open(req, timeout=10):
        class R:
            def __enter__(self): return self
            def __exit__(self,*a): pass
            def read(self): return _fake_html([
                ("Model","每5小时","每周","每月"),  # header
                ("Mimo V2.5","30100","75200","150400"),
                ("Bad Row","$10","$20","$30"),  # price row should be filtered
                ("Free Model","-","-","-"),
                ("Grok 4.6","abc","def","ghi"),  # non-numeric should be filtered except free
                ("Qwen","100","200","300"),
                ("Kimi K3","98","196","392"),
                ("GLM 5.3","2640","5280","10560"),
                ("GPT 5.6 Luna","2050","4100","8200"),
                ("GPT 6 Luna","4230","8460","16900"),
                ("Hy4","2710","5420","10800"),
                ("MiniMax M3","3210","6420","9620"),
                ("MiMo V2.6 Pro","3260","6520","13000"),
                ("Claude Haiku 5.5","3850","7700","15400"),
                ("Qwen3.8 Flash","5400","10800","16200"),
            ]).encode()
        return R()
    md.urllib.request.urlopen = fake_open
    try:
        ids = md.fetch_quota_ids(timeout=2)
        assert ids is not None
        assert "mimo-v2.5" in ids
        assert "qwen" in ids or "qwen-0" in ids or len(ids)>=1
    finally:
        md.urllib.request.urlopen = orig
        md.CACHE_DIR = orig_cache_dir
        shutil.rmtree(cache_dir, ignore_errors=True)


def t_console_quota_ids_prefer_stable_data_model_attr():
    html = """
    <table>
      <tr data-hk="x" data-model="hy4-flash"><td>Hy4 flash</td></tr>
      <tr data-model="longcat-2.5"><td>LongCat-2.5</td></tr>
      <tr data-model="iceman-contributor-free"><td>Iceman</td></tr>
    </table>
    """
    ids = md.parse_console_quota_ids(html)
    assert ids == ["hy4-flash", "longcat-2.5", "iceman-contributor-free"], ids

def t_quota_html_injection():
    orig = md.urllib.request.urlopen
    malicious = '<tr><td><script>alert(1)</script></td><td>100</td><td>200</td><td>300</td></tr>'
    def fake(req, timeout=10):
        class R:
            def __enter__(self): return self
            def __exit__(self,*a): pass
            def read(self): return f"<table>{malicious}</table>".encode()
        return R()
    md.urllib.request.urlopen = fake
    try:
        ids = md.fetch_quota_ids(timeout=2)
        # should not crash, may produce sanitized id
        assert isinstance(ids, (list, type(None)))
    finally:
        md.urllib.request.urlopen = orig

def t_quota_empty_html():
    orig = md.urllib.request.urlopen
    def fake(req, timeout=10):
        class R:
            def __enter__(self): return self
            def __exit__(self,*a): pass
            def read(self): return b"<html></html>"
        return R()
    md.urllib.request.urlopen = fake
    try:
        ids = md.fetch_quota_ids(timeout=2)
        # empty should return None and not crash
        assert ids is None or isinstance(ids, list)
    finally:
        md.urllib.request.urlopen = orig

def t_quota_nested_markup_row():
    """2026-09-14 事故回归：配额行带 <br><small>/<del>/<strong> 装饰时不能漏行。

    旧实现用 `<td>([^<]+)</td>` 逐格匹配纯文本，官方给 DeepSeek V4.1 Flash 那行
    加了促销装饰后整行匹配失败 -> 配额 id 27->26 -> 同步把它当野模型剪掉，
    Codex 的模型列表里就再也选不到了。
    """
    names = ["Kimi K3", "Qwen3.8 Max", "Grok 4.6", "GLM-5.3-Flash", "GLM-5.3",
             "GLM-5.2", "GLM-5.1", "Kimi K2.7 Code", "Kimi K2.6", "LongCat-2.0"]
    html = "<table><tr><td>模型</td><td>每5小时</td><td>每周</td><td>每月</td></tr>"
    for n in names:
        html += f"<tr><td>{n}</td><td>100</td><td>200</td><td>300</td></tr>"
    html += ('<tr><td>DeepSeek V4.1 Flash<br><small>4x · 9 月 20 日结束</small></td>'
             '<td><del>6,500</del><br><strong>26,000</strong></td>'
             '<td><del>16,250</del><br><strong>65,000</strong></td>'
             '<td><del>32,500</del><br><strong>130,000</strong></td></tr></table>')
    # 行名不带促销备注；配额取当前生效值（<strong>）而不是被划掉的旧值
    rows = md.parse_quota_rows(html)
    assert ("DeepSeek V4.1 Flash", "26,000", "65,000", "130,000") in rows, rows

    orig_open, orig_align = md.urllib.request.urlopen, md._align_remote_id
    orig_cache_dir, orig_page = md.CACHE_DIR, md.LAST_QUOTA_PAGE
    with tempfile.TemporaryDirectory() as td:
        md.CACHE_DIR = pathlib.Path(td)
        md.LAST_QUOTA_PAGE = ""
        def fake_open(req, timeout=10):
            class R:
                def __enter__(self): return self
                def __exit__(self,*a): pass
                def read(self): return html.encode()
            return R()
        md.urllib.request.urlopen = fake_open
        md._align_remote_id = lambda norm, guess: guess
        try:
            ids = md.fetch_quota_ids(timeout=2)
            assert ids and len(ids) == len(names) + 1, ids
            assert "deepseek-flash" in ids, ids
            # 页面归一化文本要记下来，剪枝安全闸靠它判断"文档里还提不提到"
            assert md.LAST_QUOTA_PAGE, "page_norm 未记录，剪枝安全闸会失效"
            assert md._norm_key("deepseek-v4.1-flash") in md.LAST_QUOTA_PAGE
        finally:
            md.urllib.request.urlopen = orig_open
            md._align_remote_id = orig_align
            md.CACHE_DIR = orig_cache_dir
            md.LAST_QUOTA_PAGE = orig_page

def t_prune_safety_hold():
    """模型接口连续缺席才剪；接口失败时整个剪枝必须停掉。"""
    with tempfile.TemporaryDirectory() as td:
        home = pathlib.Path(td)
        orig_home = pathlib.Path.home
        pathlib.Path.home = lambda: home
        keys = ("CODEX_HOME", "MODELS_JSON", "CACHE_DIR", "CACHE_FILE", "QUOTA_CACHE_FILE",
                "PRUNE_PENDING_FILE", "LAST_QUOTA_PAGE")
        fns = ("fetch_quota_ids", "fetch_zen_free_ids", "fetch_remote_ids",
               "fetch_upstream_details", "fetch_modelsdev")
        orig_vals = {k: getattr(md, k) for k in keys}
        orig_fns = {k: getattr(md, k) for k in fns}
        try:
            md.CODEX_HOME = home / ".codex-deepseek"
            md.MODELS_JSON = md.CODEX_HOME / "models.json"
            md.CACHE_DIR = home / ".local/share/agent-relay"
            md.CACHE_FILE = md.CACHE_DIR / "go_models_cache.json"
            md.QUOTA_CACHE_FILE = md.CACHE_DIR / "go_quota_cache.json"
            md.PRUNE_PENDING_FILE = md.CACHE_DIR / "prune_pending.json"
            md.CODEX_HOME.mkdir(parents=True, exist_ok=True)
            md.CACHE_DIR.mkdir(parents=True, exist_ok=True)
            md.MODELS_JSON.write_text(json.dumps({"models": [
                {"slug": "deepseek-v4.1-flash-go", "priority": 1, "visibility": "list",
                 "display_name": "DeepSeek-V4.1-Flash (Go)"},
                {"slug": "kimi-k2.5-go", "priority": 2, "visibility": "list",
                 "display_name": "Kimi-K2.5 (Go)"},
                {"slug": "mimo-v2.6-flash-go", "priority": 3, "visibility": "list",
                 "display_name": "MiMo-V2.6-Flash (Go)"},
            ]}))
            # 配额页漏了 V4.1，但结构化模型接口仍有 MiMo
            md.fetch_quota_ids = lambda timeout=10: ["mimo-v2.6-flash"]
            md.fetch_zen_free_ids = lambda timeout=10: []
            md.fetch_remote_ids = lambda timeout=10: ["mimo-v2.6-flash"]
            md.fetch_upstream_details = lambda: {}
            md.fetch_modelsdev = lambda: {}
            md.LAST_QUOTA_PAGE = md._norm_key("DeepSeek V4.1 Flash 26,000 65,000 130,000")
            # 第一轮：kimi/deepseek 都是首次缺席，进入 grace
            md.sync(force=True, dry_run=False)
            slugs = [m["slug"] for m in json.loads(md.MODELS_JSON.read_text())["models"]]
            assert "deepseek-v4.1-flash-go" in slugs, f"文档里仍有该模型却被剪: {slugs}"
            assert "mimo-v2.6-flash-go" in slugs, slugs
            assert "kimi-k2.5-go" in slugs, f"首次缺席不该当场剪: {slugs}"
            assert "kimi-k2.5" in json.loads(md.PRUNE_PENDING_FILE.read_text()), "缺席未记账"
            # 第二轮：宽限期已过（把 kimi 首次缺席时间改成 epoch 0）才真剪
            md.PRUNE_PENDING_FILE.write_text(json.dumps({"kimi-k2.5": 0}))
            md.sync(force=True, dry_run=False)
            slugs = [m["slug"] for m in json.loads(md.MODELS_JSON.read_text())["models"]]
            assert "kimi-k2.5-go" not in slugs, f"连续缺席该剪没剪: {slugs}"
            assert "deepseek-v4.1-flash-go" in slugs, f"首次缺席不该在第二轮前被剪: {slugs}"
        finally:
            pathlib.Path.home = orig_home
            for k, v in orig_vals.items():
                setattr(md, k, v)
            for k, v in orig_fns.items():
                setattr(md, k, v)

# ---------- fetch_remote_ids shapes ----------

def t_fetch_remote_shapes():
    cases = [
        (["a", "b"], ["a","b"]),
        ([{"id":"x"}, {"id":"y"}], ["x","y"]),
        ({"data": ["m1", "m2"]}, ["m1","m2"]),
        ({"data": [{"id": "k1"}, "k2"]}, ["k1","k2"]),
        ({"data": []}, None),
        ([], None),
        ({"unexpected": 123}, None),
        (["  TRIM  ", " trim ", "TRIM"], ["trim"]),  # dedup + lower + strip
    ]
    orig = md.urllib.request.build_opener
    for raw, expected in cases:
        def fake_opener(*a, **kw):
            class Op:
                def open(self, req, timeout=10):
                    class R:
                        def __enter__(self): return self
                        def __exit__(self,*a): pass
                        def read(self): return json.dumps(raw).encode()
                    return R()
            return Op()
        md.urllib.request.build_opener = fake_opener
        try:
            out = md.fetch_remote_ids(timeout=2)
            if expected is None:
                assert out is None, f"{raw} -> {out} expected None"
            else:
                assert out == [e.lower().strip() for e in expected], f"{raw} -> {out}"
        finally:
            md.urllib.request.build_opener = orig

def t_fetch_remote_malformed_json():
    orig = md.urllib.request.build_opener
    def fake(*a,**kw):
        class Op:
            def open(self, req, timeout=10):
                class R:
                    def __enter__(self): return self
                    def __exit__(self,*a): pass
                    def read(self): return b"not json {"
                return R()
        return Op()
    md.urllib.request.build_opener = fake
    try:
        out = md.fetch_remote_ids(timeout=2)
        assert out is None
    finally:
        md.urllib.request.build_opener = orig

def t_fetch_remote_filters_non_chat_and_keeps_metadata():
    """Chat membership comes from the structured endpoint; decision/embedding rows never enter Codex."""
    raw = {"data": [
        {"id": "muse-ember-1.1-free", "type": "chat", "name": "Muse Ember 1.1 Free",
         "limit": {"context": 1048576},
         "capabilities": {"reasoning": {"effort": ["minimal", "low", "medium", "high", "xhigh", "max"]}},
         "modalities": {"input": ["text", "image/png"]}},
        {"id": "gpt-6-luna-decision", "type": "decision", "name": "GPT-6 Luna Decision"},
        {"id": "text-embedding-3-small", "type": "embedding", "name": "Embedding"},
        {"id": "legacy-chat-without-type", "name": "Legacy"},
    ]}
    orig = md.urllib.request.build_opener
    def fake_opener(*a, **kw):
        class Op:
            def open(self, req, timeout=10):
                class R:
                    def __enter__(self): return self
                    def __exit__(self, *a): pass
                    def read(self): return json.dumps(raw).encode()
                return R()
        return Op()
    md.urllib.request.build_opener = fake_opener
    try:
        ids = md.fetch_remote_ids(timeout=2)
        assert ids == ["muse-ember-1.1-free", "legacy-chat-without-type"], ids
        assert md.LAST_REMOTE_CATALOG[0]["name"] == "Muse Ember 1.1 Free"
        meta = md.remote_metadata_map({}, md.LAST_REMOTE_CATALOG)["muse-ember-1.1-free"]
        assert meta[0] == 1048576 and meta[1] == ["low", "medium", "high", "xhigh", "max"], meta
        assert meta[2] == {"input": ["text", "image"]}, meta
    finally:
        md.urllib.request.build_opener = orig
        md.LAST_REMOTE_CATALOG = []

def t_family_grouping_preserves_first_family_order():
    raw = [
        "deepseek-v4.1-flash", "glm-5.3", "deepseek-v4-pro",
        "qwen3.8-max", "glm-5.3-flash", "qwen4-max",
        "mimo-v2.6-flash", "kimi-k3",
    ]
    grouped = md._group_ids_by_family(raw)
    assert grouped == [
        "deepseek-v4.1-flash", "deepseek-v4-pro",
        "glm-5.3", "glm-5.3-flash",
        "qwen3.8-max", "qwen4-max",
        "mimo-v2.6-flash", "kimi-k3",
    ], grouped
    families = [md._model_family(x) for x in grouped]
    first_seen = []
    for family in families:
        if family not in first_seen:
            first_seen.append(family)
    assert families == sorted(
        families, key=lambda family: first_seen.index(family)
    ), families

def t_sync_persists_family_reorder_without_add_or_prune():
    ids = [
        "deepseek-v4.1-flash", "glm-5.3", "deepseek-v4-pro", "glm-5.4",
    ]
    with tempfile.TemporaryDirectory() as td:
        seed = [_catalog_model(name + "-go") for name in ids]
        for i, entry in enumerate(seed, start=1):
            entry["priority"] = i
        saved = _setup_catalog_env(td, seed, ids, live=True)
        try:
            md.fetch_remote_ids = lambda timeout=10: list(ids)
            md.fetch_modelsdev = lambda timeout=10: {}
            md.sync(force=True)
            got = [m["slug"] for m in json.loads(md.MODELS_JSON.read_text())["models"]]
            assert got == [
                "deepseek-v4.1-flash-go", "deepseek-v4-pro-go",
                "glm-5.3-go", "glm-5.4-go",
            ], got
        finally:
            _restore_catalog_env(saved)

# ---------- display -> id normalization ----------

def t_norm_display_fuzz():
    for s in ["", "  ", "MIMO--V2.5  ", "Qwen--3.8 Max!!", "GROK 4.6", "GLM-5.3-FlAsH", "a"*500]:
        out = md._norm_display(s)
        assert isinstance(out, str)

def t_is_free_val_fuzz():
    for v in ["-", "—", "限免", "免费", "∞", "不计配额", "限时免费", "123", "  -  ", "Inf", ""]:
        assert isinstance(md._is_free_val(v), bool)

# ---------- build_entry robustness ----------

def t_build_entry_weird_ids():
    # need at least one template
    j = md.load_models_json()
    models = j.get("models", [])
    if not models:
        print("    SKIP no models.json")
        return
    for rid in ["", "a", "a"*100, "mimo-v2.5", "deepseek-v4-flash", "grok-4.6", "unknown-xyz-123", "big-pickle", "mimo-v2.5-free"]:
        try:
            e = md.build_entry(models[0], rid, 999)
            assert "slug" in e and "display_name" in e
            assert isinstance(e["supported_reasoning_levels"], list)
        except Exception as e:
            assert False, f"build_entry crash {rid}: {e}"

def t_find_template_fallback():
    j = md.load_models_json()
    models = j.get("models", [])
    if not models:
        print("    SKIP")
        return
    for rid in ["", "weird", "deepseek-unknown", "gpt-unknown", "mimo-unknown", "glm-unknown"]:
        tmpl = md.find_template(models, rid)
        assert tmpl is not None


def t_hy4_flash_metadata():
    """Hy4 Flash 是 text+image、1,048,576、none/high，不能被 generic MiMo 模板带成 audio。"""
    models = [_catalog_model("hy4-preview-go")]
    tmpl = md.find_template(models, "hy4-flash")
    assert tmpl and tmpl.get("slug") == "hy4-preview-go", tmpl and tmpl.get("slug")
    assert md.INPUT_MODALITY_OVERRIDES["hy4-flash"] == ["text", "image"]
    assert md.CONTEXT_OVERRIDES["hy4-flash"] == 1048576
    with tempfile.TemporaryDirectory() as td:
        old_cache_dir = md.CACHE_DIR
        override_path = pathlib.Path(td) / "reasoning_overrides.json"
        override_path.write_text(json.dumps({"hy4-flash": ["none", "high"]}))
        md.CACHE_DIR = pathlib.Path(td)
        try:
            entry = md.build_entry(
                tmpl,
                "hy4-flash",
                999,
                modelsdev_map={
                    "hy4-flash": (
                        1000000,
                        ["high"],
                        {"input": ["text", "image", "audio"]},
                        "Hy4 flash",
                        "opencode-go",
                    )
                },
                is_zen=False,
            )
        finally:
            md.CACHE_DIR = old_cache_dir
    assert entry["slug"] == "hy4-flash-go", entry["slug"]
    assert entry["display_name"] == "Hy4 flash (Go)", entry["display_name"]
    assert entry["context_window"] == 1048576, entry["context_window"]
    assert entry["input_modalities"] == ["text", "image"], entry["input_modalities"]
    assert [x["effort"] for x in entry["supported_reasoning_levels"]] == ["none", "high"], entry
    assert entry["default_reasoning_level"] == "none", entry["default_reasoning_level"]


def t_subq_savant_metadata():
    """SubQ is native Responses with 4M context, vision, and a non-first default."""
    j = md.load_models_json()
    models = j.get("models", [])
    tmpl = md.find_template(models, "subq-savant-1.4-free")
    assert tmpl and tmpl.get("slug") == "subq-savant-1.4-free-go", tmpl and tmpl.get("slug")
    with tempfile.TemporaryDirectory() as td:
        old_cache_dir = md.CACHE_DIR
        cache = pathlib.Path(td)
        (cache / "reasoning_overrides.json").write_text(
            json.dumps({"subq-savant-1.4-free": ["low", "high", "max"]})
        )
        md.CACHE_DIR = cache
        try:
            entry = md.build_entry(
                tmpl,
                "subq-savant-1.4-free",
                999,
                modelsdev_map={
                    "subq-savant-1.4-free": (
                        4194304,
                        ["low", "high", "max"],
                        {"input": ["text", "image", "pdf"]},
                        "SubQ Savant 1.4 Free",
                        "opencode-go",
                    )
                },
                is_zen=False,
            )
        finally:
            md.CACHE_DIR = old_cache_dir
    assert entry["slug"] == "subq-savant-1.4-free-go", entry
    assert entry["display_name"] == "SubQ Savant 1.4 Free (Go)", entry["display_name"]
    assert entry["context_window"] == 4194304, entry["context_window"]
    assert entry["max_context_window"] == 4194304, entry["max_context_window"]
    assert entry["input_modalities"] == ["text", "image"], entry["input_modalities"]
    assert [x["effort"] for x in entry["supported_reasoning_levels"]] == ["low", "high", "max"], entry
    assert entry["default_reasoning_level"] == "high", entry["default_reasoning_level"]


def t_hy4_flash_free_renamed_in_catalog():
    """The retired free slug is migrated in place, including old installations."""
    models = [{
        "slug": "hy4-flash-free-go",
        "display_name": "Hy4 Flash Free (Go)",
        "context_window": 1048576,
    }]
    renamed, removed = md.migrate_renamed_go_models(models)
    assert renamed == [("hy4-flash-free-go", "hy4-flash-go")], renamed
    assert removed == [], removed
    assert models[0]["slug"] == "hy4-flash-go", models
    assert models[0]["display_name"] == "Hy4 Flash (Go)", models


def t_beam_contributor_verbosity_metadata():
    """Beam only accepts verbosity=medium; hide the picker and force the default."""
    template = md.find_template(md.load_models_json().get("models", []), "beam-contributor")
    entry = md.build_entry(template, "beam-contributor", 999, modelsdev_map={}, is_zen=False)
    assert entry["support_verbosity"] is False, entry
    assert entry["default_verbosity"] == "medium", entry
    assert md.MODEL_FIELD_OVERRIDES["beam-contributor"] == {
        "support_verbosity": False,
        "default_verbosity": "medium",
    }


def t_retired_free_and_paid_replacements_migrated():
    """Promoted free models keep old threads working; dead free entries leave the picker."""
    models = [
        {"slug": "beam-free-go", "display_name": "Beam-Free (Go)"},
        {"slug": "longcat-2.0-go", "display_name": "LongCat-2.0 (Go)"},
        {"slug": "longcat-2.5-free-go", "display_name": "LongCat-2.5-Free (Go)"},
        {"slug": "step-5-preview-go", "display_name": "Step-5-Preview (Go)"},
        {"slug": "space-bunny-free-go", "display_name": "Space-Bunny-Free (Go)"},
    ]
    renamed, removed = md.migrate_renamed_go_models(models)
    assert ("beam-free-go", "beam-contributor-go") in renamed, renamed
    assert ("step-5-preview-go", "step-5-go") in renamed, renamed
    assert "space-bunny-free-go" in removed, removed
    slugs = {m["slug"] for m in models}
    assert "beam-contributor-go" in slugs, slugs
    assert "longcat-2.5-go" in slugs, slugs
    assert "step-5-go" in slugs, slugs
    assert "space-bunny-free-go" not in slugs, slugs

def t_confirmed_retired_go_models_removed_immediately():
    """Long-retired paid Go rows must not restart a fresh 12h grace after a source migration."""
    retired = [
        "deepseek-v4-flash", "deepseek-v4-flash-vision-exp", "glm-5.1", "glm-5.2",
        "grok-4.6", "hy3", "hy4-preview", "kimi-k2.6", "kimi-k2.7-code",
        "mimo-v2.5", "mimo-v2.5-pro", "minimax-m2.7", "qwen3.6-plus", "qwen3.7-max",
    ]
    models = [_catalog_model(name + "-go") for name in retired]
    renamed, removed = md.migrate_renamed_go_models(models)
    assert renamed == [], renamed
    assert set(removed) == {name + "-go" for name in retired}, removed
    assert models == [], models

# ---------- sync with temp HOME ----------

def _setup_catalog_env(td, models, quota_ids, live=True, pending=None):
    """Isolate every model-discovery write target and network-ish dependency."""
    home = pathlib.Path(td)
    codex_home = home / ".codex-deepseek"
    cache = home / ".local/share/agent-relay"
    codex_home.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    (codex_home / "config.toml").write_text(
        '[desktop]\nenabled-reasoning-efforts = ["low", "medium", "high"]\n')
    (codex_home / "models.json").write_text(json.dumps({"models": models}, ensure_ascii=False))
    (cache / "prune_pending.json").write_text(json.dumps(pending or {}))
    saved = {k: getattr(md, k) for k in (
        "CODEX_HOME", "MODELS_JSON", "CACHE_DIR", "CACHE_FILE", "QUOTA_CACHE_FILE",
        "ZEN_CACHE_FILE", "MODELSDEV_CACHE", "UPSTREAM_CACHE", "PRUNE_PENDING_FILE",
        "REASONING_REGISTRY", "REASONING_OVERRIDES", "LAST_QUOTA_PAGE",
        "LAST_QUOTA_FETCH_VALID", "LAST_REMOTE_CATALOG", "fetch_quota_ids", "fetch_remote_ids",
        "fetch_zen_free_ids", "fetch_upstream_details", "fetch_modelsdev")}
    md.CODEX_HOME = codex_home
    md.MODELS_JSON = codex_home / "models.json"
    md.CACHE_DIR = cache
    md.CACHE_FILE = cache / "go_models_cache.json"
    md.QUOTA_CACHE_FILE = cache / "go_quota_cache.json"
    md.ZEN_CACHE_FILE = cache / "zen_models_cache.json"
    md.MODELSDEV_CACHE = cache / "modelsdev_cache.json"
    md.UPSTREAM_CACHE = cache / "upstream_context_cache.json"
    md.PRUNE_PENDING_FILE = cache / "prune_pending.json"
    md.REASONING_REGISTRY = cache / "reasoning_registry.json"
    md.REASONING_OVERRIDES = cache / "reasoning_overrides.json"
    md.LAST_QUOTA_PAGE = ""
    md.LAST_QUOTA_FETCH_VALID = bool(live)
    md.LAST_REMOTE_CATALOG = []
    md.fetch_quota_ids = lambda timeout=10: list(quota_ids or []) if live else None
    md.fetch_remote_ids = lambda timeout=10: []
    md.fetch_zen_free_ids = lambda timeout=10: []
    md.fetch_upstream_details = lambda timeout=10: {}
    md.fetch_modelsdev = lambda timeout=10: {}
    return saved

def _restore_catalog_env(saved):
    for key, value in saved.items():
        setattr(md, key, value)

def _catalog_model(slug):
    return {"slug": slug, "priority": 1, "display_name": slug, "description": "",
            "visibility": "list", "context_window": 1048576,
            "max_context_window": 1048576,
            "supported_reasoning_levels": [{"effort": "high", "description": "high"}],
            "default_reasoning_level": "high", "input_modalities": ["text"]}

def t_sync_endpoint_membership_adds_model_missing_from_quota():
    """A chat model present in /v1/models must be added even when console/go lags."""
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(
            td, [_catalog_model("mimo-v2.6-flash-go")], ["mimo-v2.6-flash"], live=True,
        )
        try:
            ember = {
                "id": "muse-ember-1.1-free", "type": "chat",
                "name": "Muse Ember 1.1 Free", "limit": {"context": 1048576},
                "capabilities": {"reasoning": {"effort": ["low", "medium", "high", "xhigh", "max"]}},
                "modalities": {"input": ["text", "image/png", "application/pdf"]},
            }
            def fake_remote(timeout=10):
                md.LAST_REMOTE_CATALOG = [ember]
                return ["mimo-v2.6-flash", "muse-ember-1.1-free"]
            md.fetch_remote_ids = fake_remote
            md.fetch_modelsdev = lambda timeout=10: {}
            md.sync(force=True)

            out = {m["slug"]: m for m in json.loads(md.MODELS_JSON.read_text())["models"]}
            assert "muse-ember-1.1-free-go" in out, out.keys()
            ember_entry = out["muse-ember-1.1-free-go"]
            assert ember_entry["visibility"] == "list", ember_entry
            assert ember_entry["display_name"] == "Muse Ember 1.1 Free (Go)", ember_entry
            assert ember_entry["context_window"] == 1048576, ember_entry
            assert ember_entry["input_modalities"] == ["text", "image"], ember_entry
            assert [x["effort"] for x in ember_entry["supported_reasoning_levels"]] == [
                "low", "medium", "high", "xhigh", "max",
            ], ember_entry
        finally:
            _restore_catalog_env(saved)

def t_sync_endpoint_failure_keeps_catalog_and_quota_can_bootstrap():
    """Endpoint failure is never a prune signal; quota may only bootstrap additions."""
    now = int(time.time())
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(
            td, [_catalog_model("mimo-v2.6-flash-go")], ["new-model-xyz"], live=True,
            pending={"mimo-v2.6-flash": now - md.PRUNE_GRACE_SECONDS - 60},
        )
        try:
            md.fetch_remote_ids = lambda timeout=10: None
            md.fetch_modelsdev = lambda timeout=10: {}
            md.sync(force=True)
            slugs = {m["slug"] for m in json.loads(md.MODELS_JSON.read_text())["models"]}
            assert "mimo-v2.6-flash-go" in slugs, f"endpoint failure pruned the last-good model: {slugs}"
            assert "new-model-xyz-go" in slugs, slugs
        finally:
            _restore_catalog_env(saved)

def t_sync_suspicious_endpoint_shrink_disables_pruning():
    with tempfile.TemporaryDirectory() as td:
        models = [_catalog_model(f"model-{i}-go") for i in range(12)]
        saved = _setup_catalog_env(td, models, [], live=True)
        try:
            md.fetch_remote_ids = lambda timeout=10: ["only-one-returned"]
            md.fetch_modelsdev = lambda timeout=10: {}
            md.sync(force=True)
            slugs = {m["slug"] for m in json.loads(md.MODELS_JSON.read_text())["models"]}
            assert all(m["slug"] in slugs for m in models), f"suspicious shrink pruned models: {slugs}"
        finally:
            _restore_catalog_env(saved)

def t_catalog_prune_grace_boundary():
    now = int(time.time())
    for age, should_remove in ((md.PRUNE_GRACE_SECONDS - 60, False),
                               (md.PRUNE_GRACE_SECONDS + 60, True)):
        with tempfile.TemporaryDirectory() as td:
            saved = _setup_catalog_env(
                td, [_catalog_model("mimo-v2.6-flash-go")], ["other-model"],
                pending={"mimo-v2.6-flash": now - age})
            try:
                md.fetch_remote_ids = lambda timeout=10: ["other-model"]
                md.sync(force=True)
                slugs = {m["slug"] for m in md.load_models_json()["models"]}
                assert ("mimo-v2.6-flash-go" in slugs) is (not should_remove), (age, slugs)
            finally:
                _restore_catalog_env(saved)

def t_catalog_invalid_source_never_removes():
    now = int(time.time())
    for live, quota_ids in ((False, ["other-model"]), (False, None)):
        with tempfile.TemporaryDirectory() as td:
            saved = _setup_catalog_env(
                td, [_catalog_model("mimo-v2.6-flash-go")], quota_ids, live=live,
                pending={"mimo-v2.6-flash": now - md.PRUNE_GRACE_SECONDS - 60})
            try:
                if quota_ids:
                    md.QUOTA_CACHE_FILE.write_text(json.dumps({
                        "ids": quota_ids, "fetchedAt": now, "page_norm": "cached-page"}))
                md.sync(force=True)
                out = json.loads(md.MODELS_JSON.read_text())
                assert [m["slug"] for m in out["models"]] == ["mimo-v2.6-flash-go"]
                pending = json.loads(md.PRUNE_PENDING_FILE.read_text())
                assert "mimo-v2.6-flash" in pending
            finally:
                _restore_catalog_env(saved)

def t_catalog_empty_models_self_heals():
    entry = _catalog_model("mimo-v2.6-flash-go")
    entry["visibility"] = "hide"
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(td, [], ["mimo-v2.6-flash"], live=True)
        try:
            md._save_catalog_baseline([entry], allow_shrink=True)
            md.MODELS_JSON.write_text('{"models": []}')
            md.sync(force=True)
            out = json.loads(md.MODELS_JSON.read_text())
            assert out["models"][0]["slug"] == "mimo-v2.6-flash-go"
            assert out["models"][0]["visibility"] == "list"
        finally:
            _restore_catalog_env(saved)

def t_catalog_heal_does_not_resurrect_models_absent_from_remote_cache():
    """The historical baseline is a superset; a partial models.json may only recover current members."""
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(td, [], ["active-model"], live=True)
        try:
            md._save_catalog_baseline([
                _catalog_model("active-model-go"),
                _catalog_model("stale-model-go"),
            ], allow_shrink=True)
            md.CACHE_FILE.write_text(json.dumps({
                "ids": ["active-model"],
                "fetchedAt": int(time.time()),
            }))
            md.MODELS_JSON.write_text('{"models": []}')
            j = md.load_models_json()
            slugs = {m["slug"] for m in j["models"]}
            assert slugs == {"active-model-go"}, slugs
        finally:
            _restore_catalog_env(saved)

def t_catalog_reappearing_model_clears_grace():
    now = int(time.time())
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(
            td, [_catalog_model("mimo-v2.6-flash-go")], ["mimo-v2.6-flash"],
            pending={"mimo-v2.6-flash": now - 60})
        try:
            md.sync(force=True)
            pending = json.loads(md.PRUNE_PENDING_FILE.read_text())
            assert pending == {}, pending
        finally:
            _restore_catalog_env(saved)


def t_configured_default_model_moves_first():
    """Codex thread-title generation uses model/list isDefault, which is the
    first/lowest-priority catalog entry. Pin the configured main model first."""
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(
            td,
            [_catalog_model("kimi-k3-go"), _catalog_model("deepseek-v4.1-flash-go")],
            ["kimi-k3", "deepseek-v4.1-flash"],
            live=True,
        )
        try:
            (md.CODEX_HOME / "config.toml").write_text(
                'model = "deepseek-v4.1-flash-go"\nmodel_reasoning_effort = "max"\n'
            )
            assert md.load_configured_default_model() == "deepseek-v4.1-flash-go"
            md.sync(force=True)
            out = json.loads(md.MODELS_JSON.read_text())["models"]
            assert out[0]["slug"] == "deepseek-v4.1-flash-go", out
            assert out[0]["priority"] == 1, out
            assert out[1]["slug"] == "kimi-k3-go", out
            assert out[1]["priority"] == 2, out
        finally:
            _restore_catalog_env(saved)


def t_configured_default_ignores_section_models():
    with tempfile.TemporaryDirectory() as td:
        saved = _setup_catalog_env(td, [], [], live=True)
        try:
            (md.CODEX_HOME / "config.toml").write_text(
                '[desktop]\nmodel = "not-a-top-level-default"\n'
            )
            assert md.load_configured_default_model() is None
        finally:
            _restore_catalog_env(saved)


def t_sync_with_fake_quota():
    # use temp dir as HOME to not touch real models.json
    with tempfile.TemporaryDirectory() as td:
        home = pathlib.Path(td)
        # mock HOME via patching Path.home
        orig_home = pathlib.Path.home
        pathlib.Path.home = lambda: home
        # also patch md globals
        orig_CODEX_HOME = md.CODEX_HOME
        orig_MODELS_JSON = md.MODELS_JSON
        orig_CACHE_DIR = md.CACHE_DIR
        orig_CACHE_FILE = md.CACHE_FILE
        orig_QUOTA_CACHE = md.QUOTA_CACHE_FILE
        try:
            md.CODEX_HOME = home / ".codex-deepseek"
            md.MODELS_JSON = md.CODEX_HOME / "models.json"
            md.CACHE_DIR = home / ".local/share/agent-relay"
            md.CACHE_DIR.mkdir(parents=True, exist_ok=True)
            md.CACHE_FILE = md.CACHE_DIR / "go_models_cache.json"
            md.QUOTA_CACHE_FILE = md.CACHE_DIR / "go_quota_cache.json"
            md.CODEX_HOME.mkdir(parents=True, exist_ok=True)
            # seed with minimal models.json
            seed = {"models": [{"slug": "mimo-v2.6-flash-go", "priority": 1, "display_name": "x", "description": "", "visibility":"list", "supported_reasoning_levels": [], "default_reasoning_level":"high", "supported_in_api": True}]}
            md.MODELS_JSON.write_text(json.dumps(seed))
            # fake quota ids
            orig_fetch_quota = md.fetch_quota_ids
            orig_fetch_zen = md.fetch_zen_free_ids
            orig_fetch_remote = md.fetch_remote_ids
            md.fetch_quota_ids = lambda timeout=10: ["mimo-v2.6-flash", "glm-5.3", "new-model-xyz"]
            md.fetch_zen_free_ids = lambda timeout=10: []
            md.fetch_remote_ids = lambda timeout=10: None
            try:
                n = md.sync(force=True, dry_run=False)
                assert isinstance(n, int)
                # check models.json now contains new-model-xyz-go
                j = json.loads(md.MODELS_JSON.read_text())
                slugs = [m["slug"] for m in j["models"]]
                assert "new-model-xyz-go" in slugs
                assert len(j["models"]) == len(set(slugs))  # no dup
            finally:
                md.fetch_quota_ids = orig_fetch_quota
                md.fetch_zen_free_ids = orig_fetch_zen
                md.fetch_remote_ids = orig_fetch_remote
        finally:
            pathlib.Path.home = orig_home
            md.CODEX_HOME = orig_CODEX_HOME
            md.MODELS_JSON = orig_MODELS_JSON
            md.CACHE_DIR = orig_CACHE_DIR
            md.CACHE_FILE = orig_CACHE_FILE
            md.QUOTA_CACHE_FILE = orig_QUOTA_CACHE

def t_sync_quota_failure_no_clobber():
    with tempfile.TemporaryDirectory() as td:
        home = pathlib.Path(td)
        orig_home = pathlib.Path.home
        pathlib.Path.home = lambda: home
        orig_CODEX_HOME = md.CODEX_HOME
        orig_MODELS_JSON = md.MODELS_JSON
        orig_CACHE_DIR = md.CACHE_DIR
        orig_QUOTA_CACHE = md.QUOTA_CACHE_FILE
        try:
            md.CODEX_HOME = home / ".codex-deepseek"
            md.MODELS_JSON = md.CODEX_HOME / "models.json"
            md.CACHE_DIR = home / ".local/share/agent-relay"
            md.CACHE_DIR.mkdir(parents=True, exist_ok=True)
            md.QUOTA_CACHE_FILE = md.CACHE_DIR / "go_quota_cache.json"
            md.CODEX_HOME.mkdir(parents=True, exist_ok=True)
            md.MODELS_JSON.write_text(json.dumps({"models": [{"slug":"mimo-v2.6-flash-go","priority":1}]}))
            orig_fetch = md.fetch_quota_ids
            orig_zen = md.fetch_zen_free_ids
            orig_remote = md.fetch_remote_ids
            md.fetch_quota_ids = lambda timeout=10: None
            md.fetch_zen_free_ids = lambda timeout=10: []
            md.fetch_remote_ids = lambda timeout=10: None
            try:
                n = md.sync(force=True)
                assert n == 0, f"expected 0 but got {n}"
                j = json.loads(md.MODELS_JSON.read_text())
                assert len(j["models"]) == 1
            finally:
                md.fetch_quota_ids = orig_fetch
                md.fetch_zen_free_ids = orig_zen
                md.fetch_remote_ids = orig_remote
        finally:
            pathlib.Path.home = orig_home
            md.CODEX_HOME = orig_CODEX_HOME
            md.MODELS_JSON = orig_MODELS_JSON
            md.CACHE_DIR = orig_CACHE_DIR
            md.QUOTA_CACHE_FILE = orig_QUOTA_CACHE

# ---------- config / patch robustness ----------

def t_models_json_malformed():
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td)/"models.json"
        for bad in ["", "not json", "[]", "{}", '{"models": "not-a-list"}', '{"models": [{"slug": 123}]}']:
            p.write_text(bad)
            # load_models_json should not crash when used via sync? It does json.loads directly, may raise.
            # Test that our wrapper handles or raises predictably
            try:
                j = json.loads(p.read_text())
                # if it parses, check fallback
            except:
                pass

def t_patch_regex_various():
    # check patch.sh regex still matches after possible variable renames
    patterns = [
        'a.useHiddenModels&&i!==`amazonBedrock`',
        'i.useHiddenModels&&r!==`amazonBedrock`',
        'x.useHiddenModels&&y!==`amazonBedrock`',
        'o.useHiddenModels&&"amazonBedrock"!==a',     # 26.1103 字面量前置 + 双引号
        'a.useHiddenModels && i !== `amazonBedrock`',  # spaced should not match current regex
    ]
    regex = re.compile(r'useHiddenModels&&[^=!]*(["`]amazonBedrock["`]\s*!==|!==\s*["`]amazonBedrock["`])')
    for pat in patterns[:4]:
        assert regex.search(pat), f"should match {pat}"
    # spaced variant should not match, which is expected to trigger rebuild failure path (good)
    assert not regex.search(patterns[4])

def t_installer_key_validation():
    # simulate installer key checks: length <8 is suspicious
    def is_suspicious(k):
        return len(k.strip())>0 and len(k.strip())<8
    assert is_suspicious("short")
    assert not is_suspicious("sk-1234567890abcdef")
    assert not is_suspicious("")
    # test trimming
    assert not is_suspicious("  sk-12345678  ".strip())

def t_effective_levels_precedence():
    """覆盖层（手工实测）> models.dev > opencodex —— 2026-09-17 修正后的优先级。"""
    ov = {"glm-5.3": ["low", "high", "max"]}
    lv, manual = md._effective_levels(
        "glm-5.3", "glm-5.3", (1000000, ["medium"], None, "GLM 5.3", "opencode-go"), None, ov)
    assert lv == ["low", "high", "max"] and manual is True, (lv, manual)
    lv, manual = md._effective_levels(
        "hy3", "hy3", (256000, ["low", "medium"], None, "Hy3", "opencode-go"), None, ov)
    assert lv == ["low", "medium"] and manual is False, (lv, manual)
    lv, manual = md._effective_levels("x", "x", None, (1000, ["high"]), ov)
    assert lv == ["high"] and manual is False, (lv, manual)
    lv, manual = md._effective_levels("y", "y", None, None, ov)
    assert lv is None and manual is False, (lv, manual)
    # -free 剥后缀后的 lookup 也能命中覆盖层
    lv, manual = md._effective_levels("kimi-x-free", "kimi-x", None, None, {"kimi-x": ["low"]})
    assert lv == ["low"] and manual is True, (lv, manual)


def t_sync_heals_stale_levels():
    """老机器目录里的陈旧档位/上下文必须被同步纠正（覆盖层 > models.dev）。"""
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        cache = td / "cache"
        cache.mkdir(parents=True)
        # 全套隔离：连 CODEX_HOME 也要指到临时目录，否则 sync_desktop_whitelist /
        # backup 步骤会去写真机的 ~/.codex-deepseek（2026-09-17 踩过：把真 config.toml
        codex_home = td / "codex-home"
        codex_home.mkdir(parents=True)
        (codex_home / "config.toml").write_text(
            '[desktop]\nenabled-reasoning-efforts = ["low", "medium", "high"]\n')
        models_path = codex_home / "models.json"
        seed = {"models": [
            {"slug": "glm-5.3-go", "display_name": "GLM-5.3 (Go)", "priority": 1,
             "context_window": 99999, "max_context_window": 99999,
             "supported_reasoning_levels": [{"effort": "medium", "description": "stale"}],
             "default_reasoning_level": "medium", "input_modalities": ["text"]},
            {"slug": "kimi-k3-go", "display_name": "Kimi-K3 (Go)", "priority": 2,
             "context_window": 1048576, "max_context_window": 1048576,
             "supported_reasoning_levels": [{"effort": "high", "description": "stale"}],
             "default_reasoning_level": "high", "input_modalities": ["text"]},
        ]}
        models_path.write_text(json.dumps(seed, ensure_ascii=False))
        (cache / "reasoning_overrides.json").write_text(
            json.dumps({"kimi-k3": ["low", "high"]}, ensure_ascii=False))

        saved = {k: getattr(md, k) for k in
                 ("CODEX_HOME", "MODELS_JSON", "CACHE_DIR", "CACHE_FILE", "QUOTA_CACHE_FILE",
                  "ZEN_CACHE_FILE", "MODELSDEV_CACHE", "PRUNE_PENDING_FILE",
                  "fetch_quota_ids", "fetch_remote_ids", "fetch_zen_free_ids",
                  "fetch_upstream_details", "fetch_modelsdev")}
        mddev = {
            "glm-5.3": (1000000, ["low", "medium", "high"], {"input": ["text", "image"]},
                        "GLM 5.3", "opencode-go"),
            "kimi-k3": (1048576, ["low", "high", "max"], {"input": ["text"]},
                        "Kimi K3", "opencode-go"),
        }
        try:
            md.CODEX_HOME = codex_home
            md.MODELS_JSON = models_path
            md.CACHE_DIR = cache
            md.CACHE_FILE = cache / "go_models_cache.json"
            md.QUOTA_CACHE_FILE = cache / "go_quota_cache.json"
            md.ZEN_CACHE_FILE = cache / "zen_models_cache.json"
            md.MODELSDEV_CACHE = cache / "modelsdev_cache.json"
            md.PRUNE_PENDING_FILE = cache / "prune_pending.json"
            md.fetch_quota_ids = lambda timeout=None: ["glm-5.3", "kimi-k3"]
            md.fetch_remote_ids = lambda: []
            md.fetch_zen_free_ids = lambda: []
            md.fetch_upstream_details = lambda: {}
            md.fetch_modelsdev = lambda: mddev
            md.sync(force=True)
        finally:
            for k, v in saved.items():
                setattr(md, k, v)

        out = {m["slug"]: m for m in json.loads(models_path.read_text())["models"]}
        glm = out["glm-5.3-go"]
        assert glm["context_window"] == 1000000 and glm["max_context_window"] == 1000000, glm
        assert [l["effort"] for l in glm["supported_reasoning_levels"]] == ["low", "medium", "high"], glm
        assert glm["input_modalities"] == ["text", "image"], glm
        kimi = out["kimi-k3-go"]
        assert [l["effort"] for l in kimi["supported_reasoning_levels"]] == ["low", "high"], kimi
        assert kimi["default_reasoning_level"] == "low", kimi
        reg = json.loads((cache / "reasoning_registry.json").read_text())
        assert reg["kimi-k3"] == ["low", "high"], reg.get("kimi-k3")
        assert reg["glm-5.3"] == ["low", "medium", "high"], reg.get("glm-5.3")


def t_sync_heals_subq_default_and_metadata():
    with tempfile.TemporaryDirectory() as td:
        seed = _catalog_model("subq-savant-1.4-free-go")
        seed.update({
            "display_name": "SubQ Savant 1.4 Free (Go)",
            "context_window": 99999,
            "max_context_window": 99999,
            "input_modalities": ["text"],
            "supported_reasoning_levels": [
                {"effort": "low", "description": "stale"},
                {"effort": "high", "description": "stale"},
                {"effort": "max", "description": "stale"},
            ],
            "default_reasoning_level": "low",
        })
        saved = _setup_catalog_env(td, [seed], ["subq-savant-1.4-free"], live=True)
        models_path = md.MODELS_JSON
        try:
            md.REASONING_OVERRIDES.write_text(
                json.dumps({"subq-savant-1.4-free": ["low", "high", "max"]})
            )
            md.fetch_modelsdev = lambda timeout=10: {
                "subq-savant-1.4-free": (
                    4194304,
                    ["low", "high", "max"],
                    {"input": ["text", "image", "pdf"]},
                    "SubQ Savant 1.4 Free",
                    "opencode-go",
                )
            }
            md.sync(force=True)
        finally:
            _restore_catalog_env(saved)

        out = {m["slug"]: m for m in json.loads(models_path.read_text())["models"]}
        subq = out["subq-savant-1.4-free-go"]
        assert subq["context_window"] == 4194304, subq
        assert subq["max_context_window"] == 4194304, subq
        assert subq["input_modalities"] == ["text", "image"], subq
        assert [x["effort"] for x in subq["supported_reasoning_levels"]] == ["low", "high", "max"], subq
        assert subq["default_reasoning_level"] == "high", subq


# ---------- 悬停提示：存量条目也要归一化（2026-10-14）----------

def t_sync_normalizes_all_descriptions():
    """旧英文样板（"OpenCode Go model (...), routed via ... auto-discovered ..."）
    必须被改写成中文一行，且是**每一轮 sync 都归一化**。

    2026-10-14 的坑：normalize_descriptions 原来只作用在「缓存文件」和「本轮新建的
    条目」上，写 models.json 的那条路径根本没调用它 —— 结果 37 个模型里只有 4 个
    （这两天新加的）是中文提示，其余 33 个还是英文样板，选择器里两种风格混着。
    这条测试锁死：一轮 sync 之后目录里一个英文样板都不许剩。
    同时它还是「提前 return」的回归锁：数据源全部喂成与目录相同的值（除描述外没有
    任何字段该变），如果归一化没被算作变化，脚本会提前 return 不写盘，断言立刻红。
    """
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        cache = td / "cache"
        cache.mkdir(parents=True)
        codex_home = td / "codex-home"
        codex_home.mkdir(parents=True)
        (codex_home / "config.toml").write_text(
            '[desktop]\nenabled-reasoning-efforts = ["low", "high"]\n')
        models_path = codex_home / "models.json"
        seed = {"models": [
            {"slug": "glm-5.3-go", "display_name": "GLM-5.3 (Go)", "priority": 1,
             "context_window": 1000000, "max_context_window": 1000000,
             "description": ("OpenCode Go subscription model (glm-5.3), routed via "
                             "opencode.ai Zen/Go proxy. new, $15/mo"),
             "supported_reasoning_levels": [{"effort": "low", "description": "x"},
                                            {"effort": "high", "description": "y"}],
             "default_reasoning_level": "low", "input_modalities": ["text"]},
            {"slug": "kimi-k3-go", "display_name": "Kimi-K3 (Go)", "priority": 2,
             "context_window": 1048576, "max_context_window": 1048576,
             "description": ("OpenCode Go model (kimi-k3), routed via opencode.ai "
                             "Zen/Go proxy. auto-discovered 2026-09-11"),
             "supported_reasoning_levels": [{"effort": "high", "description": "z"}],
             "default_reasoning_level": "high", "input_modalities": ["text"]},
        ]}
        models_path.write_text(json.dumps(seed, ensure_ascii=False))
        saved = {k: getattr(md, k) for k in
                 ("CODEX_HOME", "MODELS_JSON", "CACHE_DIR", "CACHE_FILE", "QUOTA_CACHE_FILE",
                  "ZEN_CACHE_FILE", "MODELSDEV_CACHE", "PRUNE_PENDING_FILE",
                  "fetch_quota_ids", "fetch_remote_ids", "fetch_zen_free_ids",
                  "fetch_upstream_details", "fetch_modelsdev")}
        try:
            md.CODEX_HOME = codex_home
            md.MODELS_JSON = models_path
            md.CACHE_DIR = cache
            md.CACHE_FILE = cache / "go_models_cache.json"
            md.QUOTA_CACHE_FILE = cache / "go_quota_cache.json"
            md.ZEN_CACHE_FILE = cache / "zen_models_cache.json"
            md.MODELSDEV_CACHE = cache / "modelsdev_cache.json"
            md.PRUNE_PENDING_FILE = cache / "prune_pending.json"
            md.fetch_quota_ids = lambda timeout=None: ["glm-5.3", "kimi-k3"]
            md.fetch_remote_ids = lambda: []
            md.fetch_zen_free_ids = lambda: []
            md.fetch_upstream_details = lambda: {}
            md.fetch_modelsdev = lambda: {
                "glm-5.3": (1000000, ["low", "high"], {"input": ["text"]}, "GLM 5.3", "opencode-go"),
                "kimi-k3": (1048576, ["high"], {"input": ["text"]}, "Kimi K3", "opencode-go"),
            }
            md.sync(force=True)
        finally:
            for k, v in saved.items():
                setattr(md, k, v)

        out = {m["slug"]: m for m in json.loads(models_path.read_text())["models"]}
        assert len(out) == 2, out.keys()
        for slug, m in out.items():
            d = m["description"]
            assert d.startswith(m["display_name"] + " · "), (slug, d, m["display_name"])
            assert "上下文 " in d and "档位 " in d, (slug, d)
            assert "routed via" not in d and "auto-discovered" not in d, (slug, d)
        assert "上下文 1M" in out["glm-5.3-go"]["description"], out["glm-5.3-go"]["description"]
        assert "档位 low/high" in out["glm-5.3-go"]["description"], out["glm-5.3-go"]["description"]


# ---------- 显示名：GPT 前缀（2026-09-24）----------

def t_display_name_gpt_prefix_safe():
    """Codex 选择器会吃掉开头的 "GPT-"（"GPT-6-Luna (Go)" 显示成 "6 Luna (Go)"）——
    所以显示名里不许出现 GPT- 前缀，任何 GPT 模型都必须是 "GPT 6 Luna" 这种空格写法。
    这条是规则，不是单模型补丁：以后新增 gpt-7 / gpt-9 自动生效。
    """
    assert md._display_name_for("gpt-6-luna", "Go", "GPT 6 Luna") == "GPT 6 Luna (Go)"
    assert md._display_name_for("gpt-6-luna", "Go", None) == "GPT 6 Luna (Go)"
    assert md._display_name_for("gpt-7-ultra", "Go", "GPT 7 Ultra") == "GPT 7 Ultra (Go)"
    assert md._display_name_for("gpt-9-turbo-free", "Zen", "GPT 9 Turbo Free") == "GPT 9 Turbo Free (Zen)"
    # 别的模型不许被顺手改掉（MiMo/DeepSeek 的连字符是刻意保留的）
    assert md._display_name_for("mimo-v2.6-flash", "Go", "MiMo-V2.6-Flash") == "MiMo-V2.6-Flash (Go)"
    assert md._display_name_for("deepseek-v4.1-flash", "Go", "DeepSeek V4.1 Flash") == "DeepSeek-V4.1-Flash (Go)"
    # 兜底（没有官方名、只能拿 id 拼）也要守规矩
    assert md._display_name_for("gpt-8-mini", "Go", None) == "GPT 8 Mini (Go)"
    for rid, sfx in [("gpt-6-luna", "Go"), ("gpt-7-ultra", "Go"), ("gpt-9-turbo-free", "Zen")]:
        name = md._display_name_for(rid, sfx, None)
        assert not name.startswith("GPT-"), f"{rid} 还是 GPT- 开头：{name}"


def t_display_name_tracks_official_for_space_models():
    assert md._display_name_for("hy4-flash", "Go", "Hy4 flash") == "Hy4 flash (Go)"
    assert md._display_name_for("hy4-flash", "Go", "Hy4 Flash Next") == "Hy4 Flash Next (Go)"
    assert md._display_name_for("longcat-2.5", "Go", "LongCat-2.5") == "LongCat-2.5 (Go)"
    assert md._display_name_for("beam-contributor", "Go", "Beam Contributor") == "Beam Contributor (Go)"
    assert md._display_name_for("step-5", "Go", "Step 5") == "Step 5 (Go)"
    assert md._display_name_for("iceman-contributor-free", "Go", "Iceman Contributor Free") == "Iceman Contributor Free (Go)"


# ---------- 原子写并发（2026-11-21）----------

def t_atomic_write_concurrent_processes():
    """ensure-relay 和安装器同时触发 model_discovery 时，旧实现固定写 models.tmp：
    先完成的进程把 tmp rename 走，另一个 replace 直接 FileNotFoundError。
    现在每次 mkstemp 唯一临时文件，4 个进程并发写也都必须成功且不留垃圾。"""
    d = tempfile.mkdtemp(prefix="md-atomic-")
    target = os.path.join(d, "models.json")
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('md', sys.argv[1])\n"
        "md = importlib.util.module_from_spec(spec); spec.loader.exec_module(md)\n"
        "from pathlib import Path\n"
        "p = Path(sys.argv[2]); tag = sys.argv[3]\n"
        "for i in range(30):\n"
        "    md._atomic_write_text(p, ('%s-%d\\n' % (tag, i)) * 5000)\n"
    )
    procs = [subprocess.Popen(
        [sys.executable, "-c", code, os.path.join(ROOT, "model_discovery.py"), target, tag],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for tag in ("a", "b", "c", "d")]
    errs = []
    for p in procs:
        _, err = p.communicate(timeout=60)
        if p.returncode != 0:
            errs.append(err.decode()[-400:])
    try:
        assert not errs, errs
        data = open(target, encoding="utf-8").read()
        assert data.startswith(("a-", "b-", "c-", "d-")), data[:20]
        leftovers = [f for f in os.listdir(d) if f != "models.json"]
        assert not leftovers, leftovers
    finally:
        shutil.rmtree(d, ignore_errors=True)


for name, fn in list(globals().items()):
    if name.startswith("t_"):
        check(name, fn)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    for n,e in FAIL:
        print(f"  !! {n}: {e}")
    sys.exit(1)
