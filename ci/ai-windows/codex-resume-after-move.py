"""Follow a native Windows Codex session after relocating the closed package."""
import os
import sqlite3
from pathlib import Path
import runpy
import subprocess
import tempfile
import tomllib
import uuid

HERE = Path(__file__).resolve()


def check(ok, why):
    if not ok:
        raise AssertionError(why)


def exercise(parent, source, host, native, ordinary_resume, local_api):
    destination = parent / "Relocated 便攜 AI"
    cmd = native["CMD"]
    inherited = native["fixture_environment"](host)
    inherited.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    sentinel = host / "unrelated-fixture.txt"
    sentinel.write_bytes(b"unmodified outside package fixture")
    resume = ordinary_resume
    common = local_api
    with resume["local_responses"](common) as (url, captured):
        env = {
            "OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
            "CODEX_BASE_URL": url, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
            "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
            "CODEX_STARTUP_INTERACTIVE": "false",
        }
        source_preferences = "".join(f'$env:{name} = "{value}"\n' for name, value in env.items()).encode()
        (source / "env.local.ps1").write_bytes(source_preferences)
        (source / "work").mkdir(exist_ok=True)

        def launch(root, filename, prompts, *, allow_failure=False):
            args = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check",
                    "--json", "--output-last-message", filename, *prompts]
            with subprocess.Popen(args, cwd=root, env=inherited, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=8)
                    raise AssertionError("owned native relocation launch timed out") from None
            events = list(resume["timeline"](visible))
            starts = [line.get("thread_id") for line in events if line.get("type") == "thread.started"]
            complete = any(line.get("type") == "turn.completed" for line in events)
            receipt = captured.get_nowait() if captured.qsize() == 1 else None
            print(f"MOVE_RESUME case={filename} rc={child.returncode} one_start={len(starts)==1} "
                  f"turn_complete={complete} one_local_request={receipt is not None}", flush=True)
            check(not native["held"](root / ".codex-portable.instance.lock"), "native launch retained a lock")
            if child.returncode != 0 and allow_failure:
                decoded = visible.decode("utf-8", errors="replace")
                code = [needle for needle in ("No session found", "Session not found", "no rollout path",
                                               "failed to read", "os error 3", "cannot find", "requested thread",
                                               "not found", "thread/resume", "rollout") if needle.lower() in decoded.lower()]
                print(f"MOVE_RESUME refused={filename} fixed_diagnostics={code} completion={complete}", flush=True)
                check(not complete and not receipt, "failed native lookup completed or sent a model request")
                return None, None
            check(child.returncode == 0 and len(starts) == 1 and complete and receipt and receipt[0],
                  "native conversation did not complete in the expected scope")
            check(uuid.UUID(starts[0]).version is not None, "native did not emit a proper conversation ID")
            check((root / "work" / filename).read_text(encoding="utf-8").rstrip("\r\n") == common["RETURN"],
                  "native result was not written in the current package")
            config = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8-sig"))
            check(Path(config["sqlite_home"]) == root / "sqlite",
                  "generated state database location did not follow the current package")
            return starts[0], receipt

        seed, body = launch(source, "seed-before-move.txt", [resume["SEED"]])
        check(body[2] == (("user", resume["SEED"]),), "seed conversation had unrelated context")
        sessions = list((source / "home/sessions").rglob(f"*{seed}.jsonl"))
        check(len(sessions) == 1, "native seed session not stored in the package")
        relative = sessions[0].relative_to(source)
        prior = sessions[0].read_bytes()

        source.rename(destination)
        check((destination / relative).read_bytes() == prior and not source.exists(),
              "ordinary relocation lost its starting conversation")
        def indexed_path():
            for store in sorted((destination / "sqlite").glob("*.sqlite")):
                with sqlite3.connect(store.as_uri() + "?mode=ro", uri=True, timeout=5) as db:
                    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='threads'").fetchone()
                    if not exists:
                        continue
                    row = db.execute("SELECT rollout_path FROM threads WHERE id=?", (seed,)).fetchone()
                    if row:
                        return Path(row[0])
            return None

        index = indexed_path()
        print(f"MOVE_INDEX present={index is not None} refers_old_path={index == source / relative} "
              f"refers_moved_path={index == destination / relative}", flush=True)
        first_two = (("user", resume["SEED"]), ("assistant", common["RETURN"]))
        resumed = first_two + (("user", resume["CONTINUE"]),)
        selected, recovered = launch(destination, "move-explicit.txt", ["resume", seed, resume["CONTINUE"]],
                                     allow_failure=True)
        if selected == seed:
            check(recovered[2] == resumed, "explicit post-move resume did not carry the old conversation")
            print("PASS explicit thread ID retained context with the original state index", flush=True)
        else:
            check(selected is None and (destination / relative).read_bytes() == prior,
                  "failed explicit lookup changed the original conversation or started an unrelated one")
            check(not source.exists(), "failed explicit lookup touched the old package location")
            # There is exactly one conversation before this command. --all is
            # chosen only in this synthetic scope, never enabled automatically.
            all_id, all_body = launch(destination, "move-all.txt", ["resume", "--last", "--all", resume["CONTINUE"]],
                                      allow_failure=True)
            if all_id == seed:
                check(all_body[2] == resumed, "native all-workspace search did not preserve original context")
                print(f"PASS native --last --all finds the moved original in the single-thread fixture; "
                      f"index_now_moved={indexed_path() == destination / relative}", flush=True)
            else:
                check(all_id is None or (all_body and all_body[2] == (("user", resume["CONTINUE"]),)),
                      "broader discovery returned unrelated prior content")
                print("OBSERVED native --last --all did not recover the original from the retained index", flush=True)
                # This is an isolated differential, not a recommendation to
                # remove/mutate a user database. Keep the original bytes.
                untouched_index = parent / "synthetic-original-index"
                (destination / "sqlite").rename(untouched_index)
                recovered_id, new_body = launch(destination, "move-fresh-index.txt", ["resume", seed, resume["CONTINUE"]],
                                                allow_failure=True)
                check(recovered_id == seed and new_body[2] == resumed,
                      "explicit ID still did not recover earlier context with isolated fresh index")
                print(f"PASS fresh isolated index recovers original conversation; "
                      f"native_reindexed_to_current_package={indexed_path() == destination / relative}", flush=True)
        check((destination / relative).read_bytes().startswith(prior)
              and (destination / relative).stat().st_size > len(prior), "successful old-thread continuation was not persisted")
        check(not source.exists() and (destination / "env.local.ps1").read_bytes() == source_preferences,
              "native relocation generated files at the old path or changed portable preferences")
    check(sentinel.read_bytes() == b"unmodified outside package fixture" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "ordinary relocated resume affected external fixture files")
    print("PASS no model service or user history reached; only the disposable package and loopback fixture operated", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-moved-session-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        source, host = parent / "AI Portable", parent / "fake-host"
        source.mkdir()
        host.mkdir()
        native["fixture"](source, host, official=False)
        native["stage_real_codex"](source)
        exercise(parent, source, host, native, resume, common)


if __name__ == "__main__":
    main()
