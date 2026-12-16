"""Verify original Codex Windows exec resume resolves local Chinese session titles exactly."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import tempfile
import uuid


HERE = Path(__file__).resolve()
TITLES = ("資料整理 甲版", "資料整理 甲版二")
MISS = "資料整理 甲"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def verify(root, host, native, wire, timeline, cases):
    cmd = native["CMD"]
    env = native["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    sentinel = host / "unrelated.txt"
    sentinel.write_bytes(b"owned fixture-only host state\n")
    work = root / "work"
    settings = root / "env.local.ps1"
    active = root / "home/sessions"

    with cases["local_api"](wire) as (endpoint, receipts):
        opts = {"OPENAI_API_KEY": wire["MARKER"], "CODEX_AUTH_MODE": "api",
                "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint, "CODEX_MODEL": cases["MODEL"],
                "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false",
                "CODEX_PROXY_ENABLED": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{key} = "{value}"\n' for key, value in opts.items()).encode()
        settings.write_bytes(payload)

        def invoke(label, args):
            answer = label + ".txt"
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check",
                    "--json", "--output-last-message", answer, *args]
            with subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=70)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=8)
                    raise AssertionError(f"{label}: isolated process timeout") from None
            events = list(timeline(visible))
            ids = [event["thread_id"] for event in events if event.get("type") == "thread.started"]
            turns = sum(event.get("type") == "turn.completed" for event in events)
            num = receipts.qsize()
            calls = [receipts.get_nowait() for _ in range(num)]
            result = work / answer
            print(f"RESUME_TITLE {label} rc={child.returncode} requests={num} starts={len(ids)} turns={turns} "
                  f"has_answer={result.is_file() and result.stat().st_size > 0}", flush=True)
            check(not native["held"](root / ".codex-portable.instance.lock"), "portable lock retained")
            return child.returncode, visible, ids, turns, calls, result

        def success(label, args, context):
            rc, visible, ids, turns, calls, result = invoke(label, args)
            check(rc == 0 and len(ids) == 1 and turns == 1 and calls == [(True, context)]
                  and uuid.UUID(ids[0]).version is not None, f"{label}: incorrect native conversation or model receipt")
            wire["assert_receipts"](visible, result, want_success=True)
            return ids[0]

        first, second = cases["SEED"]
        follow, typo_prompt = cases["NEXT"]
        alpha = success("seed-first", [first], (first,))
        beta = success("seed-second", [second], (second,))
        check(alpha != beta, "test seeds unexpectedly share one UUID")
        state = list((root / "sqlite").glob("state_*.sqlite"))
        check(len(state) == 1 and state[0].is_file(), "expected one synthetic state index")
        with closing(sqlite3.connect(state[0], timeout=5)) as db, db:
            for title, thread in zip(TITLES, (alpha, beta)):
                check(db.execute("UPDATE threads SET name=? WHERE id=?", (title, thread)).rowcount == 1,
                      "could not prepare the exact display title on the owned test row")

        got = success("known-chinese-title", ["resume", TITLES[0], follow], (first, follow))
        check(got == alpha and len(list(active.rglob("*.jsonl"))) == 2, "named resume used its sibling or created a third thread")
        baseline = {item: item.read_bytes() for item in active.rglob("*.jsonl")}
        def reject(label, title):
            rc, raw, ids, turns, calls, result = invoke(label, ["resume", title, typo_prompt])
            current = {item: item.read_bytes() for item in active.rglob("*.jsonl")}
            print(f"RESUME_TITLE {label}_created_native_thread={bool(set(current) - set(baseline))}", flush=True)
            check(rc == 2 and b"[CODEX-RESUME-TITLE]" in raw and not ids and not turns and not calls and current == baseline
                  and not result.exists(), f"{label}: unsafe implicit task was not stopped before the client")

        reject("partial-name-typo", MISS)
        with closing(sqlite3.connect(state[0], timeout=5)) as db, db:
            check(db.execute("UPDATE threads SET name=? WHERE id=?", (TITLES[0], beta)).rowcount == 1,
                  "could not prepare an ambiguous display title in the synthetic case")
        reject("duplicate-title", TITLES[0])
        restored = success("explicit-uuid-amid-duplicate-titles", ["resume", beta, typo_prompt], (second, typo_prompt))
        check(restored == beta and len(list(active.rglob("*.jsonl"))) == 2,
              "direct UUID handling was affected by duplicate titles")

    check(settings.read_bytes() == payload and sentinel.read_bytes() == b"owned fixture-only host state\n"
          and not any(f.is_file() and f != sentinel for f in host.rglob("*"))
          and not any((root / k).exists() for k in ("home/auth-browser.json", "home/auth-account-json.json", "antigravity/home")),
          "named resume affected settings, other accounts or host files")
    print("PASS known titles route to their UUIDs; missing and ambiguous titles submit nothing; explicit UUID still works", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    cases = runpy.run_path(str(HERE.with_name("codex-native-archive.py")))
    with tempfile.TemporaryDirectory(prefix="ai-native-named-resume-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        scratch = Path(tmp).resolve()
        root, host = scratch / "AI Portable", scratch / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        resolver = "tool/codex-resolve-resume-title.py"
        shutil.copyfile(HERE.parents[2] / resolver, root / resolver)
        verify(root, host, native, wire, timeline, cases)


if __name__ == "__main__":
    main()
