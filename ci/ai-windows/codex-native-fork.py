"""Original Windows Codex: fork one test-owned conversation without changing the source."""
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


def verify(root, host, helpers, base, common):
    env = helpers["fixture_environment"](host)
    sentinel = host / "unrelated.txt"
    sentinel.write_bytes(b"test-only host data\n")
    env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
    work = root / "work"
    work.mkdir(exist_ok=True)
    settings = root / "env.local.ps1"
    sessions = root / "home/sessions"
    cmd = helpers["CMD"]

    def snapshot():
        return {p: p.read_bytes() for p in sessions.rglob("*.jsonl")}

    with base["local_responses"](common) as (endpoint, requests):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                  "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint,
                  "CODEX_MODEL": base["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false",
                  "CODEX_PROXY_ENABLED": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{key} = "{value}"\n' for key, value in values.items()).encode()
        settings.write_bytes(payload)

        def run(label, args, expected_requests, must_succeed=True):
            command = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex",
                       "exec", "--skip-git-repo-check", "--json", *args]
            with subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
                try:
                    visible = p.communicate(timeout=70)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(p.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError(f"{label} timed out in its owned runner") from None
            events = list(base["timeline"](visible))
            ids = [item["thread_id"] for item in events if item.get("type") == "thread.started"]
            completed = sum(event.get("type") == "turn.completed" for event in events)
            total = requests.qsize()
            matched = total == expected_requests
            records = [requests.get_nowait() for _ in range(total)]
            # Print only stage, return code and counts; captured native text stays in memory.
            print(f"FORK {label} rc={p.returncode} starts={len(ids)} turns={completed} requests={total}", flush=True)
            check((p.returncode == 0) == must_succeed and matched,
                  f"{label}: unexpected exit or number of local model requests")
            check(not helpers["held"](root / ".codex-portable.instance.lock"),
                  f"{label}: Codex instance lock retained")
            if records:
                check(completed == 1 and len(ids) == 1 and records[0][0],
                      f"{label}: not a completed native turn on the configured provider")
            else:
                check(completed == 0, f"{label}: unexpected turn without a local response")
            return ids, records

        seed = base["SEED"]
        new_prompt = base["CONTINUE"]
        assistant = common["RETURN"]
        ids, results = run("seed", [seed], 1)
        source = ids[0]
        check(uuid.UUID(source).version is not None and results[0][2] == (("user", seed),),
              "seed unexpectedly inherited another conversation")
        initial = snapshot()
        check(len(initial) == 1 and source in next(iter(initial)).name, "missing original test-only rollout")

        run("without-prompt", ["fork", source], 0)
        idle = snapshot()
        check(len(idle) == 2 and all(idle.get(p) == raw for p, raw in initial.items()),
              "no-prompt fork failed to save a separate rollout or changed the original")
        idle_logs = set(idle) - set(initial)
        check(len(idle_logs) == 1 and source not in next(iter(idle_logs)).name,
              "idle fork did not have its own recorded identity")
        next_meta = next(base["timeline"](idle[next(iter(idle_logs))]))
        idle_id = next_meta.get("payload", {}).get("id")
        check(next_meta.get("type") == "session_meta" and idle_id != source
              and uuid.UUID(idle_id).version is not None, "invalid idle-fork rollout identity")

        ids, results = run("with-prompt", ["fork", source, new_prompt], 1)
        branch = ids[0]
        check(uuid.UUID(branch).version is not None and branch not in (source, idle_id),
              "prompted fork used an earlier conversation UUID")
        check(results[0][2] == (("user", seed), ("assistant", assistant), ("user", new_prompt)),
              "prompted fork did not pass the source context followed by the new branch prompt")
        branches = snapshot()
        check(len(branches) == 3 and all(branches.get(p) == raw for p, raw in idle.items())
              and branch in next(iter(set(branches) - set(idle))).name,
              "prompted fork failed to save just its branch or modified an earlier rollout")

        ids, _ = run("unknown-source", ["fork", str(uuid.uuid4()), new_prompt], 0, must_succeed=False)
        check(not ids and snapshot() == branches, "an unknown source created or changed a rollout")

    check(settings.read_bytes() == payload and sentinel.read_bytes() == b"test-only host data\n",
          "portable settings or the unrelated fake-host file changed")
    check(not any(p.is_file() and p != sentinel for p in host.rglob("*")) and
          not any((root / name).exists() for name in ("home/auth-browser.json", "home/auth-account-json.json",
                                                     "antigravity/home")),
          "fork touched a fake host or an unrelated account slot")
    print("PASS fork preserved the original bytes, inherited its context, and did not contact a model without a prompt",
          flush=True)
    print("PASS unknown source fails without creating a thread; portable account slots and fake host unchanged", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    base = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-fork-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        scratch = Path(tmp).resolve()
        root, host = scratch / "AI Portable", scratch / "fake-host"
        root.mkdir()
        host.mkdir()
        helpers["fixture"](root, host, official=False)
        helpers["stage_real_codex"](root)
        verify(root, host, helpers, base, common)
    check(not scratch.exists(), "test-owned fixture was not reclaimed")
    print("PASS no candidate package, credentials, transcript or artifact published", flush=True)


if __name__ == "__main__":
    main()
