"""Verify the fixed Ctrl+C result in the exact source-pinned Windows tree."""
import hashlib
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def main():
    tests = runpy.run_path(str(HERE.with_name("codex-console-ctrl-c.py")))
    check = tests["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    streams = runpy.run_path(str(HERE.with_name("codex-interactive-cancel.py")))
    repo = HERE.parents[2]
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    template_identity = {"size": len(template), "sha256": hashlib.sha256(template).hexdigest()}
    with tempfile.TemporaryDirectory(prefix="ai-codex-console-status-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        states = stage["stage_tree"](archive, root)
        archive.unlink()
        approved = (repo / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(packer["owner_inventory"]({**states, CLEANER: template_identity, CHERRY: {"git_blob": "HEAD:" + CHERRY}})
              == approved, "Windows candidate must match the reviewed owner inventory")
        tests["verify"](root, host, native, common, streams)
        stage["assert_unchanged"](root, states)
        print("PASS source-pinned Windows Ctrl+C shell status, normal success, and ordinary errors", flush=True)


if __name__ == "__main__":
    main()
