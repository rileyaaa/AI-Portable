"""Quantify full-width Codex network choices in the actual Windows launcher."""
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "40ef511039126729b1cb17fecb8244c66577e858996001338447d627e9858087"
OLD = "cd1bcf19d207b6d2d90c5566e653b5bbf8475552"
NEW = "6a2ed9ce5b2d1f5dd9cebbf10b1efffb01b5fbb9"
NEW_SHA = "a3428f4d3cb646b32af114687205d22abe3e3ef80a82b547ac11917b6ae370a6"
EDITS = json.loads(r'''[["        $JsonProxyChoice = Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"","        $JsonProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $JsonProxyDefault)\"))"],["    $NetChoice = Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"","    $NetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网 (1/2, 回车=默认: $DefNet)\"))"],["        $ProxyChoice = Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"","        $ProxyChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择是否走本地代理 (1/2, 回车=默认: $DefProxy)\"))"],["        $ProxyNetChoice = Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"","        $ProxyNetChoice = ConvertTo-CodexNumericMenuInput ([string](Read-Host \"请选择联网命令是否走代理 (1/2, 回车=默认: $DefProxySub)\"))"]]''')
PS = r'''
$ErrorActionPreference = 'Stop'
$ts = $null; $es = $null
$a = [System.Management.Automation.Language.Parser]::ParseFile($env:AI_FIXTURE_ADAPTER, [ref]$ts, [ref]$es)
if ($es.Count) { throw 'source parse failed' }
$converter = $a.Find({param($x) $x -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $x.Name -eq 'ConvertTo-CodexNumericMenuInput'}, $true)
. ([scriptblock]::Create($converter.Extent.Text))
function Read-Host { param([string]$Prompt) return $script:keys }
foreach ($name in 'JsonProxyChoice','NetChoice','ProxyChoice','ProxyNetChoice') {
    $x = $a.FindAll({param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
        $n.Left -is [System.Management.Automation.Language.VariableExpressionAst] -and
        $n.Left.VariablePath.UserPath -ceq $name}, $true)
    if ($x.Count -ne 1) { throw 'assignment missing' }
    $s = [scriptblock]::Create($x[0].Extent.Text)
    foreach ($key in '', '1', '2', ([string][char]0xff11), ([string][char]0xff12), 'unrecognized') {
        $script:keys = $key
        . $s
        $actual = ([string](Get-Variable $name -ValueOnly)).Trim()
        $expected = $key
        if ($env:AI_FIXTURE_CHANGED -eq '1') {
            if ($key -ceq [string][char]0xff11) { $expected = '1' }
            if ($key -ceq [string][char]0xff12) { $expected = '2' }
        }
        if ($actual -cne $expected) { throw "numbered choice receiver $name produced unexpected value" }
    }
}
# Run the actual networking steps from the real startup conditional. The
# earlier login section is intentionally not run, so no account is needed.
$branch = $a.Find({param($x) $x -is [System.Management.Automation.Language.IfStatementAst] -and
    $x.Clauses.Count -eq 1 -and $x.Clauses[0].Item1.Extent.Text.Trim() -ceq '$ShowStartupMenu' -and
    $x.Clauses[0].Item2.Extent.Text.Contains('请选择联网命令是否走代理')}, $true)
if ($null -eq $branch) { throw 'actual startup condition missing' }
$st = $branch.Clauses[0].Item2.Statements
$from = -1
for ($i = 0; $i -lt $st.Count; $i++) {
    if ($st[$i].Extent.Text.Contains('联网（仅影响 Codex 调用的本地命令，不影响访问 API）:')) {
        $from = $i
        break
    }
}
if ($from -lt 0) { throw 'actual network portion missing' }
$run = [scriptblock]::Create(($st[$from..($st.Count - 1)] | ForEach-Object {$_.Extent.Text}) -join "`n")
$DefNet = $DefProxy = '关闭'
$DefProxySub = '否'
$UseAccountJsonLogin = $false
function Read-Host { param([string]$Prompt) return $script:menuAnswer }
foreach ($case in @('ascii-on','ascii-off','wide-on','wide-off','blank','json-keeps-prior-proxy')) {
    $env:CODEX_SANDBOX_NETWORK_ACCESS = 'false'
    $env:CODEX_PROXY_ENABLED = 'false'
    $env:CODEX_PROXY_FOR_SUBPROCESS = 'false'
    $env:CODEX_PROXY_BYPASS_MODEL = 'true'
    $UseAccountJsonLogin = $case -eq 'json-keeps-prior-proxy'
    $script:menuAnswer = ''
    if ($case -eq 'ascii-on') { $script:menuAnswer = '2' }
    if ($case -eq 'ascii-off') { $script:menuAnswer = '1' }
    if ($case -eq 'wide-on') { $script:menuAnswer = [string][char]0xff12 }
    if ($case -eq 'wide-off') { $script:menuAnswer = [string][char]0xff11 }
    if ($case -in @('ascii-off','wide-off') -or $UseAccountJsonLogin) {
        $env:CODEX_SANDBOX_NETWORK_ACCESS = 'true'
        $env:CODEX_PROXY_ENABLED = 'true'
        $env:CODEX_PROXY_FOR_SUBPROCESS = 'true'
    }
    . $run
    $expectedNet = $expectedProxy = $expectedSub = 'false'
    if ($case -eq 'ascii-on' -or
        ($case -eq 'wide-on' -and $env:AI_FIXTURE_CHANGED -eq '1') -or
        ($case -eq 'wide-off' -and $env:AI_FIXTURE_CHANGED -eq '0') -or $UseAccountJsonLogin) {
        $expectedNet = $expectedProxy = $expectedSub = 'true'
    }
    # The third question isn't asked when the first two are explicitly off;
    # its configured preference stays true but cannot inject a shell proxy.
    if ($case -eq 'ascii-off' -or ($case -eq 'wide-off' -and $env:AI_FIXTURE_CHANGED -eq '1')) {
        $expectedSub = 'true'
    }
    if ($env:CODEX_SANDBOX_NETWORK_ACCESS -cne $expectedNet -or $env:CODEX_PROXY_ENABLED -cne $expectedProxy -or
        $env:CODEX_PROXY_FOR_SUBPROCESS -cne $expectedSub) { throw "real network menu: $case" }
    Write-Output ("NETWORK_PICKER_EFFECTIVE case={0} network={1} proxy={2} subprocess_flag={3}" -f
        $case,$expectedNet,$expectedProxy,$expectedSub)
}
Write-Output 'NETWORK_PICKER_RECEIVERS=4x6'
'''


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original Codex network picker differs")
    s = raw.decode("utf-8")
    for a, b in EDITS:
        check(s.count(a) == 1, "Codex network picker anchor differs")
        s = s.replace(a, b, 1)
    data = s.encode()
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate network picker differs")
    return data


