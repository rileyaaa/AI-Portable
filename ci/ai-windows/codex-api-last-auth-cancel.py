"""Windows regression for recording a Codex API mode only on real startup."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import tomllib

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "ed5f71e6bc0207125ecff5bd974b94c73ff69db5"
EDITS = [["    # The official account branch stays provisional until settings decisions\r\n    # finish. A fresh sign-in keeps its existing later transaction/rollback.\r\n    if (-not $UseBrowserLogin) {\r\n        Write-CodexAuthMode $SelectedAuthMode\r\n        Complete-CodexAuthTransition\r\n    }","    # The JSON importer has already selected and saved its account. API has\r\n    # no account transaction here; do not change \"last\" until it will launch.\r\n    if ($UseAccountJsonLogin) {\r\n        Write-CodexAuthMode $SelectedAuthMode\r\n        Complete-CodexAuthTransition\r\n    }"],["Write-Utf8TextAtomic -Path $ConfigPath -Text $Builder.ToString()\r\n\r\nif ($UseBrowserLogin -and $BrowserLoginRequired -and $script:CodexRootCommand -eq 'logout') {","Write-Utf8TextAtomic -Path $ConfigPath -Text $Builder.ToString()\r\n\r\n# An abandoned or invalid API startup must not redirect --portable-auth last.\r\n# Here confirmation, validation and generation of the launch config are complete.\r\nif ($ShowStartupMenu -and $SelectedAuthMode -eq 'api') { Write-CodexAuthMode 'api' }\r\n\r\nif ($UseBrowserLogin -and $BrowserLoginRequired -and $script:CodexRootCommand -eq 'logout') {"]]
MODEL = "fixture-configured-mode-check"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def current(home):
    return (home / "mode").read_text(encoding="utf-8-sig").strip()


def clear_lock(win, lock):
    deadline = time.monotonic() + 18
    while win["held"](lock) and time.monotonic() < deadline:
        time.sleep(.20)
    check(not win["held"](lock), "owned runner retained the closed Codex instance lock")


def status(root, env, win, mode):
    cmd = win["CMD"]
    command = f'"{cmd}" /d /v:off /s /c ""{root / "启动AI.bat"}" --codex --portable-auth last login status"'
    child = subprocess.run(command, executable=str(cmd), cwd=root, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=65)
    field = f"({mode})".encode()
    check(child.returncode == 0 and field in child.stdout and b"https://auth.openai.com/" not in child.stdout,
          "documented last-auth query did not report the expected local mode")
    return True


def menu(ui):
    ui.need("AI Portable")
    ui.send("1")
    ui.need("请选择登录方式", timeout=65)
    ui.send("1")
    where, prompt = ui.need_one(("请选择思考强度", "是否使用設定檔模型"), timeout=65)
    check(where == "请选择思考强度" and MODEL.encode() in prompt, "owned API settings did not get configured model")
    ui.send("")
    ui.need("请选择联网")


def scenario(root, env, win, browser, seen_request, phase, cp, *, launch=False):
    home = root / "home"
    lock = root / ".codex-portable.instance.lock"
    cred = lambda: all((home / name).read_bytes() == browser for name in ("auth.json","auth-browser.json"))
    (home / "mode").write_bytes(b"browser")
    for name in ("auth.json", "auth-browser.json"):
        (home / name).write_bytes(browser)
    check(status(root, env, win, "browser") and cred(), "initial fixture is not a locally selected browser login")
    with win["Console"](root, env, columns=280, codepage=cp) as ui:
        menu(ui)
        during = current(home)
        check(win["held"](lock) and cred() and not seen_request.is_set(),
              "startup menu should not run a model or replace the owned authentication fixture")
        if launch:
            ui.send("1")
            ui.need("请选择是否走本地代理")
            ui.send("1")
            ui.need("Codex Portable 严格便携模式已启动", timeout=80)
            ui.need("0.177.3", timeout=55)
            cfg = tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))
            check(cfg["model"] == MODEL and current(home) == "api", "finished selection did not take effect")
        else:
            check("严格便携模式已启动".encode() not in ui.text, "unconfirmed menus unexpectedly started Codex")
        # Close only the disposable Windows console, exactly while awaiting settings
        # on the cancel branch. No production user profile is involved.
    clear_lock(win, lock)
    after = current(home)
    expected_during = "api" if phase == "baseline" else "browser"
    expected_after = "api" if phase == "baseline" or launch else "browser"
    check(during == expected_during and after == expected_after and status(root, env, win, expected_after),
          "last-auth handling differed from the test branch")
    check((home / "auth-browser.json").read_bytes() == browser and (launch or cred())
          and not (home / "auth-account-json.json").exists() and not seen_request.is_set(),
          "a no-account fixture mutated saved browser auth or submitted a model turn")
    print(f"CODEX_API_LAST_AUTH phase={phase} cp={cp} confirmed_launch={launch} "
          f"before_decisions={during} after_window_close={after} last_auth_query=verified "
          "browser_snapshot_preserved=True model_turn=False", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    endpoint = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-codex-last-auth-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "候選", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        product = root / PRODUCT
        baseline = product.read_bytes()
        check(blob(baseline) == OLD, "source no longer matches the original pinned launcher")
        revised = baseline
        for left, right in EDITS:
            left, right = left.encode(), right.encode()
            check(revised.count(left) == 1, "candidate edit shifted")
            revised = revised.replace(left, right, 1)
        browser = json.dumps({"auth_mode": "chatgpt", "tokens": {
            "access_token": "synthetic-profile-do-not-send-access",
            "refresh_token": "synthetic-profile-do-not-send-refresh"}}).encode()
        with endpoint["closed_model_service"]() as (base_url, seen):
            local = root / "env.local.ps1"
            values = {"OPENAI_API_KEY":"fixture-only-local-provider-marker","CODEX_BASE_URL":base_url,
                      "CODEX_AUTH_MODE":"menu","CODEX_PROVIDER_MODE":"custom_provider","CODEX_MODEL":MODEL,
                      "CODEX_STARTUP_INTERACTIVE":"true","CODEX_PROXY_ENABLED":"false",
                      "CODEX_DISABLE_WEBSOCKET":"true","CODEX_ENABLE_PLUGINS":"false","CODEX_DISABLE_APPS":"true"}
            local.write_bytes("".join(f'$env:{k}="{v}"\n' for k, v in values.items()).encode())
            scenario(root, env, win, browser, seen, "baseline", 950)
            product.write_bytes(revised)
            scenario(root, env, win, browser, seen, "candidate-cancel", 950)
            scenario(root, env, win, browser, seen, "candidate-start", 936, launch=True)
        check(not list(host.iterdir()), "test modified fake host profile")
        files[PRODUCT] = item(revised)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"API_LAST_AUTH_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)


if __name__ == "__main__":
    main()
