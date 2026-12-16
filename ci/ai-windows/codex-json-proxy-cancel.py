"""Verify safe cancellation and empty-import handling through the real Windows Codex launcher."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
PRODUCTS = json.loads(r'''["run-codex.ps1","Version_History/YOLO mode专用包-run-codex.ps1","Version_History/常用模式专用包-run-codex.ps1"]''')
OLD = "6a2ed9ce5b2d1f5dd9cebbf10b1efffb01b5fbb9"
NEW = "692d219083d696a777d8bd291b6cf5a0a7d176cf"
EDITS = json.loads(r'''[["        Start-CodexAuthTransition\r\n        if (Test-CodexLogoutBlocked 'account_json') {\r\n            Remove-PortableAuthStateFile -Path $ActiveAuthPath -Name 'old active auth before fresh JSON selection'\r\n        }\r\n        if (-not (Test-CodexLogoutBlocked 'account_json') -and (Test-Path -LiteralPath $AccountJsonAuthPath -PathType Leaf) -and ((Get-Item -LiteralPath $AccountJsonAuthPath).Length -gt 0)) {\r\n            Copy-CodexAuthAtomic -Source $AccountJsonAuthPath -Destination $ActiveAuthPath\r\n            Write-Host \"已切回账号 JSON 登录凭证：$AccountJsonAuthPath\" -ForegroundColor Green\r\n        }","        # The importer opens the authentication transition only once it has a\r\n        # selected credential to write. A scan or cancellation changes neither\r\n        # active auth nor the snapshot from the previously used login method."],["        Write-Host \"  1) 关闭(直连/TUN)   2) 开启(本地代理)   [回车=默认: $JsonProxyDefault]\" -ForegroundColor Cyan\r\n        $JsonProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"))","        Write-Host \"  1) 关闭(直连/TUN)   2) 开启(本地代理)   0) 返回 AI 选择菜单   [回车=默认: $JsonProxyDefault]\" -ForegroundColor Cyan\r\n        $JsonProxyInput = Read-Host \"请选择是否走本地代理 (0/1/2, 回车=默认: $JsonProxyDefault)\"\r\n        if ($null -eq $JsonProxyInput) { exit 80 }\r\n        $JsonProxyChoice = ConvertTo-CodexNumericMenuInput $JsonProxyInput\r\n        if ($JsonProxyChoice.Trim() -eq \"0\") { exit 80 }"],["        $loginParentEnvironment = [Environment]::GetEnvironmentVariables([EnvironmentVariableTarget]::Process)\r\n        [Environment]::SetEnvironmentVariable($loginMutexTokenName","        $loginParentEnvironment = [Environment]::GetEnvironmentVariables([EnvironmentVariableTarget]::Process)\r\n        if (Test-CodexAuthTransitionPending) { throw 'An unfinished auth transition must be recovered before switching modes.' }\r\n        [Environment]::SetEnvironmentVariable($loginMutexTokenName"]]''')
AUTH_MARKER = "auth-transition.block"
LOCAL = {
    "OPENAI_API_KEY": "inert-test-marker-only",
    "CODEX_PROVIDER_MODE": "custom_provider",
    "CODEX_BASE_URL": "http://127.0.0.1:1/v1",
    "CODEX_AUTH_MODE": "menu",
    "CODEX_MODEL": "portable-test-configured-model",
    "CODEX_LOGIN_JSON_PROXY_MODE": "direct",
    "CODEX_PROXY_ENABLED": "false",
    "CODEX_DISABLE_APPS": "true",
    "CODEX_ENABLE_PLUGINS": "false",
    "CODEX_STARTUP_INTERACTIVE": "true",
}


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def item(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def synthetic_auth(label):
    # Distinguishable inert local bytes, not usable tokens. No auth/import
    # is attempted because this fixture has zero account source JSON files.
    return json.dumps({"auth_mode": "chatgpt", "tokens": {"refresh_token": "inert-" + label,
                       "access_token": "inert-test-only-" + label}}).encode("ascii")


def seeds(root):
    home = root / "home"
    state = {"auth.json": synthetic_auth("previous"), "auth-browser.json": synthetic_auth("previous"),
             "auth-account-json.json": synthetic_auth("other"), "mode": b"browser"}
    check(not any((home / n).exists() for n in [*state, AUTH_MARKER]),
          "stock tree already has credential state")
    for name, data in state.items():
        (home / name).write_bytes(data)
    check(not list((root / "login_json").glob("*.json")), "fixture must have zero credential source objects")
    config = "".join(f'$env:{key}="{value}"\n' for key, value in LOCAL.items())
    (root / "env.local.ps1").write_bytes(config.encode("ascii"))
    return state


def open_json(terminal):
    terminal.need("AI Portable")
    terminal.send("1")
    terminal.need("请选择登录方式", timeout=45)
    terminal.send("2")
    terminal.need("请选择是否走本地代理")
    return terminal


def verify_state(home, old):
    return all((home / file).read_bytes() == data for file, data in old.items())


def case(root, env, tools, before, *, changed, proceed, cp):
    home = root / "home"
    pending = home / AUTH_MARKER
    stage_marker = (root / ".codex-portable.instance.lock")
    with tools["Console"](root, env, columns=348, codepage=cp) as term:
        open_json(term)
        check(tools["held"](stage_marker), "launcher state was not locked at proxy prompt")
        if changed:
            check(not pending.exists() and verify_state(home, before),
                  "opening JSON prompt already changed or staged credentials")
        else:
            check(pending.is_file() and (home / "auth.json").read_bytes() == before["auth-account-json.json"],
                  "old prompt did not expose the premature switch")
            print("CODEX_JSON_PROXY before=old pending_at_prompt=True active_already_swapped=True", flush=True)
        term.send("1" if proceed else "０")
        if changed and not proceed:
            outcome, _ = term.need_one(("AI Portable", "账号 JSON 登录网络模式", "No JSON files found"), timeout=34)
            check(outcome == "AI Portable", "cancelled JSON incorrectly went to scanner")
            check(not pending.exists() and verify_state(home, before),
                  "cancelled JSON proxy selection modified credential state")
            term.send("0")
            term.finish()
            print("CODEX_JSON_PROXY candidate=True fullwidth_zero=back scan_started=False prior_state_intact=True", flush=True)
        else:
            term.need("No JSON files found", timeout=45)
            term.need("No valid account with a usable model list", timeout=25)
            # This is the normal no-import failure path; no usable account
            # was loaded and no model invocation reached the network.
            if changed:
                check(not pending.exists() and verify_state(home, before),
                      "empty JSON scan changed active state or left a pending marker")
                print("CODEX_JSON_PROXY candidate=True deliberate_continue=empty_scan prior_state_intact=True", flush=True)
            else:
                check(pending.exists() and not verify_state(home, before),
                      "old fullwidth zero did not leave the interrupted transition")
                print("CODEX_JSON_PROXY before=old fullwidth_zero=empty_scan abandoned_transition=True", flush=True)
    if changed:
        check(not tools["held"](stage_marker) and not pending.exists() and verify_state(home, before)
              and not list(home.glob("auth.json.invalid-transition-*"))
              and not (root / "tmp/login-json-selection.json").exists(),
              "failed/cancelled import produced an auth transition, result or retained lock")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-codex-json-proxy-cancel-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        archive = base / "existing-public.zip"
        host = base / "unrelated"
        host.mkdir()
        env = tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        old_root, new_root = base / "原始便携", base / "修复便携"
        originals = stage["stage_tree"](archive, old_root)
        files = stage["stage_tree"](archive, new_root)
        archive.unlink()

        for name in PRODUCTS:
            path = new_root / name
            raw = path.read_bytes()
            check(blob(raw) == OLD, "old root and historical mode launchers differ")
            for old, new in EDITS:
                a, b = old.encode(), new.encode()
                check(raw.count(a) == 1, "candidate launcher anchor missing or duplicated")
                raw = raw.replace(a, b, 1)
            check(blob(raw) == NEW, "candidate launcher blob differs")
            path.write_bytes(raw)
            files[name] = item(raw)

        case(old_root, env, tools, seeds(old_root), changed=False, proceed=False, cp=950)
        stage["assert_unchanged"](old_root, originals)
        prior = seeds(new_root)
        case(new_root, env, tools, prior, changed=True, proceed=False, cp=950)
        case(new_root, env, tools, prior, changed=True, proceed=True, cp=936)
        check(not list(host.iterdir()), "controlled launcher run wrote into its outside home")

        owner = packer["owner_inventory"]({**files, CLEANER: item(template),
                                          CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = packer["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                           lambda k: template if k == CLEANER else (new_root / k).read_bytes())
        (new_root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](new_root, files)
        print(f"CANDIDATE member=run-codex.ps1 git={NEW} sha256={files['run-codex.ps1']['sha256']} copies={len(PRODUCTS)}",
              flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=CODEX_JSON_CANCEL_AND_EMPTY_SCAN; real Windows launcher; no credentials or network auth", flush=True)


if __name__ == "__main__":
    main()
