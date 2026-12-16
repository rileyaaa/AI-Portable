"""A read-only resume guard, exercised against the original Windows Codex."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve()


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def exercise(parent, root, host, helpers, resume, common):
    cmd = helpers["CMD"]
    profile = helpers["fixture_environment"](host)
    sentinel = host / "untouched.txt"
    sentinel.write_bytes(b"synthetic external file unchanged")
    destination = parent / "Moved 便攜 AI"
    with resume["local_responses"](common) as (base, calls):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": base, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        contents = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        (root / "env.local.ps1").write_bytes(contents)
        (root / "work").mkdir(exist_ok=True)

        def launch(current, label, args, *, stop=False):
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check", "--json",
                    "--output-last-message", label + ".txt", *args]
            with subprocess.Popen(argv, cwd=current, env=profile, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f",
                                    ],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError("owned Codex candidate did not exit") from None
            streams = list(resume["timeline"](visible))
            ids = [item.get("thread_id") for item in streams if item.get("type") == "thread.started"]
            guard = b"[CODEX-RESUME-CWD]" in visible
            launched = any(row.get("type") == "turn.completed" for row in streams)
            print(f"RESUME_GUARD stage={label} rc={child.returncode} guard={guard} "
                  f"started={len(ids)} model_requests={calls.qsize()} completed={launched}", flush=True)
            check(not helpers["held"](current / ".codex-portable.instance.lock"), "launcher retained its lock")
            if stop:
                check(guard and child.returncode == 2 and not ids and not launched and calls.empty()
                      and not (current / "work" / (label + ".txt")).exists(),
                      "proven relocation did not fail safely before creating a new turn")
                return "", ()
            check(not guard and child.returncode == 0 and len(ids) == 1 and launched and calls.qsize() == 1,
                  "candidate blocked an ordinary native session or failed its valid request")
            check(uuid.UUID(ids[0]).version is not None, "bad conversation ID in native control")
            on_wire = calls.get_nowait()
            check(on_wire[0] and (current / "work" / (label + ".txt")).read_text("utf-8").rstrip()
                  == common["RETURN"], "native loopback response did not complete")
            return ids[0], on_wire[2]

        seed, first = launch(root, "original-first-from-empty-resume", ["resume", "--last", resume["SEED"]])
        continued, context = launch(root, "original-resume", ["resume", "--last", resume["CONTINUE"]])
        check(continued == seed and context == (("user", resume["SEED"]), ("assistant", common["RETURN"]),
                                                ("user", resume["CONTINUE"])),
              "same-folder scoped resume no longer selects the original conversation")
        state_files = {p.relative_to(root): p.read_bytes() for p in (root / "sqlite").glob("*.sqlite*") if p.is_file()}
        session_files = {p.relative_to(root): p.read_bytes() for p in (root / "home/sessions").rglob("*.jsonl")}
        check(state_files and len(session_files) == 1, "native control did not produce real state and rollout files")
        root.rename(destination)
        launch(destination, "moved-refused", ["resume", "--last", resume["CONTINUE"]], stop=True)
        check(len(list((destination / "home/sessions").rglob("*.jsonl"))) == 1 and
              all((destination / rel).read_bytes() == data for rel, data in (state_files | session_files).items()),
              "read-only guard changed the original metadata or transcript")
        launch(destination, "moved-refused-again", ["resume", "--last", resume["CONTINUE"]], stop=True)
        check(all((destination / rel).read_bytes() == data for rel, data in (state_files | session_files).items()),
              "second guard changed original metadata or transcript")
        print("PASS moved-only history fails explicitly on both attempts; existing state and rollout bytes unchanged", flush=True)
        new_id, new_input = launch(destination, "moved-explicit-new", [resume["SEED"]])
        resumed_id, _ = launch(destination, "moved-legitimate-resume", ["resume", "--last", resume["CONTINUE"]])
        check(new_id != seed and resumed_id == new_id and new_input == (("user", resume["SEED"]),),
              "intentionally starting a new conversation did not re-enable normal in-folder resume")
        check(all((destination / rel).read_bytes() == data for rel, data in session_files.items()),
              "new same-folder history unexpectedly wrote the relocated old thread")
        print("PASS new native conversations still allowed and are resumable in the relocated workspace", flush=True)
    check(not root.exists() and sentinel.read_bytes() == b"synthetic external file unchanged" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "candidate used the pre-move directory or modified external files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    public = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-moved-guard-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, baseline = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        public["download_baseline"](baseline)
        stable = public["stage_tree"](baseline, root)
        destination = exercise(parent, root, host, helpers, resume, common)
        public["assert_unchanged"](destination, stable)
        print("PASS exact current packaged bytes unchanged; no user history, real accounts, archive or artifact", flush=True)


if __name__ == "__main__":
    main()
