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
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::WriteLine('JSON_PICKER_STAGE started')
$tokens = $null; $errors = $null
$a = [System.Management.Automation.Language.Parser]::ParseFile($env:PICKER_TEST_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'account picker parse failed' }
$nodes = $a.FindAll({param($n) $n -is [System.Management.Automation.Language.WhileStatementAst] -and
    $n.Extent.Text.Contains('Select account (1-') -and $n.Extent.Text.Contains('$accountChoice')}, $true)
if ($nodes.Count -ne 1) { throw 'exact account-choice loop absent' }
$loop = [scriptblock]::Create($nodes[0].Extent.Text)
[Console]::WriteLine('JSON_PICKER_STAGE parsed_loop')
$inputJson = [Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($env:PICKER_TEST_KEYS))
$script:InputValues = @((ConvertFrom-Json $inputJson).values)
$script:Position = 0
function Read-Host {
    param([string]$Prompt)
    if (++$script:Position -gt $script:InputValues.Count) { throw 'input exhausted' }
    return $script:InputValues[$script:Position - 1]
}
$valid = @('synthetic-1','synthetic-2')
$accountIndex = 0
try {
    . $loop
    [Console]::WriteLine(('PICKER_RESULT row={0} inputs={1}' -f $accountIndex,$script:Position))
} catch {
    if ($_.Exception.Message.Contains('[LOGIN-SELECT-EOF]')) {
        [Console]::WriteLine(('PICKER_RESULT null_refused inputs={0}' -f $script:Position))
    } else { throw }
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


def run(root, inputs):
    encoded = base64.b64encode(SCRIPT.encode("utf-16-le")).decode("ascii")
    key_blob = base64.b64encode(json.dumps({"values": inputs}, ensure_ascii=False).encode("utf-8")).decode()
    system = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "OS", "TEMP", "TMP"}}
    env.update(PICKER_TEST_SCRIPT=str(root / PRODUCT), PICKER_TEST_DIRECTORY=str(root), PICKER_TEST_KEYS=key_blob)
    try:
        r = subprocess.run([str(system), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], cwd=root, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    except subprocess.TimeoutExpired as failure:
        out = failure.stdout or b""
        keep = re.findall(rb"JSON_PICKER_STAGE (?:started|parsed_loop)", out)
        raise AssertionError(f"isolated WinPS picker exceeded budget; classification={keep}") from None
    out = r.stdout
    s = re.search(rb"PICKER_RESULT ([a-z_0-9 =]+)", out)
    check(r.returncode == 0 and s is not None, f"WinPS picker failed rc={r.returncode}; "
          f"receipt={s is not None}; stdout_bytes={len(out)}; stderr_bytes={len(r.stderr)}")
    return s.group(1).decode("ascii")


def verify(root, *, changed):
    cases = [
        ("wide_second", ["２", "1"], "row=2 inputs=1" if changed else "row=1 inputs=2"),
        ("wide_first", ["１", "2"], "row=1 inputs=1" if changed else "row=2 inputs=2"),
        ("enter_remains_default", [""], "row=1 inputs=1"),
        ("invalid_then_ascii", ["9999", "2"], "row=2 inputs=2"),
        ("null_read", [None], "null_refused inputs=1" if changed else "row=1 inputs=1"),
    ]
    for label, keys, expected in cases:
        got = run(root, keys)
        check(got == expected, f"case={label} actual={got} changed={changed}")
        print(f"JSON_PICKER candidate={changed} case={label} {got}", flush=True)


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
        print("RESULT=PRODUCT_FIX; exact WinPS chooser loop with synthetic inputs and no account functions; no credential writing", flush=True)


if __name__ == "__main__":
    main()
