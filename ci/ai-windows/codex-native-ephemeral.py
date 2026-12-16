"""Verify official Windows Codex exec --ephemeral does not displace an ordinary saved task."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import tempfile
import uuid


HERE = Path(__file__).resolve()


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def index_ids(root):
    paths = list((root / "sqlite").glob("state_*.sqlite"))
    check(len(paths) == 1 and paths[0].is_file(), "expected one isolated native state index")
    # Native Windows Codex may leave the initial schema and recent rows in
    # the WAL even after this short command exits. Immutable on the primary
    # file alone intentionally ignored those pages on the first test.
    source = paths[0]
    wal = source.with_name(source.name + "-wal")
    payloads = {source.name: source.read_bytes()}
    if wal.is_file():
        payloads[wal.name] = wal.read_bytes()
    with tempfile.TemporaryDirectory(prefix="test-index-snapshot-", dir=root / "tmp") as scratch:
        copy = Path(scratch) / source.name
        for name, raw in payloads.items():
            (copy.parent / name).write_bytes(raw)
        check(all((source.parent / name).read_bytes() == raw for name, raw in payloads.items()),
              "test-owned index changed while making the offline snapshot")
        with closing(sqlite3.connect(copy)) as db:
            return {row[0] for row in db.execute("SELECT id FROM threads")}


def verify(root, host, native, wire, timeline, cases):
    cmd = native["CMD"]
    env = native["fixture_environment"](host)
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    marker = host / "unrelated.txt"
    marker.write_bytes(b"fixture host sentinel\n")
    settings = root / "env.local.ps1"
    work = root / "work"
    active = root / "home/sessions"
    model = cases["MODEL"]
    seed, transient = cases["SEED"]
    continue_seed = cases["NEXT"][0]

    with cases["local_api"](wire) as (endpoint, receipts):
        config = {"OPENAI_API_KEY": wire["MARKER"], "CODEX_AUTH_MODE": "api",
                  "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint, "CODEX_MODEL": model,
                  "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                  "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{key} = "{value}"\n' for key, value in config.items()).encode()
        settings.write_bytes(payload)

        def run(label, args, expected):
            answer = label + ".txt"
            cmdline = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                       "--skip-git-repo-check", "--json", "--output-last-message", answer, *args]
            with subprocess.Popen(cmdline, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
                try:
                    raw = child.communicate(timeout=65)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError(f"{label}: owned Codex process timed out") from None
            events = list(timeline(raw))
            ids = [event["thread_id"] for event in events if event.get("type") == "thread.started"]
            turns = sum(event.get("type") == "turn.completed" for event in events)
            count = receipts.qsize()
            got = [receipts.get_nowait() for _ in range(count)]
            print(f"EPHEMERAL_FLOW {label} rc={child.returncode} requests={count} starts={len(ids)} completed={turns}",
                  flush=True)
            check(child.returncode == 0 and turns == 1 and len(ids) == 1 and uuid.UUID(ids[0]).version is not None
                  and got == [(True, expected)], f"{label}: native model/history/event lifecycle did not match")
            wire["assert_receipts"](raw, work / answer, want_success=True)
            check(not native["held"](root / ".codex-portable.instance.lock"), "Codex lock retained")
            return ids[0]

        saved = run("normal-seed", [seed], (seed,))
        saved_files = list(active.rglob("*.jsonl"))
        check(len(saved_files) == 1 and saved in saved_files[0].name and index_ids(root) == {saved},
              "ordinary conversation did not create its expected persistent index and transcript")
        prior = saved_files[0].read_bytes()

        short = run("ephemeral-with-explicit-answer", ["--ephemeral", transient], (transient,))
        check(saved != short and list(active.rglob("*.jsonl")) == saved_files
              and saved_files[0].read_bytes() == prior and index_ids(root) == {saved}
              and not list((root / "home/archived_sessions").rglob("*.jsonl")),
              "ephemeral task created a persisted thread or modified the ordinary saved data")
        print("EPHEMERAL_FLOW no new rollout or thread row; saved transcript bytes unchanged; explicit answer requested",
              flush=True)

        resumed = run("last-after-ephemeral", ["resume", "--last", continue_seed], (seed, continue_seed))
        check(resumed == saved and list(active.rglob("*.jsonl")) == saved_files and index_ids(root) == {saved}
              and saved_files[0].read_bytes().startswith(prior),
              "--last did not resume the earlier ordinary thread after the temporary request")

    check(settings.read_bytes() == payload and marker.read_bytes() == b"fixture host sentinel\n"
          and not any(f.is_file() and f != marker for f in host.rglob("*"))
          and not any((root / k).exists() for k in ("home/auth-browser.json", "home/auth-account-json.json",
                                                  "antigravity/home")), "fixture changed settings, unrelated account or host files")
    print("PASS ephemeral finished with explicit output; no new saved rollout or thread index and --last kept ordinary context",
          flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    cases = runpy.run_path(str(HERE.with_name("codex-native-archive.py")))
    with tempfile.TemporaryDirectory(prefix="ai-native-ephemeral-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        scratch = Path(tmp).resolve()
        root, host = scratch / "AI Portable", scratch / "fake-host"
        root.mkdir()
        host.mkdir()
        native["fixture"](root, host, official=False)
        native["stage_real_codex"](root)
        verify(root, host, native, common, timeline, cases)


if __name__ == "__main__":
    main()
