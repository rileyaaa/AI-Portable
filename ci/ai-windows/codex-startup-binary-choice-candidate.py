"""Exact Windows Codex startup typo candidate using the public packaged original."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "718534e5ff4380c3c3f2e7052485d27a9caa94d7"
EDITS = [["function Read-CodexLoginChoice {","function Read-CodexStartupToggle {\r\n    param([string]$Prompt)\r\n    while ($true) {\r\n        $reply = Read-Host $Prompt\r\n        if ($null -eq $reply) { exit 80 }\r\n        if ($reply -ceq '') { return '' }\r\n        $choice = ConvertTo-CodexNumericMenuInput $reply\r\n        if ($choice -in @('1', '2')) { return $choice }\r\n        Write-Host '请输入 1 或 2；只有直接按回车才使用默认值。' -ForegroundColor Yellow\r\n    }\r\n}\r\n\r\nfunction Read-CodexLoginChoice {"],["    $NetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"))\r\n    switch ($NetChoice.Trim()) {","    $NetChoice = Read-CodexStartupToggle -Prompt \"请选择联网 (1/2, 回车=默认: $DefNet)\"\r\n    switch ($NetChoice) {"],["        $ProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"))\r\n        switch ($ProxyChoice.Trim()) {","        $ProxyChoice = Read-CodexStartupToggle -Prompt \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"\r\n        switch ($ProxyChoice) {"],["        $ProxyNetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"))\r\n        switch ($ProxyNetChoice.Trim()) {","        $ProxyNetChoice = Read-CodexStartupToggle -Prompt \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"\r\n        switch ($ProxyNetChoice) {"]]
COMMENT = ["default { }  # 回车或其它输入 = 沿用 env.ps1 的默认值","default { }  # 只有直接回车才沿用 env.ps1 的默认值"]
FOCUSED = "param([string]$Product, [switch]$Eof)\n$ErrorActionPreference = 'Stop'\n$errors = $null\n$tree = [System.Management.Automation.Language.Parser]::ParseFile($Product, [ref]$null, [ref]$errors)\nif ($errors.Count) { throw 'Candidate PowerShell parse failed' }\n$functions = $tree.FindAll({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -in @('ConvertTo-CodexNumericMenuInput', 'Read-CodexStartupToggle')}, $false)\nif ($functions.Count -ne 2) { throw 'Expected exactly two startup-choice helpers' }\nforeach ($fn in $functions) { . ([scriptblock]::Create($fn.Extent.Text)) }\nfunction Read-Host {\n    param([string]$Prompt)\n    if ($Eof) { return $null }\n    if (-not $script:keys.Count) { throw 'Unexpected extra question' }\n    return $script:keys.Dequeue()\n}\nif ($Eof) {\n    Read-CodexStartupToggle -Prompt 'owned EOF control'\n    throw 'EOF continued instead of returning'\n}\nforeach ($case in @(\n    @{ Keys = @(''); Want = '' },\n    @{ Keys = @('3', '２'); Want = '2' },\n    @{ Keys = @(' ', 'x', '１'); Want = '1' }\n)) {\n    $script:keys = New-Object 'System.Collections.Generic.Queue[string]'\n    foreach ($key in $case.Keys) { $script:keys.Enqueue([string]$key) }\n    $actual = Read-CodexStartupToggle -Prompt 'owned numeric fixture'\n    if ($actual -cne $case.Want -or $script:keys.Count) { throw 'Numeric fixture chose silently or forgot the next explicit key' }\n}\nWrite-Host 'PASS focused Windows blank / invalid / IME toggle helper controls'\n"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    controller = runpy.run_path(str(HERE.with_name("codex-startup-binary-choice.py")))
    endpoint = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    power = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    with tempfile.TemporaryDirectory(prefix="owned-codex-exact-binary-choice-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d)
        root, host, archive = base / "候選", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        product = root / PRODUCT
        original = product.read_bytes()
        check(blob(original) == OLD, "Codex baseline source differs from tested launcher")
        revised = original
        for before, after in EDITS:
            before, after = before.encode("utf-8"), after.encode("utf-8")
            check(revised.count(before) == 1, "candidate source anchor shifted")
            revised = revised.replace(before, after, 1)
        left, right = (x.encode("utf-8") for x in COMMENT)
        check(revised.count(left) == 3, "candidate comments drifted")
        revised = revised.replace(left, right)
        with endpoint["closed_model_service"]() as (url, touched):
            local, expected, factory = controller["configure"](root, url)
            proxy = f"http://127.0.0.1:{urlsplit(url).port}"
            controller["trial"](root, env, win, touched, proxy, mode="original", cp=950)
            product.write_bytes(revised)
            files[PRODUCT] = item(revised)
            focused = base / "portable-focused.ps1"
            focused.write_text(FOCUSED, encoding="utf-8-sig")
            args = [str(power), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                    str(focused), "-Product", str(product)]
            subprocess.run(args, cwd=root, check=True, timeout=25)
            result = subprocess.run([*args, "-Eof"], cwd=root, timeout=25)
            check(result.returncode == 80, "EOF did not return before applying a startup choice")
            print("PASS focused EOF returns without choosing a value", flush=True)
            for mode, cp in (("corrected", 950), ("off", 936), ("blank", 936)):
                controller["trial"](root, env, win, touched, proxy, mode=mode, cp=cp)
            check(not touched.is_set() and local.read_bytes() == expected and not list(host.iterdir()) and
                  not (root / "home/auth-browser.json").exists() and not (root / "home/auth-account-json.json").exists(),
                  "configured tests touched real account, host, model turn or local settings")
            (root / "env.ps1").write_bytes(factory)

        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(revised)} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=CODEX_ACTUAL_STARTUP_INPUT; native pinned program; no model turn or account", flush=True)


if __name__ == "__main__":
    main()
