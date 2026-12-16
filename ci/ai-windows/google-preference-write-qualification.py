"""Audit stale Google preference writes in the exact Windows candidate tree."""
import hashlib
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve()
MEMBER = "tool/antigravity/menu.py"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CLEANER = "清理缓存.ps1"


def run_unit_fixture(root, repo):
    test = root / "tests/test_antigravity_menu.py"
    test.parent.mkdir()
    shutil.copyfile(repo / "tests/test_antigravity_menu.py", test)
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(test)],
                   cwd=root, stdin=subprocess.DEVNULL, check=True, timeout=80)


def main():
    native = runpy.run_path(str(HERE.with_name("google-preferences-concurrent-edit.py")))
    check = native["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    repo = HERE.parents[2]
    with tempfile.TemporaryDirectory(prefix="ai-agy-preference-write-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        if sys.argv[1:] == ["--unit-only"]:
            member, pinned = stage["OVERLAY"][MEMBER]
            target = parent / MEMBER
            target.parent.mkdir(parents=True)
            target.write_bytes(stage["public_source"](member, pinned))
            shutil.copyfile(repo / "tool/cli-versions.json", parent / "tool/cli-versions.json")
            run_unit_fixture(parent, repo)
            return
        packer = runpy.run_path(str(repo / "tool/package-release.py"))
        helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        source_template = {"size": len(template), "sha256": hashlib.sha256(template).hexdigest()}
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        installed = stage["stage_tree"](archive, root)
        archive.unlink()
        reviewed = {**installed, CLEANER: source_template, CHERRY: {"git_blob": "HEAD:" + CHERRY}}
        approved = (repo / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(packer["owner_inventory"](reviewed) == approved, "package input differs from the reviewed owner source")
        native["verify"](root, host, helper)
        run_unit_fixture(root, repo)
        stage["assert_unchanged"](root, installed)
        print("PASS source-pinned Windows package Google settings protection; no archive or artifact published", flush=True)


if __name__ == "__main__":
    main()
