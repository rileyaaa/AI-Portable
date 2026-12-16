"""Official Windows Antigravity local history listing with unrelated skills unavailable."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
PREVIOUS = "2ccf20621a1b1861d35b8a608aa4444789307115"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def launcher_versions():
    # Undo only the marked block, verify the exact previously shipped Git
    # blob, then exercise old and candidate through the identical BAT+core.
    now = subprocess.check_output(["git", "cat-file", "blob", "HEAD:run-antigravity.ps1"], cwd=ROOT, timeout=20)
    start = b"    # The local history listing does not use agent skills."
    end = b"    if ($Arguments.Count -eq 1) {"
    check(now.count(start) == 1 and now.count(end) == 1, "review baseline/candidate mapping changed")
    before = now[:now.index(start)] + now[now.index(end):]
    # Preserve the original published baseline when verifying this historical
    # maintenance regression after G was decoupled from skill synchronization.
    later = b"    # G, the unconfigured chooser, and account/status menu entries do not"
    maintained = b"    # Use the same exact, case-sensitive maintenance forms as the Python adapter."
    if later in before:
        check(before.count(later) == 1 and before.count(maintained) == 1, "launcher menu guard mapping changed")
        before = before[:before.index(later)] + before[before.index(maintained):]
    check(hashlib.sha1(f"blob {len(before)}\0".encode() + before).hexdigest() == PREVIOUS,
          "history baseline is not the original launcher")
    return before, now


def test(root, host, helpers):
    helpers["fixture"](root, host, official=True)
    tools = root / "tool"
    shutil.copyfile(ROOT / "tool/antigravity-skills.py", tools / "antigravity-skills.py")
    yaml = tools / "python/Lib/site-packages/yaml"
    yaml.mkdir(parents=True)
    for path in (ROOT / "tool/python/Lib/site-packages/yaml").glob("*.py"):
        shutil.copyfile(path, yaml / path.name)
    check((yaml / "__init__.py").is_file(), "Actual packaged skill YAML source required")

    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    base = root / "home"
    base.mkdir()
    shared = base / "skills"
    conflict = b"temporary ordinary file fixture occupying the shared skills path"
    shared.write_bytes(conflict)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True)
    config = profile / "menu.json"
    raw = {"model": "retired-model-fixture", "effort": "high", "mode": "plan",
           "proxy": "http://127.0.0.1:1", "workspace": ".", "screen": "always"}
    config.write_text(json.dumps(raw), encoding="utf-8")
    settings = config.read_bytes()
    launcher = root / "run-antigravity.ps1"
    before, candidate = launcher_versions()

    def invoke(*args):
        value = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                               cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        return value.returncode, value.stdout + value.stderr

    try:
        launcher.write_bytes(before)
        rc, visible = invoke("conversations", "list")
        check(rc != 0 and b"Antigravity skill discovery failed" in visible,
              f"previous original did not reproduce the independent skill-path blocker: rc={rc}")
        print("PASS exact previous Windows launcher reproduced: local history command cannot reach the real core "
              "while shared skill path is temporarily occupied", flush=True)
    finally:
        launcher.write_bytes(candidate)

    for label, cmd in (
        ("local empty history", ("conversations", "list")),
        ("local sorted history", ("conversations", "list", "--sort", "age", "--limit=0")),
        ("official history help", ("conversations", "list", "--help")),
    ):
        rc, visible = invoke(*cmd)
        markers = {
            "local_history": bool(re.search(rb"\b(conversations?|sessions?)\b", visible, re.I)),
            "help": b"usage" in visible.lower() or b"--limit" in visible.lower(),
            "login": b"https://accounts.google.com/" in visible or b"[AGY-AUTH" in visible,
            "skill": b"Antigravity skill discovery failed" in visible,
        }
        check(rc == 0 and markers["local_history"] and not markers["login"] and not markers["skill"],
              f"{label}: rc={rc}, classified native output {markers}")
        if "help" in label:
            check(markers["help"], "pinned native usage not shown")
        print(f"PASS real agy Windows BAT: {label} reaches native local command without skills or login", flush=True)

    # The proof never deletes any history. Help for a mutating sibling must
    # not classify that command as covered by this newly narrowed rule.
    rc, visible = invoke("conversations", "clean", "--help")
    check(rc != 0 and b"Antigravity skill discovery failed" in visible,
          f"non-listed command also skipped unrelated rule: rc={rc}")
    check(shared.read_bytes() == conflict and config.read_bytes() == settings and
          not (profile / ".portable-skills.json").exists() and not list(profile.rglob("*oauth-token*")) and
          not list(host.iterdir()), "read-only history check changed preferences, skills, login or inherited host")
    print("PASS skill conflict and existing preferences untouched, no account slot or host state; "
          "clean/compact are not part of the read-only rule", flush=True)

    shared.unlink()  # The proof owns the temporary ordinary file, not user state.
    guide = shared / "history-test/SKILL.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("---\nname: history-test\ndescription: Test-owned ordinary skill\n---\n", encoding="utf-8")
    with helpers["Console"](root, env, columns=110, codepage=936) as term:
        term.need("AI Portable")
        term.send("G")
        term.need("Google 设置")
        term.send("0")
        term.need("AI Portable")
        term.send("0")
        term.finish()
    destination = profile / ".gemini/config/skills/antigravity-history-test/SKILL.md"
    check(not destination.exists(), "viewing G settings synchronizes guides before a task")
    task = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"],
                          cwd=root, env=env, input=b"1\r\n0\r\n", capture_output=True, timeout=60)
    check(task.returncode == 0 and "尚未登录".encode() in task.stdout + task.stderr and destination.is_file(),
          "ordinary session should publish guides and then report actual sign-out")
    check(config.read_bytes() == settings and not list(host.iterdir()),
          "normal settings check modified saved preferences or inherited host")
    print("PASS settings leave guides alone; regular session startup still publishes healthy shared guides", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows required")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="portable-google-history-", dir=os.environ["RUNNER_TEMP"]) as owned:
        stage = Path(owned)
        root, host = stage / "Google 歷史驗收", stage / "not-host-profile"
        root.mkdir()
        host.mkdir()
        test(root, host, helpers)
    check(not stage.exists(), "test-owned files not reclaimed")
    print("PASS Windows history proof reclaimed; nothing distributed or uploaded", flush=True)


if __name__ == "__main__":
    main()

