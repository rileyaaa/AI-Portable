"""Qualify the exact Windows Ctrl+C status change in a hash-pinned package."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
MEMBER = "run-ai.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def id_for(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def main():
    tests = runpy.run_path(str(HERE.with_name("codex-console-ctrl-c.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    streams = runpy.run_path(str(HERE.with_name("codex-interactive-cancel.py")))
    check = tests["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="ai-codex-console-status-candidate-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        states = stage["stage_tree"](archive, root)
        archive.unlink()

        def approved_pin(values):
            reviewed = {**values, CLEANER: id_for(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}}
            return packer["owner_inventory"](reviewed)

        approved = (repo / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(approved_pin(states) == approved, "starting Windows candidate did not match owner inventory")
        path = root / MEMBER
        before = path.read_bytes()
        left, right = (part.encode() for part in json.loads(PATCH))
        check(id_for(before) == states[MEMBER] and before.count(left) == 1, "starting dispatcher bytes changed")
        after = before.replace(left, right, 1)
        record = id_for(after)
        blob = hashlib.sha1(f"blob {len(after)}\0".encode("ascii") + after).hexdigest()
        pins = json.loads(PINS)
        check(blob == pins["blob"] and record["sha256"] == pins["sha256"], "proposed dispatcher bytes changed")
        path.write_bytes(after)
        states[MEMBER] = record

        def read(name):
            return template if name == CLEANER else (root / stage["relative"](name)).read_bytes()

        rendered = packer["render_cleaner"]({name: item for name, item in states.items() if name != CLEANER}, read)
        (root / CLEANER).write_bytes(rendered)
        states[CLEANER] = id_for(rendered)
        print(f"CONSOLE_CTRL_C_PINS owner={approved_pin(states)} tree={packer['owner_inventory'](states)} "
              f"cleaner={states[CLEANER]['sha256']}", flush=True)
        tests["verify"](root, host, native, common, streams)
        stage["assert_unchanged"](root, states)
        print("PASS byte-exact full Windows candidate on real Ctrl+C, success, and ordinary errors", flush=True)


PATCH = "[\"$global:LASTEXITCODE = 0\\n& $adapter @forward\",\"# Windows PowerShell 5.1 -File otherwise reports 0 for Ctrl+C, even\\n# when the adapter did not finish. Only fix the independent exec host.\\n$ownsExecFileHost = $false\\nif (!$picker -and $provider -eq 'codex' -and $forward.Count -gt 0 -and $forward[0] -cin @('exec','e')) {\\n    $hostArguments = [Environment]::GetCommandLineArgs()\\n    for ($i = 1; $i -lt ($hostArguments.Length - 1); $i++) {\\n        if ($hostArguments[$i] -ieq '-NoExit') { break }\\n        if ($hostArguments[$i] -ieq '-File') {\\n            try { $ownsExecFileHost = [IO.Path]::GetFullPath($hostArguments[$i + 1]) -ieq $PSCommandPath }\\n            catch [ArgumentException] {}\\n            break\\n        }\\n    }\\n}\\n$global:LASTEXITCODE = 0\\n$adapterCompleted = $false\\n$adapterFailed = $false\\ntry {\\n    & $adapter @forward\\n    $adapterCompleted = $true\\n} catch {\\n    $adapterFailed = $true\\n    throw\\n} finally {\\n    if ($ownsExecFileHost -and !$adapterCompleted -and !$adapterFailed) {\\n        # An externally stopped runspace skips catch and the final 'exit'.\\n        # This is only our -File process, after the adapter's cleanup unwinds.\\n        [Environment]::Exit(130)\\n    }\\n}\"]"
PINS = "{\"sha256\":\"3beda091e0ee8bcd932450eb0c380c08315c1fe471205e223643cf4ffeebae5f\",\"blob\":\"df3bfb4b5e93cd21b8f54f41831678f18cdb4688\"}"


if __name__ == "__main__":
    main()
