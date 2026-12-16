"""Classify the Windows Codex BAT failure before the login picker, without signing in."""
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
TERMINAL_STYLES = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
REASONS = {
    "sandbox-cache-lock": b"Sandbox state path must be a directory.",
    "runtime-pin": b"Runtime file differs from the pinned release:",
    "runtime-manifest": b"Runtime manifest does not match the pinned release",
    "runtime-platform": b"Runtime manifest version or platform does not match the launcher.",
    "extension-parse": b"Extension TOML parsing failed",
    "extension-parser-timeout": b"Extension parser timed out",
    "env-profile": b"CODEX_PORTABLE_PROFILE",
    "env-missing": "未找到 env.ps1".encode(),
    "env-configured-unsupported": b"CODEX_AUTH_MODE",
    "hidden-home-env": "自动加载的隐藏环境文件".encode(),
    "portable-boundary": "必须位于当前 Codex 目录内".encode(),
    "powershell-bool": "布尔配置只支持".encode(),
    "windows-system-policy": b"RequirementsPath",
    "registry-host-system-config": b"CODEX_ALLOW_HOST_SYSTEM_CONFIG",
    "host-link": b"reparse point",
    "file-not-found": b"Cannot find path",
    "access-denied": b"Access to the path",
    "permission-denied": b"Access is denied",
    "busy": "已在另一个窗口运行".encode(),
    "package-core-acl-warning": b"ACL is broadly writable",
    "package-missing-marker": b"Required package marker is missing:",
}
LOCAL = {
    "OPENAI_API_KEY": "test-only-inert-portable-tui-marker", "CODEX_AUTH_MODE": "menu",
    "CODEX_MODEL": "portable-configured-interactive-model", "CODEX_REASONING_EFFORT": "medium",
    "CODEX_BASE_URL": "http://127.0.0.1:1/v1", "CODEX_PROVIDER_MODE": "custom_provider",
    "CODEX_STARTUP_INTERACTIVE": "true", "CODEX_PROXY_ENABLED": "false",
    "CODEX_PROXY_FOR_SUBPROCESS": "false", "CODEX_SANDBOX_MODE": "workspace-write",
    "CODEX_SANDBOX_NETWORK_ACCESS": "false", "CODEX_PROXY_PROTOCOL": "http",
    "CODEX_PROXY_HOST": "127.0.0.1", "CODEX_PROXY_PORT": "1", "CODEX_DISABLE_WEBSOCKET": "true",
    "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true",
}


def check(test, text):
    if not test:
        raise AssertionError(text)


def facts(raw):
    data = TERMINAL_STYLES.sub(b"", raw)
    # Only fixed reason categories, identifier syntax and public launcher
    # line numbers. Never print the console, command strings, values or paths.
    outputs = [n for n, s in REASONS.items() if s in data]
    ids = re.findall(rb"FullyQualifiedErrorId\s*:\s*([A-Za-z][A-Za-z0-9_.,-]{1,179})", data)
    sites = re.findall(rb"(?i)(run-(?:ai|codex)|env(?:\.local)?)\.ps1:(\d+)(?:\s+char:(\d+))?", data)
    statement = re.findall(rb"\+\s+(\$[A-Za-z][A-Za-z_0-9]{1,50}|[A-Za-z]+-[A-Za-z][A-Za-z_-]{1,80})", data)
    # Redact line contents in unstructured host output as well; list only the
    # allowed public launcher guard markers and PowerShell diagnostic IDs.
    code = re.findall(rb"Session ended with exit code (-?[0-9]+)", data)
    return { "categories": sorted(set(outputs)), "error_ids": sorted(set(x.decode() for x in ids)),
             "source_sites": sorted(set(tuple(x.decode() for x in row) for row in sites)),
             "statement_tokens": sorted(set(x.decode() for x in statement))[:8],
             "batch_codes": [int(x) for x in code], "bytes": len(data) }


def interact(root, env, tools, name, page):
    with tools["Console"](root, env, columns=300, codepage=page) as terminal:
        terminal.need("AI Portable", timeout=40)
        terminal.send("1")
        which, raw = terminal.need_one(("请选择登录方式", "Session ended with exit code"), timeout=65)
        if which == "请选择登录方式":
            terminal.send("0")
            terminal.need("AI Portable")
            terminal.send("0")
            terminal.finish()
            print(f"CODEX_BAT_DIAGNOSTIC case={name} cp={page} reached_login_picker=True; closed_without_login", flush=True)
            return True
        # Wait until the ASCII line has its number, not merely its prefix,
        # then report only the classification, not the captured content.
        with terminal.cv:
            terminal.cv.wait_for(lambda: re.search(rb"exit code -?[0-9]+[.\r\n]",
                                                  TERMINAL_STYLES.sub(b"", terminal.text[terminal.mark:])),
                                 timeout=4)
            result = facts(bytes(terminal.text[terminal.mark:]))
        print(f"CODEX_BAT_DIAGNOSTIC case={name} cp={page} reached_login_picker=False facts={result}", flush=True)
        return False


def version(root, env, tools):
    r = subprocess.run([str(tools["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "--version"],
                       cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=55)
    raw = r.stdout + r.stderr
    print(f"CODEX_BAT_VERSION rc={r.returncode} original_pin_visible={b'0.177.3' in raw} facts={facts(raw)}", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-codex-bat-diagnose-", dir=os.environ["RUNNER_TEMP"]) as t:
        base = Path(t).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        local = root / "env.local.ps1"
        check(not local.exists(), "stock input has a local environment file")
        # Stock control separates a malformed fixture env from a stock launcher
        # failure. Stop immediately at the login menu; no generated challenges.
        stock = interact(root, env, tools, "stock", 65001)
        local.write_bytes("".join(f'$env:{key}="{value}"\n' for key, value in LOCAL.items()).encode())
        fixture_u = interact(root, env, tools, "fixture", 65001)
        fixture_936 = interact(root, env, tools, "fixture", 936)
        if not all((stock, fixture_u, fixture_936)):
            version(root, env, tools)
        check(not (root / "home/auth-browser.json").exists() and not (root / "home/auth-account-json.json").exists()
              and not list(host.iterdir()), "pre-prompt diagnosis touched unrelated/account data")
        stage["assert_unchanged"](root, files)
    print("DONE=WINDOWS_PREPROMPT_DIAGNOSTIC; no login or published artifact", flush=True)


if __name__ == "__main__":
    main()
