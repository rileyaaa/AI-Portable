"""Select synthetic JSON rows using the genuine Windows account picker controls."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "login-json.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "dc3ea4005ea8ddf6db3ab68a473b71a19da63110daf550d891d8ec679f5cdeb5"
OLD = "f26c4c63297605049178b86b2172538fe1788c90"
NEW = "9a1baaab843284959755873d7778467ea0612d6c"
NEW_SHA = "02ed8cbd7ec0ccdd349aa70bfbaa48160e0af1de7902a08eeef6a70f50f8d851"
EDIT = json.loads(r'''["        $accountChoice = Read-Host \"Select account (1-$($valid.Count), Enter=1)\"\r\n        if ([string]::IsNullOrWhiteSpace($accountChoice)) { $accountChoice = \"1\" }","        $accountChoice = Read-Host \"Select account (1-$($valid.Count), Enter=1)\"\r\n        if ($null -eq $accountChoice) { throw '未收到账号选择，未导入账号。[LOGIN-SELECT-EOF]' }\r\n        # Match the Codex launcher numbered prompts. Credentials, model names,\r\n        # and any other free-form text are not normalized by this picker.\r\n        for ($digit = 0; $digit -lt 10; $digit++) {\r\n            $accountChoice = $accountChoice.Replace([char](0xFF10 + $digit), [char](0x30 + $digit))\r\n        }\r\n        if ([string]::IsNullOrWhiteSpace($accountChoice)) { $accountChoice = \"1\" }"]''')
SCRIPT = r'''
$ErrorActionPreference = 'Stop'
$tokens = $null; $errors = $null
$a = [System.Management.Automation.Language.Parser]::ParseFile($env:PICKER_TEST_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'account picker source did not parse' }
$f = $a.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq 'Select-LoginJson' },$true)
if ($f.Count -ne 1) { throw 'exact account picker absent' }
. ([scriptblock]::Create($f[0].Extent.Text))
$env:CODEX_MODEL = 'synthetic-configured-model'
$script:Selected = 0
$script:Writes = 0
$HomeDir = $env:PICKER_TEST_DIRECTORY
function Get-CodexClientVersion { return '0.177.3' }
function Read-ScanCache {
    param([string]$ClientVersion)
    if ($ClientVersion -cne '0.177.3') { throw 'unexpected test model version' }
    foreach ($n in 1,2) {
        [pscustomobject]@{ Status='VALID'; Models=@('synthetic-configured-model'); Email="test-row-$n";
            File="placeholder-$n"; Quota=''; Plan=''; Row=$n }
    }
}
function Get-LoginJsonProxyMode { return 'direct' }
function Scan-LoginJson { throw 'network scanning not allowed in this fixture' }
function Write-AuthJson {
    param($Selection, [string]$Model)
    if ($Model -cne 'synthetic-configured-model' -or $Selection.Row -notin @(1,2)) { throw 'unexpected synthetic selection' }
    $script:Selected = $Selection.Row
    $script:Writes++
    # Record which row the production picker would hand to the importer.
    # This is explicitly a fake consumer; no cache, credential or result file is written.
    return 'FAKE-NO-AUTH-WRITTEN'
}
try {
    $null = Select-LoginJson
    [Console]::WriteLine(('PICKER_RESULT row={0} would_write={1}' -f $script:Selected,$script:Writes))
} catch {
    if ($_.Exception.Message.Contains('[LOGIN-SELECT-EOF]')) {
        [Console]::WriteLine(('PICKER_RESULT null_refused would_write={0}' -f $script:Writes))
    } else { throw }
}
'''
NULL_INPUT = r'''
if ($env:PICKER_TEST_NULL -ceq '1') {
    function Read-Host {
        param([string]$Prompt)
        # Only this explicit synthetic missing-read control shadows host input.
        return $null
    }
}
'''


def check(value, label):
    if not value:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original account picker differs")
    before, after = (text.encode("utf-8") for text in EDIT)
    check(raw.count(before) == 1, "actual selector edit anchor differs")
    data = raw.replace(before, after, 1)
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate account picker differs")
    return data


def verify(root, fixture, host, tools, *, changed):
    # The standalone test driver does not run the portable launcher. Put its
    # WinPS console/cache state in the owned driver folder, not the host probe.
    env = tools["fixture_environment"](fixture)
    env.pop("OPENAI_API_KEY", None)
    env.update(PICKER_TEST_SCRIPT=str(root / PRODUCT), PICKER_TEST_DIRECTORY=str(fixture))
    cases = [
        ("wide_second", "２", "1", 2 if changed else 1, not changed, 936),
        ("wide_first", "１", "2", 1 if changed else 2, not changed, 950),
        ("enter_remains_default", "", None, 1, False, 65001),
        ("invalid_then_ascii", "9999", "2", 2, True, 65001),
    ]
    for label, keys, fallback, expected, reprompt, page in cases:
        with tools["Console"](fixture, env, columns=180, codepage=page) as t:
            t.need("Select account (1-2, Enter=1)")
            t.send(keys)
            markers = ("Invalid account selection.", f"PICKER_RESULT row={expected} would_write=1")
            observed, _ = t.need_one(markers, timeout=12)
            check(observed == markers[0 if reprompt else 1], f"unexpected reprompt/choice: {label}, changed={changed}")
            if reprompt:
                t.need("Select account (1-2, Enter=1)")
                t.send(fallback)
                t.need(markers[1], timeout=12)
            t.finish()
        print(f"JSON_PICKER candidate={changed} case={label} cp={page} row={expected} reprompt={reprompt}", flush=True)
    with tools["Console"](fixture, dict(env, PICKER_TEST_NULL="1"), columns=180, codepage=65001) as t:
        t.need("PICKER_RESULT null_refused would_write=0" if changed else "PICKER_RESULT row=1 would_write=1")
        t.finish()
    print(f"JSON_PICKER candidate={changed} case=synthetic_null no_selection={changed}", flush=True)

def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-json-picker-ime-", dir=os.environ["RUNNER_TEMP"]) as temp:
        directory = Path(temp).resolve()
        root, archive = directory / "便携", directory / "existing-public.zip"
        fixture, host = directory / "test-only-terminal", directory / "unrelated"
        fixture.mkdir()
        host.mkdir()
        # A separate test-only BAT runs the isolated picker AST with synthetic
        # account rows. It never runs the shipping account/import entry point.
        (fixture / "启动AI.bat").write_bytes(
            b'@"%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" '
            b'-NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0picker-fixture.ps1"\r\n'
            b'@exit /b %ERRORLEVEL%\r\n')
        (fixture / "picker-fixture.ps1").write_bytes((NULL_INPUT + SCRIPT).encode("utf-8-sig"))
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "portable package baseline differs")
        pin_only = sys.argv[1:] == ["--pin-only"]
        check(not sys.argv[1:] or pin_only, "unknown qualification mode")
        if not pin_only:
            verify(root, fixture, host, tools, changed=False)
        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        if not pin_only:
            verify(root, fixture, host, tools, changed=True)
        check(not (root / "home/auth.json").exists() and not (root / "home/auth-account-json.json").exists(),
              "synthetic picker touched actual credential storage")
        check(not list(host.iterdir()), "test-only picker touched unrelated host")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        if pin_only:
            print("RESULT=IDENTITY_ONLY; reuse prior native console decision receipts; no second execution", flush=True)
        else:
            print("RESULT=PRODUCT_FIX; Windows console and WinPS picker with synthetic rows; no credential writing", flush=True)


if __name__ == "__main__":
    main()
