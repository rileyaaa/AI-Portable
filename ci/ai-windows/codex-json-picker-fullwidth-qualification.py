"""Select synthetic JSON rows using the genuine Windows account picker controls."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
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
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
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
    } elseif ($env:PICKER_TEST_EOF -eq '1' -and $script:Writes -eq 0) {
        [Console]::WriteLine('PICKER_RESULT host_refused would_write=0')
    } else { throw }
}
'''
NULL_INPUT = r'''
function Read-Host {
    param([string]$Prompt)
    # Only the explicit synthetic missing-read control shadows host input.
    return $null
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


def run(root, raw, *, eof=False, null=False):
    cmd = (NULL_INPUT if null else "") + SCRIPT
    encoded = base64.b64encode(cmd.encode("utf-16-le")).decode("ascii")
    system = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "OS", "TEMP", "TMP"}}
    env.update(PICKER_TEST_SCRIPT=str(root / PRODUCT), PICKER_TEST_DIRECTORY=str(root),
               PICKER_TEST_EOF=str(int(eof)))
    r = subprocess.run([str(system), "-NoProfile", "-EncodedCommand", encoded], cwd=root, env=env, input=raw,
                       capture_output=True, timeout=20)
    out = r.stdout
    s = re.search(rb"PICKER_RESULT ([a-z_0-9 =]+)", out)
    check(r.returncode == 0 and s is not None, f"actual WinPS picker failed: rc={r.returncode}; receipt="
          f"{s is not None}; stdout_bytes={len(out)}; stderr_bytes={len(r.stderr)}")
    return s.group(1).decode("ascii"), out.count(b"Invalid account selection.")


def verify(root, *, changed):
    cases = [
        ("wide_second", "２\r\n1\r\n", "row=2 would_write=1" if changed else "row=1 would_write=1",
         0 if changed else 1),
        ("wide_first", "１\r\n2\r\n", "row=1 would_write=1" if changed else "row=2 would_write=1",
         0 if changed else 1),
        ("enter_remains_default", "\r\n", "row=1 would_write=1", 0),
        ("invalid_then_ascii", "9999\r\n2\r\n", "row=2 would_write=1", 1),
    ]
    for label, keys, expected, retries in cases:
        got = run(root, keys.encode("utf-8"))
        check(got == (expected, retries), f"case={label} actual={got} changed={changed}")
        print(f"JSON_PICKER candidate={changed} case={label} {got[0]} reprompts={got[1]}", flush=True)
    missing, retried = run(root, b"", null=True)
    check((missing, retried) == (("null_refused would_write=0" if changed else "row=1 would_write=1"), 0),
          "synthetic null control did not show explicit non-selection")
    actual_eof = run(root, b"", eof=True)
    print(f"JSON_PICKER candidate={changed} case=synthetic_null {missing}; actual_redirect_eof={actual_eof[0]}",
          flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-json-picker-ime-", dir=os.environ["RUNNER_TEMP"]) as temp:
        directory = Path(temp).resolve()
        root, archive = directory / "便携", directory / "existing-public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "portable package baseline differs")
        verify(root, changed=False)
        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        verify(root, changed=True)
        check(not (root / "home/auth.json").exists() and not (root / "home/auth-account-json.json").exists(),
              "synthetic picker touched actual credential storage")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; genuine WinPS input with synthetic account rows and no credential writing", flush=True)


if __name__ == "__main__":
    main()
