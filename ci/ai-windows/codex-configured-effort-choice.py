"""Compare the real packaged Codex configured-model effort picker on Windows."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import tomllib

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "3cf584abdf65faa9ff6552510d647d2845d99ba0"
EDITS = ["        $EffortChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择思考强度 (1-$CustomEffortIndex, 回车=默认: $DefEffortDisplay)\"))\r\n        $EffortIndex = 0\r\n        if ([int]::TryParse($EffortChoice, [ref]$EffortIndex) -and $EffortIndex -ge 1 -and $EffortIndex -le $ReasoningLevels.Count) {\r\n            $env:CODEX_REASONING_EFFORT = $ReasoningLevels[$EffortIndex - 1]\r\n            $ReasoningSettingSource = \"启动菜单\"\r\n        } elseif ($EffortIndex -eq $CustomEffortIndex) {\r\n            $CustomEffort = (Read-Host \"请输入第三方 API 接受的 reasoning.effort 值\").Trim()","        while ($true) {\r\n            $EffortIndex = 0\r\n            $EffortInput = Read-Host \"请选择思考强度 (1-$CustomEffortIndex, 回车=默认: $DefEffortDisplay)\"\r\n            if ($null -eq $EffortInput) { exit 80 }\r\n            if ($EffortInput -ceq '') { break }\r\n            $EffortChoice = ConvertTo-CodexNumericMenuInput $EffortInput\r\n            if ($EffortChoice -cmatch '\\A[1-9][0-9]*\\z' -and\r\n                [int]::TryParse($EffortChoice, [ref]$EffortIndex) -and $EffortIndex -le $CustomEffortIndex) { break }\r\n            Write-Host '请按列出的思考强度编号；只有直接按回车才使用默认值。' -ForegroundColor Yellow\r\n        }\r\n        if ($EffortIndex -ge 1 -and $EffortIndex -le $ReasoningLevels.Count) {\r\n            $env:CODEX_REASONING_EFFORT = $ReasoningLevels[$EffortIndex - 1]\r\n            $ReasoningSettingSource = \"启动菜单\"\r\n        } elseif ($EffortIndex -eq $CustomEffortIndex) {\r\n            $CustomInput = Read-Host \"请输入第三方 API 接受的 reasoning.effort 值\"\r\n            if ($null -eq $CustomInput) { exit 80 }\r\n            $CustomEffort = $CustomInput.Trim()"]
MODEL = "fixture-configured-effort"
EFFORT = "请选择思考强度"
BAD = "请按列出的思考强度编号"
NET = "请选择联网"
READY = "Codex Portable 严格便携模式已启动"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def trial(root, env, win, seen, phase, cp, expected):
    lock = root / ".codex-portable.instance.lock"
    with win["Console"](root, env, columns=300, codepage=cp) as term:
        term.need("AI Portable")
        term.send("1")
        term.need("请选择登录方式", timeout=80)
        term.send("1")
        label, lines = term.need_one((EFFORT, "是否使用設定檔模型"), timeout=55)
        check(label == EFFORT and MODEL.encode() in lines and "8)自定义值".encode() in lines,
              "configured model or standard custom branch missing")
        if phase == "old-invalid":
            term.send("９")
        elif phase == "new-invalid":
            for bad in ("９", "x", "　", "０"):
                term.send(bad)
                marker, _ = term.need_one((BAD, NET), timeout=22)
                check(marker == BAD, "invalid effort advanced to another menu")
                term.need(EFFORT)
            term.send("４")
        elif phase == "new-blank":
            term.send("")
        else:
            term.send("８")
            term.need("请输入第三方 API 接受的 reasoning.effort 值")
            term.send("low")
        term.need(NET)
        term.send("1")
        term.need("请选择是否走本地代理")
        term.send("1")
        term.need(READY, timeout=85)
        term.need("0.177.3", timeout=65)
        state = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
        check(state.get("model") == MODEL and state.get("model_reasoning_effort") == expected,
              "native Codex config lacks the expected configured model and effort")
        check(win["held"](lock) and not seen.is_set(),
              "native launcher did not start under its lock or sent a model request")
        print(f"CODEX_CONFIGURED_EFFORT case={phase} cp={cp} model=owned-configured "
              f"effort={expected} native_version=0.177.3 model_turn=False", flush=True)
    deadline = time.monotonic() + 16
    while win["held"](lock) and time.monotonic() < deadline:
        time.sleep(.2)
    check(not win["held"](lock) and not seen.is_set(), "owned native close retained its lock or sent model request")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    net = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-codex-effort-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "候選", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        product = root / PRODUCT
        original = product.read_bytes()
        a, b = (s.encode() for s in EDITS)
        check(blob(original) == OLD and original.count(a) == 1, "baseline differs from tested production")
        revised = original.replace(a, b, 1)
        with net["closed_model_service"]() as (url, seen):
            settings = {"OPENAI_API_KEY":"fixture-only-local-api", "CODEX_AUTH_MODE":"menu",
                        "CODEX_PROVIDER_MODE":"custom_provider", "CODEX_BASE_URL":url, "CODEX_MODEL":MODEL,
                        "CODEX_REASONING_EFFORT":"medium", "CODEX_STARTUP_INTERACTIVE":"true",
                        "CODEX_PROXY_ENABLED":"false", "CODEX_DISABLE_WEBSOCKET":"true",
                        "CODEX_ENABLE_PLUGINS":"false", "CODEX_DISABLE_APPS":"true"}
            (root / "env.local.ps1").write_bytes(
                "".join(f'$env:{k}="{v}"\n' for k, v in settings.items()).encode())
            trial(root, env, win, seen, "old-invalid", 950, "medium")
            product.write_bytes(revised)
            trial(root, env, win, seen, "new-invalid", 950, "high")
            trial(root, env, win, seen, "new-blank", 936, "medium")
            trial(root, env, win, seen, "new-custom", 936, "low")
        check(not list(host.iterdir()) and not (root / "home/auth-browser.json").exists()
              and not (root / "home/auth-account-json.json").exists(), "owned API stub used other auth or host")
        files[PRODUCT] = item(revised)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CONFIGURED_EFFORT_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)


if __name__ == "__main__":
    main()