def verify_receivers(root, *, changed):
    engine = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    encoded = base64.b64encode(PS.encode("utf-16-le")).decode("ascii")
    env = dict(os.environ, AI_FIXTURE_ADAPTER=str(root / PRODUCT), AI_FIXTURE_CHANGED=str(int(changed)))
    run = subprocess.run([str(engine), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                         cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
    check(run.returncode == 0 and b"NETWORK_PICKER_RECEIVERS=4x6" in run.stdout,
          "Windows PowerShell did not execute the exact four targeted input receivers")
    receipts = [line for line in run.stdout.decode("utf-8", errors="replace").splitlines()
                if line.startswith("NETWORK_PICKER_EFFECTIVE case=")]
    check(len(receipts) == 6, "exact network startup control branch was not exercised")
    for line in receipts:
        print(f"CODEX_NETWORK_EFFECTIVE candidate={changed} {line}", flush=True)
    print(f"CODEX_NETWORK_RECEIVERS candidate={changed} cases=24; JSON proxy receiver covered before import", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-codex-network-keys-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "original portable package differs")
        verify_receivers(root, changed=False)
        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        verify_receivers(root, changed=True)
        check(not list(host.iterdir()) and not (root / "home/auth-browser.json").exists()
              and not (root / "home/auth-account-json.json").exists(),
              "proof did not leave original account state untouched")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; exact WinPS 5.1 launcher network branch, no Codex account or pipeline", flush=True)


if __name__ == "__main__":
    main()
