"""Qualify exact proposed file-lock diagnostics in the verified Windows tree."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CLEANER = "清理缓存.ps1"


def identity(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def main():
    native = runpy.run_path(str(HERE.with_name("google-core-file-state.py")))
    check = native["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    staging = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    ctl = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    source = HERE.parents[1]
    packer = runpy.run_path(str(source / "tool/package-release.py"))
    template = staging["public_source"](CLEANER, staging["TEMPLATE_BLOB"])
    changes = json.loads(CHANGES)
    pins = json.loads(PINS)
    with tempfile.TemporaryDirectory(prefix="ai-agy-busy-qualified-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "original-public.zip"
        host.mkdir()
        staging["download_baseline"](archive)
        files = staging["stage_tree"](archive, root)
        archive.unlink()
        def owner_pin(values):
            reviewed = {**values, CLEANER: identity(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}}
            return packer["owner_inventory"](reviewed)
        current = (source / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(owner_pin(files) == current, "the starting equivalent tree does not match the existing owner inventory")
        touched = set()
        for member, (before, after) in changes.items():
            path = root / staging["relative"](member)
            raw = path.read_bytes()
            old, new = before.encode(), after.encode()
            check(raw.count(old) == 1 and identity(raw) == files[member], "exact original candidate member changed")
            result = raw.replace(old, new, 1)
            selected = identity(result)
            blob = hashlib.sha1(f"blob {len(result)}\0".encode("ascii") + result).hexdigest()
            check(selected["sha256"] == pins[member]["sha256"] and blob == pins[member]["blob"], "candidate byte identity")
            path.write_bytes(result)
            files[member] = selected
            touched.add(member)
        check(touched == {"tool/antigravity-core.ps1", "tool/antigravity/menu.py"}, "unexpected candidate payload delta")
        def read(member):
            return template if member == CLEANER else (root / staging["relative"](member)).read_bytes()
        rendered = packer["render_cleaner"]({name: entry for name, entry in files.items() if name != CLEANER}, read)
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        tree = packer["owner_inventory"](files)
        print(f"AGY_QUALIFIED_PINS owner={owner_pin(files)} tree={tree} cleaner={files[CLEANER]['sha256']}", flush=True)
        native["verify"](root, host, ctl)
        staging["assert_unchanged"](root, files)
        print("PASS fully qualified original executable and exact product source; no package or artifacts published", flush=True)


CHANGES = "{\"tool/antigravity/menu.py\":[\"        if result.returncode:\\n            raise PortableError(\\\"内置 Google CLI 缺失或校验失败，请重新解压完整便携包。[AGY-VERIFY]\\\")\",\"        if result.returncode == 4:\\n            raise PortableError(\\\"Google CLI 校验文件暂时被占用，无法确认完整性。\\\"\\n                                \\\"请关闭占用程序或稍后重试。[AGY-VERIFY-BUSY]\\\")\\n        if result.returncode:\\n            raise PortableError(\\\"内置 Google CLI 缺失或校验失败，请重新解压完整便携包。[AGY-VERIFY]\\\")\"],\"tool/antigravity-core.ps1\":[\"    [void](Resolve-AntigravityCore -Root (Split-Path -Parent $PSScriptRoot))\",\"    try {\\n        [void](Resolve-AntigravityCore -Root (Split-Path -Parent $PSScriptRoot))\\n    } catch {\\n        $cause = $_.Exception\\n        while ($cause.InnerException) { $cause = $cause.InnerException }\\n        # Win32 sharing/lock violations are temporary, not proof of damaged bytes.\\n        if ($cause -is [IO.IOException] -and (($cause.HResult -band 0xffff) -in @(32,33))) {\\n            [Console]::Error.WriteLine('Pinned Google CLI verification is temporarily blocked by a file lock.')\\n            exit 4\\n        }\\n        throw\\n    }\"]}"
PINS = "{\"tool/antigravity/menu.py\":{\"blob\":\"a26cb39c5e9c761818f29d995068b6eda0561ba2\",\"sha256\":\"a4dbc36a9cba3b4f04720815670ffdc9d209454ab86c7a30b88cdeeef719c78c\"},\"tool/antigravity-core.ps1\":{\"blob\":\"9f03202d031a4f9e21d295711da5ef4915e3c547\",\"sha256\":\"d73bc73b082ef2e7964a1851ae17691732ff180772a463921810220baf04f4da\"}}"

if __name__ == "__main__":
    main()
