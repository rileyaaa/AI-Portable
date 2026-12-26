"""Exercise packaged native CLIs and the actual relocated RESET BAT without an account."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parents[1] / "ai-windows"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


R3_AUTH = ("data/codex/auth/auth-browser.json", "data/codex/auth/auth-account-json.json",
           "data/antigravity/auth/auth-google-antigravity.dat", "home/auth.json",
           "home/auth-browser.json", "home/auth-account-json.json",
           "home/auth-google-antigravity.dat")


def no_new_auth(root):
    check(not any((root / n).exists() for n in R3_AUTH)
          and not any("oauth-token" in p.name for p in (root/"antigravity/home").rglob("*") if p.is_file()),
          "Unsigned package unexpectedly created a credential")


def native(root, host, recovery, harness):
    call = recovery["call"]
    pin_c = json.loads((root / "cores/codex/runtime-manifest.json").read_bytes())["version"]
    pin_g = json.loads((root / "cores/antigravity/antigravity-core.json").read_bytes())["version"]
    for option, version in (("--codex", pin_c), ("--antigravity", pin_g)):
        rc, out = call(root, host, harness, ("启动AI.bat", option, "--version"))
        key = rb"(?<![0-9.])" + re.escape(version.encode("ascii")) + rb"(?![0-9.a-zA-Z-])"
        check(rc == 0 and re.search(key, out), "BAT/native core version mismatch: " + option)
    for selector in (("--antigravity-check",), ("models", "--help"), ("login", "--help")):
        rc, out = call(root, host, harness, ("启动AI.bat", "--antigravity", *selector))
        check(rc == 0 and out, "Google packaged command failed: " + selector[0])
    recovery["observe"](root, host, harness, after=True)
    recovery["isolation"](root, host, harness)
    # Complete unchanged tool/browser fingerprints were checked during packaging.
    # Chromium is actually launched by the bounded parallel test.
    for binary, args in (("tool/node/node.exe", ["--version"]),
                         ("tool/python/python.exe", ["-I", "-B", "-c", "import ssl, sqlite3, sys; print(sys.version_info.major)"])):
        result = subprocess.run([str(root / binary), *args], cwd=root,
                                env=harness["fixture_environment"](host), stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=25)
        check(result.returncode == 0 and result.stdout.strip(), "Native package-owned tool smoke failed")
    no_new_auth(root)
    print("NATIVE_BAT_VERSION_STATUS_ISOLATION_TOOLS=PASS no_new_auth")


def google_menu_readback(root, host, harness, expected):
    # No sign-in or native chat is selected. Reopen the actual BAT, G,
    # and the More page only, where the persisted settings are visible.
    pref = root/"antigravity/home/menu.json"
    check(pref.read_bytes() == expected, "Google menu bytes before reopening")
    with harness["Console"](root, harness["fixture_environment"](host), columns=215, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("Google 设置")
        terminal.need("模型与思考强度：fixture-menu-model")
        terminal.send("4")
        terminal.need("工作目录：work/demo_google")
        terminal.need("终端显示：始终原位显示（不切备用缓冲）")
        terminal.need("用量与输出：全部指标，减少工具输出和动画")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
    check(pref.read_bytes() == expected, "Google menu bytes after reopening")
    print("R3_GOOGLE_REAL_BAT_MENU_REOPEN=PASS saved model, saved workspace, screen and display; no native account launch")


class RetainedMcpTurn:
    """Only discover and list tabs from the two owned fixture MCP servers."""
    marker = "r3-retained-mcp-round-trip-ok"
    names = ("r3_retained_codex", "r3_retained_extension")
    pending = "r3_pending_recovery"

    def __init__(self, model, enabled):
        self.model = model
        self.enabled = enabled
        self.calls = []
        self.finished = False

    def result(self):
        self.finished = True
        return {"id": "msg_r3_mcp_final", "type": "message", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": self.marker, "annotations": []}]}

    def handle(self, body, _):
        entries = list(self.model.tool_entries(body.get("tools", [])))
        custom = next(((ns, t) for ns, t in entries if t.get("type") == "custom"
                       and t.get("name") == "exec"), None)
        if self.calls and self.calls[0] == "r3-retained-code":
            output = self.model.call_output(body, self.calls[0])
            check(bool(output) and "r3-retained-code-ok" in json.dumps(output),
                  "Native Code Mode did not confirm actual retained MCP discovery and read operations")
            return self.result()
        if custom is not None and not self.calls:
            ns, item = custom
            # Actual Code Mode tool discovery, not generated config text.
            # A disabled/pending server must not expose ANY tool. An enabled
            # server must accept its native, read-only list_tabs call.
            code = (
                "const names=" + json.dumps(self.names) + ";"
                "const enabled=" + json.dumps(self.enabled) + ";"
                "for(const name of names){"
                " const matching=ALL_TOOLS.filter(x=>x.name.includes(name));"
                " if(Boolean(matching.length)!==enabled)throw Error('retained MCP activation mismatch');"
                " if(enabled){const t=matching.find(x=>x.name.endsWith('list_tabs'));"
                " if(!t)throw Error('retained MCP list_tabs missing');"
                " const r=await tools[t.name]({});"
                " if(r.isError||!JSON.stringify(r).includes('[]'))throw Error('native MCP list_tabs failed');}}"
                "if(ALL_TOOLS.some(x=>x.name.includes(" + json.dumps(self.pending) + ")))"
                " throw Error('pending original exposed tools');"
                "text('r3-retained-code-ok');"
            )
            ident = "r3-retained-code"
            self.calls.append(ident)
            result = {"type": "custom_tool_call", "call_id": ident, "name": item["name"], "input": code}
            if ns is not None:
                result["namespace"] = ns
            return result
        # Older/direct catalogue: inspect its actual tool names. Each real
        # local list_tabs output must be received before the next call.
        def matches(name):
            return [(ns, t) for ns, t in entries if name in str(ns) + str(t.get("name", ""))]
        check(not matches(self.pending), "Pending original became a native MCP")
        check(all(bool(matches(name)) == self.enabled for name in self.names),
              "Native retained MCP activation mismatch")
        if not self.enabled:
            return self.result()
        if self.calls:
            output = self.model.call_output(body, self.calls[-1])
            encoded = json.dumps(output)
            check(bool(output) and "[]" in encoded and "Reader failed:" not in encoded
                  and '"isError": true' not in encoded,
                  "Actual retained MCP list_tabs did not return the owned empty list")
        if len(self.calls) == len(self.names):
            return self.result()
        selected = next(((ns,t) for ns,t in matches(self.names[len(self.calls)])
                         if t.get("type") == "function" and t.get("name","").endswith("list_tabs")),None)
        check(selected is not None,"Retained native list_tabs tool missing")
        ns,item = selected
        ident = "r3-retained-direct-" + str(len(self.calls))
        self.calls.append(ident)
        result = {"type":"function_call","call_id":ident,"name":item["name"],"arguments":"{}"}
        if ns is not None:
            result["namespace"] = ns
        return result


def load_model_helper():
    spec = importlib.util.spec_from_file_location("r3_reset_local_provider",
            HERE.parents[1] / "tests/check_codex_browser_mcp.py")
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    return model


def mcp_reset_readback(root, host, recovery, harness, values):
    """The actual packaged launchers and normal native MCP task, no real account."""
    import tomllib
    personal=("home/portable-extensions.toml","home/portable-extensions.legacy.toml",
              "extensions/mcp/codex.toml","antigravity/home/.gemini/config/mcp_config.json")
    check(all((root/rel).read_bytes()==values[rel] for rel in personal),"MCP setting byte witness after reset")
    # Google has an official unauthenticated local MCP list command. No
    # tool action, browser authorization, cloud model or device is requested.
    code,out=recovery["call"](root,host,harness,("启动AI.bat","--antigravity","mcp","list"))
    google_seen=code==0 and b"r3_retained_google" in out
    if not google_seen:
        # Genuine account-gated upstream behavior is an unmet proof, not a
        # successful MCP consumption or a product defect. Other failures
        # remain hard failures.
        text=out.decode("utf-8","replace").casefold()
        check(code!=0 and any(marker in text for marker in ("not logged in","not signed in",
                  "please sign in","authentication required","尚未登录","未登录")),
              "Native Google MCP list failed outside the signed-out boundary")
        print("R3_GOOGLE_MCP_NATIVE=NOT_RUN_AUTH retained valid file, official account required",flush=True)
    check(not any(path.stat().st_size for path in (root/"antigravity/home").rglob("*oauth-token*") if path.is_file()),
          "Signed-out Google MCP list created credentials")
    fixture=root/"env.local.ps1"
    check(not fixture.exists(),"No pre-existing private local settings in the test ZIP")
    # The reset witness wins over env.local.ps1. Point that same file at
    # the disposable loopback provider, then restore its exact original bytes.
    api = root / "config/api.env"
    witness = values["config/api.env"]
    check(api.read_bytes() == witness, "Unexpected API state before MCP readback")
    model = load_model_helper()
    native_model = "gpt-6-sol"  # Same pinned loopback model fixture used in the passing dual-CLI gate.
    names=set(RetainedMcpTurn.names)
    # The unified launcher intentionally rejects ALL mcp/plugin management
    # subcommands, including list. Verify the existing guard, then use only
    # the normal supported task entry to exercise the real native provider.
    rc, denied = recovery["call"](root,host,harness,("启动AI.bat","--codex","--portable-auth=api","mcp","list","--json"))
    check(rc != 0 and b"MCP" in denied and b"Plugin" in denied,
          "Expected existing MCP management boundary was not observed")
    print("R3_RESET_MCP_MANAGEMENT_GUARD=PASS", flush=True)
    try:
        for enabled in (False,True,False):
            model.MODEL_REQUESTS.clear()
            model.MODEL_ERRORS.clear()
            turn = RetainedMcpTurn(model,enabled)
            with model.serving(model.provider("",model=native_model,handler=turn.handle,max_requests=4)) as port:
                print("R3_RESET_MCP_LOOPBACK_START enabled="+str(enabled), flush=True)
                api.write_bytes((f"base_url = http://127.0.0.1:{port}/v1\n"
                                 "api_key = synthetic-reset-mcp-test-only\n"
                                 f"model = {native_model}\n").encode("ascii"))
                fixture.write_text(
                    '$env:CODEX_AUTH_MODE = "api"\n'
                    '$env:CODEX_PROVIDER_MODE = "custom_provider"\n'
                    '$env:CODEX_DISABLE_WEBSOCKET = "true"\n'
                    '$env:CODEX_PROXY_ENABLED = "false"\n'
                    '$env:CODEX_PORTABLE_ALLOW_USER_MCP = "true"\n',encoding="utf-8")
                command=("启动AI.bat","--codex","--portable-auth=api",
                         *(("--portable-extensions",) if enabled else ()),"exec","--skip-git-repo-check",
                         "--json","Check the owned retained read-only MCP tools.")
                code,out=recovery["call"](root,host,harness,command)
                no_new_auth(root)
                check(code==0 and turn.finished and turn.marker.encode() in out and not model.MODEL_ERRORS,
                      "Native retained MCP normal task failed: rc=%s requests=%d errors=%d" %
                      (code,len(model.MODEL_REQUESTS),len(model.MODEL_ERRORS)))
            cfg=tomllib.loads((root/"home/config.toml").read_text(encoding="utf-8-sig"))
            actual=set(cfg.get("mcp_servers",{}))
            check((names<=actual) if enabled else (not names&actual),
                  "Generated config did not honor the explicit task opt-in")
            check(RetainedMcpTurn.pending not in actual,"Pending original must not override active configuration")
            check(all((root/rel).read_bytes()==values[rel] for rel in personal),
                  "Native task or repeat launch rewrote personal settings")
            print("R3_RESET_MCP_NATIVE_TASK=PASS enabled="+str(enabled)+" real loopback native tool catalogue",flush=True)
    finally:
        api.write_bytes(witness)
        if fixture.is_file():
            fixture.unlink()
    print("R3_RESET_NATIVE_MCP_SETTINGS=PASS four personal slots unchanged, Codex disabled/enabled/disabled actual native normal task; Google native listing="+("PASS" if google_seen else "NOT_RUN_AUTH")+"; no live account or external action",flush=True)
    return google_seen


def reset(archive, recovery, harness):
    with tempfile.TemporaryDirectory(prefix="ai-cleanproof-", dir=os.environ["RUNNER_TEMP"]) as d:
        lab = Path(d)
        host = lab / "empty-host"
        host.mkdir()
        root = recovery["stage"](archive, lab / "中文 RESET", os.environ["AI_VERIFIED_ARCHIVE_SHA256"])
        r3_layout = (root/"config/codex.toml").is_file() and (root/"config/antigravity.toml").is_file()
        if r3_layout:
            menu = runpy.run_path(str(HERE.parents[1] / "tests/test_r3_menu.py"))
            menu["exercise"](root, harness)
            no_new_auth(root)
        recovery["backup_entry"](root, host, harness)
        fixtures = recovery["witness"](root, candidate=True, r3_layout=r3_layout)
        if r3_layout:
            values = fixtures[0]
            recovery["drive"](root, host, harness, fixtures, refusal=False, keep_work=True)
            recovery["drive"](root, host, harness, fixtures, refusal=False, approval=True, keep_work=True)
            check((root/"work/demo_google/reset.txt").read_bytes() == values["work/demo_google/reset.txt"],
                  "keep-work must preserve selected project bytes")
            # Reopen the persistent launcher menu without selecting a native
            # operation. No synthetic account is sent to a provider.
            google_menu_readback(root, host, harness, values["antigravity/home/menu.json"])
            code, out = recovery["call"](root, host, harness, ("检查隔离.bat", "-PackageOnly"))
            check(code == 0 and b"PACKAGE_CHECK=OK" in out, "keep-work isolation")
            # Recreate only the test cache/log discarded in the first
            # successful cleanup. Never regenerate menu, project or auth.
            cache = root/"tmp/verify-user-cache.log"
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(values["tmp/verify-user-cache.log"])
            fixtures = (values, *recovery["seed_log"](root))
        recovery["drive"](root, host, harness, fixtures, refusal=False)
        recovery["drive"](root, host, harness, fixtures, refusal=False, approval=True)
        if r3_layout:
            # Repeat the exact Y/N/N confirmation once more after cleanup,
            # without recreating cleared project/cache/user data.
            retained={key:value for key,value in fixtures[0].items()
                      if not key.startswith(("work/","tmp/"))}
            recovery["drive"](root, host, harness,(retained,*recovery["seed_log"](root)),
                              refusal=False,approval=True)
            for rel in ("work/demo_codex/child", "work/demo_google"):
                path = root / rel
                check(path.is_dir() and not list(path.iterdir()), "configured workspace did not remain empty")
            values = fixtures[0]
            # The actual RESET BAT has already verified the exact inert hashes.
            # Never hand these synthetic credentials to the real providers.
            for rel in (*R3_AUTH, recovery["GOOGLE_SLOT"]):
                if rel in values:
                    check((root/rel).read_bytes() == values[rel], "synthetic authentication fixture changed")
                    (root/rel).unlink()
            # Fresh normal entry and pure offline isolation after RESET.
            code, out = recovery["call"](root, host, harness, ("检查隔离.bat", "-PackageOnly"))
            check(code == 0 and b"PACKAGE_CHECK=OK" in out, "post-reset workspace isolation")
            with harness["Console"](root, harness["fixture_environment"](host), columns=155, codepage=936) as terminal:
                terminal.need("AI Portable")
                terminal.send("1")
                terminal.need("1 API")
                terminal.send("0")
                terminal.need("AI Portable")
                terminal.send("0")
                terminal.finish()
            code, out = recovery["call"](root, host, harness, ("启动AI.bat","--antigravity","--antigravity-check"))
            check(code == 0 and b"ANTIGRAVITY_OFFLINE_CHECK=OK" in out, "post-reset Google launch")
            no_new_auth(root)
            google_menu_readback(root, host, harness, values["antigravity/home/menu.json"])
            no_new_auth(root)
            for rel, value in values.items():
                if rel.startswith(("extensions/", "config/")) or rel in {
                    "home/portable-extensions.toml", "home/portable-extensions.legacy.toml",
                    "antigravity/home/.gemini/config/mcp_config.json",
                }:
                    check(hashlib.sha256((root/rel).read_bytes()).digest()==hashlib.sha256(value).digest(),
                          "post-reset extension or configured workspace metadata changed")
            print("R3_RESET_CONFIGURED_WORKSPACE_RESTART=PASS both configured directories, data/auth and extensions hashes, no newly generated auth")
            google_seen = mcp_reset_readback(root,host,recovery,harness,values)
        check(not list(host.iterdir()), "Unexpected write to the isolated host fixture")
    print("WINDOWS_RESET_YNN_CANCEL_CONFIRM_KEEP=PASS")
    if r3_layout and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            google_result = "已从原生命令读回" if google_seen else "账号未登录，未能验证原生读取"
            summary.write("### Windows 启动与清理专项\n\n"
                          f"验证的 ZIP 摘要 `{os.environ['AI_VERIFIED_ARCHIVE_SHA256']}`\n\n"
                          "- 通过启动 BAT 分别选择两个客户端，进入三种模式并在联网前返回。\n"
                          "- 清理分别测试保留与还原工作区，包含取消、确认、隔离复查和重新打开。\n"
                          "- 验证配置和模拟凭证的文件内容。未使用真实账号或付费服务。\n"
                          "- Codex 用户 MCP 经关闭、开启、再次关闭三轮读取。\n"
                          f"- Google 用户 MCP 配置{google_result}。\n")


if __name__ == "__main__":
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "Windows hosted runner only")
    types = runpy.run_path(str(HERE / "public-launchers.py"))
    recovery = runpy.run_path(str(HERE / "google-account-recovery.py"))
    scope = sys.argv[1:]
    if scope == ["native"]:
        native(Path(os.environ["AI_ROOT"]), Path(os.environ["PROBE_EMPTY_HOME"]), recovery, types)
    elif scope == ["reset"]:
        reset(Path(os.environ["AI_VERIFIED_ARCHIVE"]), recovery, types)
    else:
        raise ValueError("Unknown Windows verification scope")
