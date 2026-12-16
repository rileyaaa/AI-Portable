"""Typo at Codex JSON network choice must not start the importer."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
OLD = "98b18efa5f55b86b9282763203f7f5873dffcd4c"
NEW = "718534e5ff4380c3c3f2e7052485d27a9caa94d7"
BEFORE = "        $JsonProxyInput = Read-Host \"请选择是否走本地代理 (0/1/2, 回车=默认: $JsonProxyDefault)\"\r\n        if ($null -eq $JsonProxyInput) { exit 80 }\r\n        $JsonProxyChoice = ConvertTo-CodexNumericMenuInput $JsonProxyInput\r\n        if ($JsonProxyChoice.Trim() -eq \"0\") { exit 80 }\r\n        switch ($JsonProxyChoice.Trim()) {"
AFTER = "        do {\r\n            $JsonProxyInput = Read-Host \"请选择是否走本地代理 (0/1/2, 回车=默认: $JsonProxyDefault)\"\r\n            if ($null -eq $JsonProxyInput) { exit 80 }\r\n            $JsonProxyChoice = (ConvertTo-CodexNumericMenuInput $JsonProxyInput).Trim()\r\n            $ProxyChoiceValid = $JsonProxyChoice -in @('', '0', '1', '2')\r\n            if (-not $ProxyChoiceValid) { Write-Host '请输入 0、1 或 2；只有直接按回车才使用默认值。' -ForegroundColor Yellow }\r\n        } until ($ProxyChoiceValid)\r\n        if ($JsonProxyChoice -eq '0') { exit 80 }\r\n        switch ($JsonProxyChoice) {"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
REPORTS = {"login_json_report.json", "login_json_report.cache.json", "login_json_report.csv"}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def unchanged(root, win, seed, prior, *, ran_import=False):
    home = root / "home"
    entries = {entry.name for entry in (root / "login_json").iterdir()}
    flags = {
        "auth_unchanged": seed["verify_state"](home, prior),
        "no_transition": not (home / "auth-transition.block").exists(),
        "no_result": not (root / "tmp/login-json-selection.json").exists(),
        "only_expected_reports": ("login_json_report.cache.json" in entries and entries <= REPORTS)
                                 if ran_import else not entries,
        "lock_released": not win["held"](root / ".codex-portable.instance.lock"),
    }
    check(all(flags.values()), f"empty or cancelled operation state classification: {flags}")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    seed = runpy.run_path(str(HERE.with_name("codex-json-proxy-cancel.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-json-proxy-choice-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "public.zip", base / "outside-host"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        prior = seed["seeds"](root)

        with win["Console"](root, env, columns=340, codepage=936) as ui:
            seed["open_json"](ui)
            ui.send("3")
            ui.need("账号 JSON 登录网络模式：direct")
            ui.need("No JSON files found")
            ui.need("No valid account with a usable model list")
            ui.need("Session ended with exit code")
        unchanged(root, win, seed, prior, ran_import=True)
        for name in REPORTS:
            # Only this freshly staged test package's own empty-scan reports.
            (root / "login_json" / name).unlink(missing_ok=True)
        print("CODEX_JSON_CHOICE baseline=CP936 typo_used_direct_default_and_started_empty_import", flush=True)

        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD and data.count(BEFORE.encode()) == 1, "wrong baseline source")
        data = data.replace(BEFORE.encode(), AFTER.encode(), 1)
        check(blob(data) == NEW, "wrong candidate source")
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        with win["Console"](root, env, columns=340, codepage=950) as ui:
            seed["open_json"](ui)
            for typo in ("３", "n"):
                ui.send(typo)
                ui.need("只有直接按回车才使用默认值")
                ui.need("请选择是否走本地代理")
            check("账号 JSON 登录网络模式".encode() not in ui.text and b"No JSON files found" not in ui.text,
                  "a mistyped response reached the importer")
            ui.send("０")
            ui.need("AI Portable")
            ui.send("0")
            ui.finish()
        unchanged(root, win, seed, prior)
        print("CODEX_JSON_CHOICE candidate=CP950 two_bad_choices_reprompt_then_fullwidth_0_back_no_import", flush=True)

        config = root / "env.local.ps1"
        local = config.read_bytes()
        before, after = b'CODEX_LOGIN_JSON_PROXY_MODE="direct"', b'CODEX_LOGIN_JSON_PROXY_MODE="proxy"'
        check(local.count(before) == 1, "fixture default mode anchor differs")
        config.write_bytes(local.replace(before, after, 1) +
                           b'$env:CODEX_PROXY_HOST="127.0.0.1"\n$env:CODEX_PROXY_PORT="1"\n')
        with win["Console"](root, env, columns=340, codepage=936) as ui:
            seed["open_json"](ui)
            ui.send("4")
            ui.need("只有直接按回车才使用默认值")
            ui.need("请选择是否走本地代理")
            check("账号 JSON 登录网络模式".encode() not in ui.text and b"No JSON files found" not in ui.text,
                  "a mistyped response reached the importer on configured proxy")
            ui.send("")
            ui.need("账号 JSON 登录网络模式：proxy")
            ui.need("No JSON files found")
            ui.need("No valid account with a usable model list")
            ui.need("Session ended with exit code")
        unchanged(root, win, seed, prior, ran_import=True)
        check(not list(host.iterdir()), "common launcher wrote to unrelated host state")
        print("CODEX_JSON_CHOICE candidate=CP936 blank_enter_still_uses_configured_proxy_empty_local_import", flush=True)

        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=CODEX_JSON_PROXY_TYPO_REPROMPT; real Windows BAT and PowerShell, no source accounts or provider auth", flush=True)


if __name__ == "__main__":
    main()
