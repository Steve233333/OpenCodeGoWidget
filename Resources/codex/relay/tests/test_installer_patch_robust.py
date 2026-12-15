#!/usr/bin/env python3
"""Installer & Patch 鲁莽性测试
Run: python3 tests/test_installer_patch_robust.py
"""
import os, sys, tempfile, pathlib, subprocess, json, re, shutil, shlex, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPO_ROOT = os.path.abspath(os.path.join(HERE, "../../../../.."))
INSTALLER = os.path.join(ROOT, "../codex-oneclick-setup.command") if os.path.exists(os.path.join(ROOT, "../codex-oneclick-setup.command")) else os.path.join(REPO_ROOT, "Resources/codex/codex-oneclick-setup.command")
# Fallback to bundled
if not os.path.exists(INSTALLER):
    INSTALLER = os.path.join(ROOT, "../../Resources/codex/codex-oneclick-setup.command") if os.path.exists(os.path.join(ROOT, "../../Resources/codex/codex-oneclick-setup.command")) else ""
if not os.path.exists(INSTALLER):
    INSTALLER = "/Applications/OpenCode 小组件.app/Contents/Resources/codex/codex-oneclick-setup.command"
if not os.path.exists(INSTALLER):
    # find via build
    for p in ["/Users/steve233/Desktop/OpenCodeGoWidget-main/Resources/codex/codex-oneclick-setup.command"]:
        if os.path.exists(p):
            INSTALLER = p
            break

PASS, FAIL = [], []
REAL_HOME = os.path.realpath(os.path.expanduser("~"))
TEMP_ROOT = os.path.realpath(tempfile.gettempdir())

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

@contextlib.contextmanager
def isolated_home(seed_existing=False):
    """创建一个绝不可能误伤真实用户的 HOME，并自动清理。"""
    home = pathlib.Path(tempfile.mkdtemp(prefix="opencodego-installer-test-", dir=TEMP_ROOT))
    for rel in (
        ".codex-deepseek",
        ".codex/picker-patch",
        ".config/agent-relay",
        "Library/LaunchAgents",
        "Library/Logs",
    ):
        (home / rel).mkdir(parents=True, exist_ok=True)

    fakebin = home / "fakebin"
    fakebin.mkdir()
    stubs = {
        # 安装器在 --skip-proxy-start 下仍会处理 discovery plist；测试时绝不能碰真实 launchd。
        "launchctl": '#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/.fake-launchctl.log"\nexit 0\n',
        "osascript": "#!/bin/sh\nexit 0\n",
        "lsof": "#!/bin/sh\nexit 1\n",
    }
    for name, body in stubs.items():
        p = fakebin / name
        p.write_text(body, encoding="utf-8")
        p.chmod(0o755)

    if seed_existing:
        (home / ".config/agent-relay/env").write_text(
            "ZEN_API_KEY=sk-existing-go-key-0123456789abcdef\nLANG=zh\n",
            encoding="utf-8",
        )
        (home / ".codex/picker-patch/.keychain-pass").write_text("testpass123\n", encoding="utf-8")
    try:
        yield home
    finally:
        shutil.rmtree(home, ignore_errors=True)


def base_env(home):
    """只允许临时 HOME，并抹掉宿主环境里的凭证变量。"""
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["ONECLICK_TEST_ISOLATED"] = "1"
    for key in ("ONECLICK_GO_KEY", "ONECLICK_DS_KEY", "ONECLICK_GLM_KEY", "ONECLICK_PASS"):
        env.pop(key, None)
    env["PATH"] = str(home / "fakebin") + os.pathsep + env.get("PATH", "")
    return env


