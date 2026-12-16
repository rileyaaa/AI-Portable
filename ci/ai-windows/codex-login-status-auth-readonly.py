"""Windows evidence that only a normal Codex launch, not a status query, recovers auth."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "6c9c62dfca9a8ade02de7c4fbe0b50048a5d7bb9"
EDITS = [["$PreviousAuthMode = ''\r\nif (-not $StandaloneCodexInfoArg) {\r\n    # 上次进程即使被强制关闭，活动 auth.json 仍可能包含刚刷新的 token。\r\n    # 在载入本次模式前，先按 mode 记录把它回收到正确的持久凭证文件。\r\n    Repair-CodexAuthTransition\r\n    $PreviousAuthMode = Read-CodexAuthMode\r\n    if ($PreviousAuthMode -in @('browser','account_json') -and (Test-CodexLogoutBlocked $PreviousAuthMode)) {\r\n        Remove-PortableAuthStateFile -Path $ActiveAuthPath -Name 'active auth from logged-out mode'\r\n    }\r\n    # A syntactically valid API-key auth file is not an official account\r\n    # credential. Preserve a mismatched active file instead of overwriting\r\n    # a known account snapshot with it.\r\n    if (Test-CodexAuthFile $ActiveAuthPath -RequireChatGpt:($PreviousAuthMode -in @(\"account_json\", \"browser\"))) {\r\n        if ($PreviousAuthMode -eq \"account_json\") {\r\n            Copy-CodexAuthAtomic -Source $ActiveAuthPath -Destination $AccountJsonAuthPath\r\n        } elseif ($PreviousAuthMode -eq \"browser\") {\r\n            Copy-CodexAuthAtomic -Source $ActiveAuthPath -Destination $BrowserAuthPath\r\n        }\r\n    } elseif (Test-Path -LiteralPath $ActiveAuthPath -PathType Leaf) {\r\n        Move-InvalidCodexAuthFile $ActiveAuthPath\r\n    }\r\n    foreach ($savedAuthPath in @($AccountJsonAuthPath, $BrowserAuthPath)) {\r\n        if ((Test-Path -LiteralPath $savedAuthPath -PathType Leaf) -and -not (Test-CodexAuthFile $savedAuthPath -RequireChatGpt)) {\r\n            Move-InvalidCodexAuthFile $savedAuthPath\r\n        }\r\n    }\r\n}\r\n",""],["# 普通模式的持久缓存也不能成为跨会话代码注入点。","# Match the same two native arguments accepted by the status handler after\r\n# parsing launcher-only switches. Normal launch keeps its existing recovery.\r\n$ReadOnlyCodexLoginStatus = ($CodexLaunchArgs.Count -eq 2 -and\r\n    $CodexLaunchArgs[0] -ceq 'login' -and $CodexLaunchArgs[1] -ceq 'status')\r\n$PreviousAuthMode = ''\r\nif (-not $StandaloneCodexInfoArg) {\r\n    # 上次进程即使被强制关闭，活动 auth.json 仍可能包含刚刷新的 token。\r\n    # 在载入本次模式前，先按 mode 记录把它回收到正确的持久凭证文件。\r\n    if ($ReadOnlyCodexLoginStatus) {\r\n        # Looking at local status must not recycle, quarantine or clear auth.\r\n        $PreviousAuthMode = Read-CodexAuthMode\r\n    } else {\r\n        Repair-CodexAuthTransition\r\n        $PreviousAuthMode = Read-CodexAuthMode\r\n        if ($PreviousAuthMode -in @('browser','account_json') -and (Test-CodexLogoutBlocked $PreviousAuthMode)) {\r\n            Remove-PortableAuthStateFile -Path $ActiveAuthPath -Name 'active auth from logged-out mode'\r\n        }\r\n        # A syntactically valid API-key auth file is not an official account\r\n        # credential. Preserve a mismatched active file instead of overwriting\r\n        # a known account snapshot with it.\r\n        if (Test-CodexAuthFile $ActiveAuthPath -RequireChatGpt:($PreviousAuthMode -in @(\"account_json\", \"browser\"))) {\r\n            if ($PreviousAuthMode -eq \"account_json\") {\r\n                Copy-CodexAuthAtomic -Source $ActiveAuthPath -Destination $AccountJsonAuthPath\r\n            } elseif ($PreviousAuthMode -eq \"browser\") {\r\n                Copy-CodexAuthAtomic -Source $ActiveAuthPath -Destination $BrowserAuthPath\r\n            }\r\n        } elseif (Test-Path -LiteralPath $ActiveAuthPath -PathType Leaf) {\r\n            Move-InvalidCodexAuthFile $ActiveAuthPath\r\n        }\r\n        foreach ($savedAuthPath in @($AccountJsonAuthPath, $BrowserAuthPath)) {\r\n            if ((Test-Path -LiteralPath $savedAuthPath -PathType Leaf) -and -not (Test-CodexAuthFile $savedAuthPath -RequireChatGpt)) {\r\n                Move-InvalidCodexAuthFile $savedAuthPath\r\n            }\r\n        }\r\n    }\r\n}\r\n\r\nfunction Test-CodexSavedAccountStatus {\r\n    param([string]$Mode, [string]$Snapshot)\r\n    if (Test-CodexLogoutBlocked $Mode) { return $false }\r\n    if (Test-CodexAuthFile $Snapshot -RequireChatGpt) { return $true }\r\n    # A completed prior run may have a newer active token. It is diagnostic\r\n    # evidence only if the recorded mode matches and no transition is pending.\r\n    return ($PreviousAuthMode -eq $Mode -and -not (Test-CodexAuthTransitionPending) -and\r\n        (Test-CodexAuthFile $ActiveAuthPath -RequireChatGpt))\r\n}\r\n\r\n# 普通模式的持久缓存也不能成为跨会话代码注入点。"],["'browser' { -not (Test-CodexLogoutBlocked 'browser') -and (Test-CodexAuthFile $BrowserAuthPath -RequireChatGpt) }","'browser' { Test-CodexSavedAccountStatus -Mode 'browser' -Snapshot $BrowserAuthPath }"],["'account_json' { -not (Test-CodexLogoutBlocked 'account_json') -and (Test-CodexAuthFile $AccountJsonAuthPath -RequireChatGpt) }","'account_json' { Test-CodexSavedAccountStatus -Mode 'account_json' -Snapshot $AccountJsonAuthPath }"]]
MODE = "mode"
ACTIVE = "auth.json"
BROWSER = "auth-browser.json"
PENDING = "auth-transition.block"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def auth(name):
    return json.dumps({"auth_mode":"chatgpt","tokens":{"access_token":"fixture-inert-"+name,
                                                      "refresh_token":"not-a-real-token-"+name}}).encode()


def scope(home):
    return {x.name:x.read_bytes() for x in home.iterdir() if x.is_file()
            and (x.name in (MODE,ACTIVE,BROWSER,PENDING) or x.name.startswith("auth.json.invalid-transition-"))}


def seed(home, docs):
    # The only files removed here are from this test's disposable Windows
    # home copy, never a connected user's environment or their real account.
    for name in scope(home):
        (home / name).unlink()
    for name, data in docs.items():
        (home / name).write_bytes(data)


def query(root, env, windows, mode, rc):
    cmd = windows["CMD"]
    line = f'"{cmd}" /d /v:off /s /c ""{root / "启动AI.bat"}" --codex --portable-auth {mode} login status"'
    r = subprocess.run(line, executable=str(cmd), cwd=root, env=env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=65)
    out = r.stdout
    check(r.returncode == rc and b"https://auth.openai.com/" not in out and b"fixture-inert-" not in out,
          f"managed local status returned unexpected rc={r.returncode}, expected={rc}")
    if rc == 0:
        check(b"(browser)" in out, "the local status did not report browser mode")


def cases(root, env, windows, phase):
    h = root / "home"
    existing, more_recent, uncertain = auth("browser-snapshot"), auth("latest-active"), auth("pending")
    baseline = phase == "before"
    for name, flavor, input_files, expected in [
        ("known-active", "last", {MODE:b"browser", ACTIVE:more_recent, BROWSER:existing}, 0),
        ("pending-stable-snapshot", "browser", {MODE:b"browser", ACTIVE:uncertain, BROWSER:existing, PENDING:b"owned unit transition"}, 0),
        ("only-matching-active", "last", {MODE:b"browser", ACTIVE:more_recent}, 0),
        ("pending-without-stable-snapshot", "last", {MODE:b"browser", ACTIVE:uncertain, PENDING:b"owned unit transition"}, 1),
    ]:
        if baseline and name in ("only-matching-active", "pending-without-stable-snapshot"):
            continue
        seed(h, input_files)
        query(root, env, windows, flavor, expected)
        actual = scope(h)
        if baseline:
            if name == "known-active":
                check(actual.get(BROWSER) == more_recent and actual.get(ACTIVE) == more_recent,
                      "original status did not reproduce snapshot rewrite")
            else:
                recoveries = [body for k, body in actual.items() if ".invalid-transition-" in k]
                check(ACTIVE not in actual and PENDING not in actual and recoveries == [uncertain],
                      "original status did not reproduce eager interrupted-login recovery")
        else:
            check(actual == input_files, "candidate status modified owned authentication fixture: " + name)
        print(f"CODEX_STATUS_AUTH_FILES phase={phase} case={name} rc={expected} observed_unchanged={actual==input_files} "
              "external_auth=False", flush=True)


def verify_recovery(root, env, windows, posts):
    h = root / "home"
    old, uncertain = auth("control-browser"), auth("control-pending")
    seed(h, {MODE:b"browser", ACTIVE:uncertain, BROWSER:old, PENDING:b"owned unit transition"})
    instance = root / ".codex-portable.instance.lock"
    with windows["Console"](root, env, columns=280, codepage=936) as term:
        term.need("AI Portable")
        term.send("1")
        term.need("请选择登录方式", timeout=70)
        observed = scope(h)
        recovered = [body for k, body in observed.items() if ".invalid-transition-" in k]
        check(recovered == [uncertain] and PENDING not in observed and ACTIVE not in observed
              and observed.get(BROWSER) == old and windows["held"](instance),
              "ordinary Windows launch no longer performed recovery before settings")
        term.send("1")
        term.need("请选择思考强度")
        term.send("")
        term.need("请选择联网")
        term.send("1")
        term.need("请选择是否走本地代理")
        term.send("1")
        term.need("Codex Portable 严格便携模式已启动", timeout=70)
        term.need("0.177.3", timeout=60)
        check(not posts.is_set(), "test launched a model turn")
    until = time.monotonic() + 18
    while windows["held"](instance) and time.monotonic() < until:
        time.sleep(.18)
    check(not windows["held"](instance) and not posts.is_set(), "owned launcher did not stop cleanly")
    print("CODEX_NORMAL_RECOVERY native=0.177.3 actual_ordinary_launch=True active_preserved_in_recovery=True "
          "external_auth=False model_turn=False", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    windows = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    net = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-codex-read-only-status-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "owned", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = windows["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        product = root / PRODUCT
        original = product.read_bytes()
        check(blob(original) == OLD, "not the exact launcher baseline")
        revised = original
        for a, b in EDITS:
            a, b = a.encode(), b.encode()
            check(revised.count(a) == 1, "candidate anchor is no longer unique")
            revised = revised.replace(a, b, 1)
        with net["closed_model_service"]() as (url, posts):
            config = {"OPENAI_API_KEY":"inert-local-provider-only","CODEX_BASE_URL":url,
                      "CODEX_PROVIDER_MODE":"custom_provider","CODEX_AUTH_MODE":"menu","CODEX_MODEL":"owned-fixture",
                      "CODEX_DISABLE_WEBSOCKET":"true","CODEX_PROXY_ENABLED":"false","CODEX_ENABLE_PLUGINS":"false",
                      "CODEX_DISABLE_APPS":"true","CODEX_STARTUP_INTERACTIVE":"true"}
            (root / "env.local.ps1").write_bytes("".join(f'$env:{k}="{v}"\n' for k,v in config.items()).encode())
            cases(root, env, windows, "before")
            product.write_bytes(revised)
            cases(root, env, windows, "after")
            verify_recovery(root, env, windows, posts)
        check(not list(host.iterdir()), "isolated Windows test modified unrelated profile")
        files[PRODUCT] = item(revised)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k,v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CODEX_STATUS_AUTH_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)


if __name__ == "__main__":
    main()
