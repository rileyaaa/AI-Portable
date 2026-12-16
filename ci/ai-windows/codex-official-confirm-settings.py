"""Observe the official Codex settings commit before deliberately blocking native start."""
from contextlib import ExitStack, contextmanager
import ctypes as c
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import tomllib

HERE = Path(__file__).resolve()
EXPECTED_SHARING = {5, 32, 33}


def check(ok, note):
    if not ok:
        raise AssertionError(note)


@contextmanager
def hold_executable(path, environment):
    k = c.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.argtypes = (wt.LPCWSTR, wt.DWORD, wt.DWORD, c.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE)
    k.CreateFileW.restype = wt.HANDLE
    k.CloseHandle.argtypes = (wt.HANDLE,)
    # Prevent opening the file for another read or executable mapping; no
    # bytes are modified. First prove denial using only offline --version.
    h = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    check(h != wt.HANDLE(-1).value, "owned codex.exe hold unavailable")
    try:
        try:
            subprocess.run([str(path), "--version"], env=environment, cwd=path.parent,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)
        except OSError as exc:
            check(getattr(exc, "winerror", None) in EXPECTED_SHARING, "fixture version probe failed for an unrelated reason")
        else:
            raise AssertionError("cannot prove native Codex is blocked; don't continue toward sign-in")
        yield
    finally:
        k.CloseHandle(h)


def seed(root):
    home = root / "home"
    def inert(label):
        return json.dumps({"auth_mode": "chatgpt",
                           "tokens": {"access_token": "inert-" + label, "refresh_token": "test-only-" + label}}).encode()
    old = {"auth.json": inert("prior"), "auth-account-json.json": inert("prior"),
           "auth-browser.json": inert("official"), "mode": b"account_json"}
    for name, data in old.items():
        target = home / name
        check(not target.exists(), "not a clean synthetic profile")
        target.write_bytes(data)
    local = {
        "OPENAI_API_KEY": "not-a-real-api-key", "CODEX_PROVIDER_MODE": "custom_provider",
        "CODEX_BASE_URL": "http://127.0.0.1:1/v1", "CODEX_AUTH_MODE": "menu",
        "CODEX_BROWSER_LOGIN_FLOW": "manual_url", "CODEX_MODEL": "test-configured-model",
        "CODEX_REASONING_EFFORT": "ultra", "CODEX_PROXY_ENABLED": "false",
        "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_STARTUP_INTERACTIVE": "true",
    }
    (root / "env.local.ps1").write_bytes("".join(f'$env:{key}="{value}"\n' for key, value in local.items()).encode())
    return old


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="codex-official-settings-commit-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "便携", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        previous = seed(root)
        home = root / "home"
        lock = root / ".codex-portable.instance.lock"
        exe = root / "cores/codex/codex.exe"
        with ExitStack() as blocker, tools["Console"](root, env, columns=420, codepage=950) as t:
            t.need("AI Portable")
            t.send("1")
            t.need("请选择登录方式")
            t.send("3")
            t.need("是否使用設定檔模型")
            t.send("2")
            _, models = t.need_one(("請選擇模型 (",), timeout=55)
            choice = re.search(rb"  1\) ([A-Za-z0-9._/-]+)", models)
            check(choice, "actual official bundled model row not found")
            model = choice[1].decode("ascii")
            t.send("1")
            marker, levels = t.need_one(("请选择思考强度", "请选择联网"), timeout=30)
            check(marker == "请选择思考强度", "actual selected model did not expose reasoning choices")
            first = re.search(rb"  1\) [^\r\n]+ \(([a-z0-9_-]+)\)", levels)
            check(first, "first advertised effort could not be observed before startup")
            effort = first[1].decode("ascii")
            t.send("1")
            t.need("请选择联网")
            t.send("1")
            t.need("请选择是否走本地代理")
            check(all((home / name).read_bytes() == data for name, data in previous.items())
                  and not (home / "auth-transition.block").exists() and tools["held"](lock),
                  "the prior login changed before the last setting was accepted")
            blocker.enter_context(hold_executable(exe, env))
            t.send("1")  # finish choices only after verifying the hold
            t.need("已载入官方账号凭证，无需重新登录")
            t.need_one(("codex.exe pre-spawn SHA-256 validation failed",
                        "The process cannot access the file", "Get-FileHash"), timeout=50)
            t.need_one(("Session ended with exit code 1", "Session ended with exit code 3"), timeout=20)
            state = tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))
            check(state.get("model") == model and state.get("model_reasoning_effort") == effort
                  and not state.get("model_catalog_json") and not state.get("openai_base_url"),
                  "selected official model and effort did not reach the pre-spawn config")
            check((home / "auth.json").read_bytes() == previous["auth-browser.json"]
                  and (home / "auth-browser.json").read_bytes() == previous["auth-browser.json"]
                  and (home / "auth-account-json.json").read_bytes() == previous["auth-account-json.json"]
                  and (home / "mode").read_bytes() == b"browser" and not (home / "auth-transition.block").exists(),
                  "completed settings did not commit exactly the official snapshot")
            # Let the deliberate nonzero CMD pause end while the hold is
            # still active. Do not ever release the hold into a live boot.
            t.send("")
            check(tools["k"].WaitForSingleObject(t.proc.process, 16000) == 0,
                  "the blocked boot did not terminate")
        check(not tools["held"](lock) and not list(host.iterdir()), "package lock or fixture outside home affected")
        stage["assert_unchanged"](root, files)
        print("CODEX_OFFICIAL_COMMIT before_last_choice=unchanged last_choice=committed "
              "catalog_and_effort=real_native_prespawn_config retained_json_snapshot=True", flush=True)
        print("RESULT=CODEX_OFFICIAL_SETTINGS_HANDOFF; native start refused by owned file hold; no account verification", flush=True)


if __name__ == "__main__":
    main()
