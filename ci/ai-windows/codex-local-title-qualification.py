"""Validate the source-pinned Codex Windows package's exact-title resume behavior."""
import hashlib
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def main():
    cases = runpy.run_path(str(HERE.with_name("codex-resume-local-name.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    fixture = runpy.run_path(str(HERE.with_name("codex-native-archive.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    check = cases["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    template_identity = {"size": len(template), "sha256": hashlib.sha256(template).hexdigest()}
    with tempfile.TemporaryDirectory(prefix="ai-native-named-resume-qualified-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        reviewed = {**files, CLEANER: template_identity, CHERRY: {"git_blob": "HEAD:" + CHERRY}}
        approved = (repo / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(packer["owner_inventory"](reviewed) == approved, "package inputs differ from the reviewed owner inventory")
        cases["verify"](root, host, native, wire, timeline, fixture)
        stage["assert_unchanged"](root, files)
        print("PASS exact local title and UUID routing in the source-pinned Windows package; no artifact", flush=True)


if __name__ == "__main__":
    main()
