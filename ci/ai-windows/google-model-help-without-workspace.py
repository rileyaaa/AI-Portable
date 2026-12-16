"""Pinned Google model help must be read-only even when its saved project moved."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
PRODUCTS = {"tool/antigravity/menu.py":{"old":"d3ec910f93981d3dec281b40265977c543290f9f","new":"31000312c80e996bf1d7f3240d02c3f1cf3cc2fb","edits":[["def read_only_history(args):","def read_only_model_help(args):\n    # These exact native help forms need neither a project nor a live account.\n    return tuple(args) in {(\"help\",), (\"help\", \"models\"), (\"models\", \"--help\"), (\"models\", \"-h\")}\n\n\ndef read_only_history(args):"],["                       (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_history(args))","                       (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args)\n                       or read_only_history(args))"],["        if len(args) == 1 and args[0] in HELP_FLAGS:\n            say(str(exc) + \" 本次只查询版本或帮助。\")","        if (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args):\n            say(str(exc) + \" 本次只查询版本或帮助。\")"],["        if len(args) == 1 and args[0] in HELP_FLAGS:\n            # Version/help are needed to diagnose a broken launcher profile.","        if (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args):\n            # Version/help are needed to diagnose a broken launcher profile."]]},"run-antigravity.ps1":{"old":"4da47e592dcd82d3998a4a1f54e04636ce2617a0","new":"c30dc30d1480117da1e9d1f189a31c67467d1104","edits":[["    # The local history listing does not use agent skills. Keep it available\n","    # Exact native model help must work even if shared skills are unavailable.\n    if (($Arguments.Count -eq 1 -and $Arguments[0] -ceq 'help') -or\n        ($Arguments.Count -eq 2 -and (($Arguments[0] -ceq 'help' -and $Arguments[1] -ceq 'models') -or\n         ($Arguments[0] -ceq 'models' -and $Arguments[1] -cin @('--help','-h'))))) { return $false }\n    # The local history listing does not use agent skills. Keep it available\n"]]}}
FORMS = (("help",), ("help", "models"), ("models", "--help"), ("models", "-h"))


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def invoke(command, cwd, env):
    proc = subprocess.run(list(map(str, command)), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=55)
    return proc.returncode, (proc.stdout + proc.stderr)


def has_help(text):
    lower = text.lower()
    return (b"usage" in lower or b"list available models" in lower) and b"models" in lower


def cases(root, env, tools, old=False):
    home = root / "antigravity/home"
    prefs = home / "menu.json"
    prefs.parent.mkdir(parents=True, exist_ok=True)
    raw = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":"moved-test-workspace","screen":"always"}'
    prefs.write_bytes(raw)
    bat = [tools["CMD"], "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"]
    if old:
        rc, output = invoke([*bat, "models", "--help"], root, env)
        check(rc == 2 and not has_help(output) and "保存的项目不可用".encode() in output,
              "old model help did not reproduce the mistaken missing-project failure")
        print("AGY_MODEL_HELP baseline=moved_project refused=True", flush=True)
        return

    for form in FORMS:
        rc, output = invoke([*bat, *form], root, env)
        check(rc == 0 and has_help(output), f"saved project blocked actual model help: {form}, rc={rc}")
    print("AGY_MODEL_HELP candidate=moved_project four_exact_forms=True", flush=True)
    prefs.write_bytes(b'{"model":')
    rc, output = invoke([*bat, "help", "models"], root, env)
    check(rc == 0 and has_help(output) and prefs.read_bytes() == b'{"model":',
          "documented model help did not tolerate unreadable content or rewrote the original")
    check(not (home / ".portable-skills.json").exists() and not (home / ".portable-skills.lock").exists(),
          "a read-only help command wrote package skills state")
    print("AGY_MODEL_HELP candidate=malformed_portable_preferences help=True no_repair_or_skill_sync=True", flush=True)
    prefs.write_bytes(raw)
    for task in (("models",), ("--continue",)):
        rc, output = invoke([*bat, *task], root, env)
        check(rc == 2 and not has_help(output) and "保存的项目不可用".encode() in output,
              f"non-help task borrowed a different working directory: {task}, rc={rc}")
    check(not (root / "work/moved-test-workspace").exists() and not list(home.rglob("*oauth-token*"))
          and not tools["held"](root / ".antigravity.instance.lock"),
          "help/task experiment changed account state, recreated a moved directory, or retained a lock")
    print("AGY_MODEL_HELP candidate=ordinary_models_and_resume_still_refused_no_auth=True", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-model-help-workspace-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        old, root, archive, host = base / "原始", base / "修复", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        stage["stage_tree"](archive, old)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        native_home = base / "native-home"
        native_home.mkdir()
        native_env = tools["fixture_environment"](native_home)
        native_env.pop("OPENAI_API_KEY", None)
        native_env.update(PATH=os.environ["SystemRoot"] + r"\System32",
                          GEMINI_HOME=str(native_home / ".gemini"), AGY_CLI_DISABLE_AUTO_UPDATE="true",
                          AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", NO_COLOR="1", TERM="dumb",
                          HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")
        for form in FORMS:
            rc, text = invoke([root / "cores/antigravity/agy.exe", *form], native_home, native_env)
            check(rc == 0 and has_help(text), f"the pinned Google CLI did not confirm documented help: {form}, rc={rc}")
        print("AGY_MODEL_HELP native=1.5.29 four_exact_forms=True", flush=True)
        cases(old, env, tools, old=True)
        for name, spec in PRODUCTS.items():
            path = root / name
            data = path.read_bytes()
            check(git_blob(data) == spec["old"], "baseline shipped source differs")
            for before, after in spec["edits"]:
                a, b = before.encode(), after.encode()
                check(data.count(a) == 1, "candidate source anchor differs")
                data = data.replace(a, b, 1)
            check(git_blob(data) == spec["new"], "candidate shipped source differs")
            path.write_bytes(data)
            files[name] = item(data)
        cases(root, env, tools)
        check(not list(host.iterdir()) and not list(native_home.rglob("*oauth-token*")), "unexpected outside host write or token")
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        for name, spec in PRODUCTS.items():
            print(f"CANDIDATE member={name} git={spec['new']} sha256={files[name]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=GOOGLE_MODEL_HELP_READ_ONLY; actual Windows Google help, no auth", flush=True)


if __name__ == "__main__":
    main()
