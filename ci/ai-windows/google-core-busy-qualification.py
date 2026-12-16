"""Validate the full source-pinned Windows tree for Google CLI file-state diagnostics."""
import hashlib
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CLEANER = "清理缓存.ps1"


def main():
    native = runpy.run_path(str(HERE.with_name("google-core-file-state.py")))
    check = native["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    staging = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    ctl = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    source = HERE.parents[2]
    packer = runpy.run_path(str(source / "tool/package-release.py"))
    template = staging["public_source"](CLEANER, staging["TEMPLATE_BLOB"])
    template_identity = {"size": len(template), "sha256": hashlib.sha256(template).hexdigest()}
    with tempfile.TemporaryDirectory(prefix="ai-agy-busy-qualified-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "original-public.zip"
        host.mkdir()
        staging["download_baseline"](archive)
        files = staging["stage_tree"](archive, root)
        archive.unlink()
        reviewed = {**files, CLEANER: template_identity, CHERRY: {"git_blob": "HEAD:" + CHERRY}}
        approved = (source / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(packer["owner_inventory"](reviewed) == approved, "tree differs from the reviewed owner input")
        native["verify"](root, host, ctl)
        staging["assert_unchanged"](root, files)
        print("PASS source-pinned original executable and full packaged identity; no package or artifacts published", flush=True)


if __name__ == "__main__":
    main()