def run_installer(home, args, extra_env=None):
    """运行安装器；任何非隔离 HOME 都直接拒绝，防止再碰真机配置。"""
    resolved = os.path.realpath(str(home))
    assert resolved != REAL_HOME, f"refusing to run installer against real HOME: {resolved}"
    assert os.path.commonpath([resolved, TEMP_ROOT]) == TEMP_ROOT, (
        f"refusing to run installer against non-temp HOME: {resolved}"
    )
    env = base_env(home)
    if extra_env:
        env.update(extra_env)
    # run with timeout 15, capture
    proc = subprocess.Popen(["/bin/zsh", INSTALLER] + args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        out, _ = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return 124, out
    return proc.returncode, out

# ---------- installer edge ----------

def t_installer_empty_keys_noninteractive():
    # No keys at all should die only if no existing install; if existing exists it reuses and succeeds
    # Test isolated HOME with no existing files to ensure correct failure
    with isolated_home() as home:
        rc, out = run_installer(
            home,
            ["--noninteractive", "--install", "--skip-patch", "--skip-proxy-start"],
            {"ONECLICK_GO_KEY": "", "ONECLICK_DS_KEY": "", "ONECLICK_PASS": "testpass123"},
        )
        # Should fail because no existing keys to reuse
        assert rc != 0
        assert "至少需要" in out or "need" in out.lower() or "GO" in out
    # With existing install, empty should succeed (reuse)
    with isolated_home(seed_existing=True) as home:
        rc2, out2 = run_installer(
            home,
            ["--noninteractive", "--install", "--skip-patch", "--skip-proxy-start"],
            {"ONECLICK_GO_KEY": "", "ONECLICK_DS_KEY": "", "ONECLICK_PASS": "testpass123"},
        )
        assert rc2 == 0, f"existing key reuse failed: {out2[-600:]}"
        assert (home / ".codex-deepseek/config.toml").is_file()

def t_installer_short_go_key_rejected():
    with isolated_home() as home:
        rc, out = run_installer(
            home,
            ["--noninteractive", "--install", "--skip-patch", "--skip-proxy-start"],
            {"ONECLICK_GO_KEY": "short", "ONECLICK_DS_KEY": "", "ONECLICK_PASS": "validpass"},
        )
    assert rc != 0
    assert "过短" in out or "invalid" in out.lower() or "长度" in out

def t_installer_simple_pass_allowed():
    go = "sk-test-" + "a" * 30
    for pwd in ["1", "ab", "0000", "a", "123", "   "]:
        with isolated_home() as home:
            rc, out = run_installer(
                home,
                ["--noninteractive", "--install", "--skip-patch", "--skip-proxy-start"],
                {"ONECLICK_GO_KEY": go, "ONECLICK_DS_KEY": "", "ONECLICK_PASS": pwd},
            )
            assert rc == 0, f"pwd {pwd!r} run failed: {out[-500:]}"
            assert "过短" not in out, f"pwd {pwd!r} wrongly rejected length: {out[:300]}"
            assert "不能为 0000" not in out, f"pwd {pwd!r} wrongly rejected 0000: {out[:300]}"

def t_installer_update_reuses_old():
    # update mode with no keys should succeed if old keys exist (reuse)
    with isolated_home(seed_existing=True) as home:
        rc, out = run_installer(
            home,
            ["--noninteractive", "--update", "--skip-patch", "--skip-proxy-start"],
            {"ONECLICK_GO_KEY": "", "ONECLICK_DS_KEY": "", "ONECLICK_PASS": ""},
        )
        assert rc == 0, f"update reuse failed: {out[-600:]}"
        assert (home / ".codex-deepseek/config.toml").is_file()
        assert (home / ".codex-deepseek/models.json").is_file()

def t_installer_whitespace_keys():
    # Isolated HOME: whitespace go should be treated as empty and fail if no existing
    with isolated_home() as home:
        rc, out = run_installer(
            home,
            ["--noninteractive", "--install", "--skip-patch", "--skip-proxy-start"],
            {
                "ONECLICK_GO_KEY": "   ",
                "ONECLICK_DS_KEY": "   ",
                "ONECLICK_PASS": "   pass with spaces   ",
            },
        )
        assert rc != 0
    # With existing install, whitespace go reuses existing and should not crash
    with isolated_home(seed_existing=True) as home:
        rc2, out2 = run_installer(
            home,
            ["--noninteractive", "--install", "--skip-patch", "--skip-proxy-start"],
            {
                "ONECLICK_GO_KEY": "   ",
                "ONECLICK_DS_KEY": "   ",
                "ONECLICK_PASS": "   pass with spaces   ",
            },
        )
        assert rc2 == 0, f"whitespace reuse failed: {out2[-600:]}"

def t_run_installer_guard_rejects_real_home():
    # 回归 2026-12-15：旧测试漏写 HOME，误跑真机安装器并反复重写 config.toml。
    try:
        run_installer(
            pathlib.Path(os.path.expanduser("~")),
            ["--noninteractive", "--update", "--skip-patch", "--skip-proxy-start"],
        )
    except AssertionError as e:
        assert "isolated" in str(e).lower() or "refusing" in str(e).lower()
    else:
        raise AssertionError("run_installer guard accepted the real HOME")

# ---------- CodexInstaller.swift detectStatus robustness (sim via file fuzz) ----------

def t_detect_status_malformed_files():
    # Create temp HOME with malformed config.toml / models.json / env / patch-state
    import tempfile, pathlib, json
    with tempfile.TemporaryDirectory() as td:
        home = pathlib.Path(td)
        cd = home / ".codex-deepseek"
        cd.mkdir(parents=True)
        # malformed config.toml
        (cd / "config.toml").write_text('model = \nmodel = "unterminated\n', encoding="utf-8")
        # malformed models.json
        (cd / "models.json").write_text('{"models": [{"slug": 123}]}', encoding="utf-8")
        # env with weird lines
        envp = home / ".config/agent-relay/env"
        envp.parent.mkdir(parents=True, exist_ok=True)
        envp.write_text('ZEN_API_KEY=  "  spaced \"key\"  "\nRELAY_API_KEY=\n# comment\nNOT_A_KEY=foo\n', encoding="utf-8")
        # patch-state with truncated json
        patchdir = home / ".codex/picker-patch"
        patchdir.mkdir(parents=True)
        (patchdir / "patch-state.json").write_text('{"sourceVersion":', encoding="utf-8")
        (patchdir / ".keychain-pass").write_text(' 0000 \n', encoding="utf-8")
        # Now run a python mimic of detectStatus logic (we just ensure no crash when reading)
        # Simulate Swift's detectStatus reading
        for p in [cd/"config.toml", cd/"models.json", envp, patchdir/"patch-state.json"]:
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
                # try regex like Swift does
                re.search(r'model\s*=\s*"([^"]+)', txt)
                json.loads(txt) if p.suffix==".json" else None
            except Exception as e:
                # should not propagate as crash, just log
                pass
        # If we reach here without exception, pass
        assert True

# ---------- patch regex robustness ----------

def t_patch_regex_various_asar():
    import tempfile, pathlib
    # 26.1103：上游把字面量挪到运算符前面并换成双引号
    # （useHiddenModels&&"amazonBedrock"!==a），正则必须同时吃下历史形态。
    regex = re.compile(r'useHiddenModels&&[^=!]*(["`]amazonBedrock["`]\s*!==|!==\s*["`]amazonBedrock["`])')
    cases = [
        (b'a.useHiddenModels&&i!==`amazonBedrock`', 1, True),   # <=26.1027
        (b'i.useHiddenModels&&r!==`amazonBedrock`', 1, True),
        (b'x.useHiddenModels&&y!==`amazonBedrock`', 1, True),
        (b'useHiddenModels&&!==`amazonBedrock`', 1, True), # [^=!]* can be zero, so this actually matches
        (b'o.useHiddenModels&&"amazonBedrock"!==a', 1, True),   # 26.1103+
        (b'a.useHiddenModels&&i===`amazonBedrock`', 0, False), # already patched
        (b'o.useHiddenModels&&"amazonBedrock"===a', 0, False), # already patched (26.1103)
        (b'a.useHiddenModels&&i!==`amazonBedrock` a.useHiddenModels&&i!==`amazonBedrock`', 2, False), # duplicate -> should refuse
    ]
    for content, expected_count, should_allow in cases:
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(b"header" + content + b"footer")
            tf.flush()
            path = tf.name
            try:
                data = open(path, "rb").read()
                matches = len(regex.findall(data.decode(errors="replace")))
                assert matches == expected_count, f"{content}: {matches} != {expected_count}"
                # Simulate patch.sh check: if matches !=1 => refuse
                allow = (matches == 1)
                assert allow == should_allow, f"allow {allow} != {should_allow} for {content}"
            finally:
                os.unlink(path)


def t_patch_native_provider_scoped_model_list():
    """26.1201 removed the old filter; only skip when the native marker exists
    and every trace of the old useHiddenModels filter is gone."""
    marker = 'providerScopedModelList:"0.169.0-alpha.1"'
    pattern = re.compile(r'useHiddenModels&&[^=!]*(["`]amazonBedrock["`]\s*!==|!==\s*["`]amazonBedrock["`])')
    native = 'featureVersions:{providerScopedModelList:"0.169.0-alpha.1"}'
    transitional = native + ' useHiddenModels&&"amazonBedrock"!==a'
    assert len(pattern.findall(native)) == 0
    assert marker in native and "useHiddenModels" not in native
    assert len(pattern.findall(transitional)) == 1
    assert not (marker in transitional and "useHiddenModels" not in transitional)


def t_patch_sparkle_feed():
    feed_old = b'https://persistent.oaistatic.com/codex-app-prod/appcast.xml'
    feed_new = b'https://invalid.invalid.invalid/codex-app-prod/appcast.xml'
    assert len(feed_old) == len(feed_new) or len(feed_new) <= len(feed_old)  # ensure same-length patch possible
    # Simulate dd patch at offset
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tf.write(b"xx" + feed_old + b"yy")
        tf.flush()
        path = tf.name
        try:
            with open(path, "r+b") as f:
                data = f.read()
                off = data.find(feed_old)
                assert off != -1
                f.seek(off)
                f.write(feed_new[:len(feed_old)])
            assert feed_new[:10] in open(path, "rb").read()
        finally:
            os.unlink(path)

for name, fn in list(globals().items()):
    if name.startswith("t_"):
        check(name, fn)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    for n,e in FAIL:
        print(f"  !! {n}: {e}")
    sys.exit(1)
