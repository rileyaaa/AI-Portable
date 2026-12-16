"""Exercise the real Google skill updater with an owned, locked NTFS file."""
import msvcrt
import os
from pathlib import Path
import runpy
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def write_guide(path, description):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {path.parent.name}\ndescription: {description}\n---\n", encoding="utf-8")


def main():
    dependency = ROOT / "tool/python/Lib/site-packages"
    sys.path.insert(0, str(dependency))
    import yaml
    check(Path(yaml.__file__).resolve().parent == (dependency / "yaml").resolve(),
          "must use the existing packaged YAML sources")
    sync = runpy.run_path(str(ROOT / "tool/antigravity-skills.py"))["sync"]
    with tempfile.TemporaryDirectory(prefix="portable-skill-lock-", dir=os.environ["RUNNER_TEMP"]) as sandbox:
        root = Path(sandbox).resolve() / "AI 中文技能"
        profile = root / "antigravity/home"
        busy = root / "home/skills/busy/SKILL.md"
        other = root / "home/skills/other/SKILL.md"
        target = profile / ".gemini/config/skills"
        write_guide(busy, "Original skill")
        write_guide(other, "Other original")
        sync(root, profile)
        old = (target / "antigravity-busy/SKILL.md").read_bytes()
        write_guide(busy, "Revised busy skill")
        write_guide(other, "Other update")

        with busy.open("r+b", buffering=0) as opened:
            msvcrt.locking(opened.fileno(), msvcrt.LK_NBLCK, 16)
            try:
                # The editor's lock is not an open failure. Prove the precise
                # post-open read error before checking the actual updater.
                with busy.open("rb") as reader:
                    try:
                        reader.read(8)
                    except PermissionError:
                        pass
                    else:
                        raise AssertionError("expected second-handle read to be blocked on NTFS")
                sync(root, profile)
                check((target / "antigravity-busy/SKILL.md").read_bytes() == old,
                      "locked guide was not preserved byte for byte")
                check(b"Other update" in (target / "antigravity-other/SKILL.md").read_bytes(),
                      "locked guide prevented another skill from updating")
            finally:
                opened.seek(0)
                msvcrt.locking(opened.fileno(), msvcrt.LK_UNLCK, 16)
        sync(root, profile)
        check(b"Revised busy skill" in (target / "antigravity-busy/SKILL.md").read_bytes(),
              "previously locked skill did not catch up on the next sync")
    print("PASS real Win32 post-open read lock leaves only its old guide intact; other skills update and the locked guide catches up")


if __name__ == "__main__":
    main()
