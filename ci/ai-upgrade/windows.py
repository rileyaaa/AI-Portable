"""Exercise packaged native CLIs and the actual relocated RESET BAT without an account."""
from pathlib import Path
import hashlib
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


def native_mcp_names(root, host, harness):
    """Fixed, read-only inspection of a disposable, locally seeded package."""
    env=harness["fixture_environment"](host)
    env.pop("OPENAI_API_KEY",None)
    env.update(CODEX_HOME=str(root/"home"), CODEX_INSTALL_DIR=str(root), CODEX_SQLITE_HOME=str(root/"sqlite"),
               HOME=str(root/"home"), USERPROFILE=str(root/"home"),
               LOCALAPPDATA=str(root/"tmp"), APPDATA=str(root/"tmp"),
               TEMP=str(root/"tmp"), TMP=str(root/"tmp"))
    result=subprocess.run([str(root/"cores/codex/codex.exe"),"mcp","list","--json"],
                          cwd=root/"work",env=env,stdin=subprocess.DEVNULL,
                          capture_output=True,timeout=60)
    check(result.returncode==0,f"Native MCP readback failed rc={result.returncode}")
    rows=json.loads(result.stdout)
    check(isinstance(rows,list) and all(isinstance(row,dict) and
          isinstance(row.get("name"),str) for row in rows),"Native Codex MCP list JSON absent")
    return {row["name"] for row in rows}


def mcp_reset_readback(root, host, recovery, harness, values):
    """The actual packaged launchers and native MCP listing, no real account."""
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
    # Only synthetic local API state. The command is a read-only native MCP
    # list; no real remote request or previously saved account is used.
    fixture.write_text(
        '$env:CODEX_AUTH_MODE = "api"\n'
        '$env:CODEX_PROVIDER_MODE = "custom_provider"\n'
        '$env:CODEX_BASE_URL = "http://127.0.0.1:1/v1"\n'
        '$env:OPENAI_API_KEY = "synthetic-reset-mcp-test-only"\n'
        '$env:CODEX_MODEL = "fixture-mcp-model"\n'
        '$env:CODEX_PROXY_ENABLED = "false"\n'
        '$env:CODEX_PORTABLE_ALLOW_USER_MCP = "true"\n',encoding="utf-8")
    import json
    names={"r3_retained_codex","r3_retained_extension"}
    for enabled in (False,True,False):
        # The public launcher intentionally rejects *all* mcp subcommands.
        # completion generates no task or credentials and still runs the normal
        # configuration writer (unlike --version or --help).
        command=("启动AI.bat","--codex","--portable-auth=api",
                 *(("--portable-extensions",) if enabled else ()),"completion","powershell")
        code,_=recovery["call"](root,host,harness,command)
        check(code==0,f"Codex configuration launch failed enabled={enabled} rc={code}")
        no_new_auth(root)
        listed=native_mcp_names(root,host,harness)
        cfg=tomllib.loads((root/"home/config.toml").read_text(encoding="utf-8-sig"))
        actual=set(cfg.get("mcp_servers",{}))
        check((names<=listed and names<=actual) if enabled else (not names&listed and not names&actual),
              "User MCP must consume retained settings only with the explicit task opt-in")
        check("r3_pending_recovery" not in listed | actual,"Pending original must not override active configuration")
        check(all((root/rel).read_bytes()==values[rel] for rel in personal),
              "MCP listing or repeat launch rewrote personal settings")
    no_new_auth(root)
    print("R3_RESET_NATIVE_MCP_SETTINGS=PASS four personal slots unchanged, Codex disabled/enabled/disabled native readback; Google native listing="+("PASS" if google_seen else "NOT_RUN_AUTH")+"; no live account or tool execution",flush=True)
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
