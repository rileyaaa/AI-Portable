"""Read the original Google release notes after moving the work project."""
import hashlib
import json
import os
import re
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCTS = {"tool/antigravity/menu.py":{"old":"ffce83088c99a4856637ce92954c8281b166027b","new":"9b3ac9ba0b74c291821cb18a0d56b829e30d48f8","edits":[["def read_only_history(args):\n","def public_changelog(args):\n    # Published notes may refresh a cache, but are not workspace work.\n    return tuple(args) in {(\"changelog\",), (\"changelog\", \"--help\"), (\"changelog\", \"-h\")}\n\n\ndef read_only_history(args):\n"],["                       or read_only_history(args))\n","                       or read_only_history(args) or public_changelog(args))\n"]]},"run-antigravity.ps1":{"old":"c30dc30d1480117da1e9d1f189a31c67467d1104","new":"321c3c143ffef180181c4a37a17c9db94edbec70","edits":[["    # The local history listing does not use agent skills. Keep it available\n","    # Published release notes use the selected Google proxy, but no shared skills.\n    if ($Arguments[0] -ceq 'changelog' -and\n        ($Arguments.Count -eq 1 -or\n         ($Arguments.Count -eq 2 -and $Arguments[1] -cin @('--help','-h')))) { return $false }\n    # The local history listing does not use agent skills. Keep it available\n"]]}}
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CACHE_MARKER = b"Owned offline notes fixture for ordinary Google release reading."


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def seed(root, name):
    config = root / "antigravity/home/menu.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps({"model": "", "effort": "", "mode": "plan", "proxy": "http://127.0.0.1:1",
                      "workspace": name, "screen": "always"}, ensure_ascii=False).encode("utf-8")
    config.write_bytes(raw)
    cache = config.parent / ".gemini/antigravity-cli/cache/CHANGELOG.md"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"# Antigravity CLI release notes\n\n## 1.5.29\n\n- " + CACHE_MARKER + b"\n")
    work = root / "work" / name
    work.mkdir(parents=True)
    (work / "test-project.txt").write_bytes(b"owned project contents\n")
    return config, raw, work


def invoke(win, root, env, args):
    proc = subprocess.run([str(win["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                          cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=75)
    data = proc.stdout + b"\n" + proc.stderr
    check(b"https://accounts.google.com/" not in data, "public notes requested account authorization")
    return proc.returncode, data


def notes(data):
    # Do not publish any of the changelog content in the runner output.
    return CACHE_MARKER in data or bool(re.search(rb"(?mi)^#{1,6}\s*(?:v)?1\.5\.\d+\b", data))


def classify(data):
    lower = data.lower()
    return {"bytes": len(data), "cached_fixture": CACHE_MARKER in data, "version_headings": notes(data),
            "mentions_changelog": b"changelog" in lower, "unreachable": b"unavailable" in lower or
            b"unable to fetch" in lower or b"failed to fetch" in lower, "usage": b"usage" in lower}


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-public-notes-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        old, root, archive, host = base / "原始", base / "候選", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        old_files = stage["stage_tree"](archive, old)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        name = "資料 專案"
        pref, raw, proj = seed(old, name)
        rc, data = invoke(win, old, env, ["changelog"])
        print(f"AGY_NOTES_CONTROL rc={rc} shape={classify(data)}", flush=True)
        check(rc == 0 and notes(data), f"pinned 1.5.29 did not produce locally cached or embedded notes, exit={rc}")
        proj.rename(proj.with_name("已搬移 目錄"))
        rc, data = invoke(win, old, env, ["changelog"])
        check(rc == 2 and not notes(data) and "保存的项目不可用".encode() in data and pref.read_bytes() == raw,
              "baseline did not block the public notes after moving the workspace")
        stage["assert_unchanged"](old, old_files)
        print("AGY_PUBLIC_NOTES baseline=actual_1.5.29_notes_available_before_move_but_blocked_after", flush=True)

        new_pref, new_raw, proj = seed(root, name)
        moved = proj.with_name("已搬移 目錄")
        proj.rename(moved)
        for path, spec in PRODUCTS.items():
            destination = root / path
            payload = destination.read_bytes()
            check(blob(payload) == spec["old"], "wrong public fixture baseline")
            for before, after in spec["edits"]:
                before, after = before.encode(), after.encode()
                check(payload.count(before) == 1, "candidate source anchor differs")
                payload = payload.replace(before, after, 1)
            check(blob(payload) == spec["new"], "wrong candidate source")
            destination.write_bytes(payload)
            files[path] = item(payload)

        # A normal file occupying the directory name is enough to distinguish
        # the maintenance lane from a task that publishes shared skills.
        skills = root / "home/skills"
        held = root / "home/test-held-skills"
        skills.rename(held)
        skills.write_bytes(b"temporary owned fixture; shared skills are not available")
        try:
            rc, data = invoke(win, root, env, ["changelog"])
            print(f"AGY_NOTES_CANDIDATE rc={rc} shape={classify(data)}", flush=True)
            check(rc == 0 and notes(data), f"actual vendor notes unavailable, exit={rc}")
            for flag in ("--help", "-h"):
                rc, data = invoke(win, root, env, ["changelog", flag])
                check(rc == 0 and b"usage" in data.lower() and b"changelog" in data.lower(),
                      f"official changelog help unavailable, flag={flag}, exit={rc}")
            check(skills.read_bytes() == b"temporary owned fixture; shared skills are not available",
                  "release notes touched the ordinary conflicting file")
        finally:
            skills.unlink()
            held.rename(skills)
        home = new_pref.parent
        check(not (home / ".portable-skills.json").exists() and not (home / ".portable-skills.lock").exists(),
              "the candidate published working skills for an information-only action")
        rc, data = invoke(win, root, env, ["--continue"])
        check(rc == 2 and "保存的项目不可用".encode() in data and not notes(data)
              and new_pref.read_bytes() == new_raw and not proj.exists()
              and (moved / "test-project.txt").read_bytes() == b"owned project contents\n"
              and not list(host.iterdir()) and not list(home.rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"),
              "workspace-scoped resume used an unrelated folder or maintenance changed project data")
        print("AGY_PUBLIC_NOTES candidate=actual_offline_notes_and_both_help_forms_no_skills_resume_still_blocked",
              flush=True)
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        for path, spec in PRODUCTS.items():
            print(f"CANDIDATE member={path} git={spec['new']} sha256={files[path]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=GOOGLE_CHANGELOG_NO_PROJECT; pinned native offline notes and help, no account or chat", flush=True)


if __name__ == "__main__":
    main()
