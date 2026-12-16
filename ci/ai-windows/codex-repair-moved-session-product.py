"""Qualify curated, opt-in Codex index commands in a disposable full Windows package."""
from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import runpy
import sqlite3
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve()


def check(ok, why):
    if not ok:
        raise AssertionError(why)


@contextmanager
def simulated_live_launcher_lock(file):
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    dll.CreateFileW.restype = wintypes.HANDLE
    dll.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = dll.CreateFileW(str(file), 0xC0000000, 0, None, 4, 0x80, None)
    check(handle not in (None, ctypes.c_void_p(-1).value), "test could not represent an already-running portable launcher")
    try:
        yield
    finally:
        dll.CloseHandle(handle)


def exercise(parent, source, host, native, resume, api, proof):
    command = native["CMD"]
    env = native["fixture_environment"](host)
    destination = parent / "Moved AI 便攜"
    sentinel = host / "sentinel.txt"
    sentinel.write_bytes(b"outside synthetic file intact")
    with resume["local_responses"](api) as (uri, observed):
        settings = {"OPENAI_API_KEY": api["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                    "CODEX_BASE_URL": uri, "CODEX_MODEL": resume["MODEL"], "CODEX_PROXY_ENABLED": "false",
                    "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                    "CODEX_ENABLE_PLUGINS": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
        payload = "".join(f'$env:{k} = "{v}"\n' for k, v in settings.items()).encode()
        (source / "env.local.ps1").write_bytes(payload)
        (source / "work").mkdir(exist_ok=True)

        def command_at(root, args):
            argv = [str(command), "/d", "/v:off", "/c", "启动AI.bat", "--codex", *args]
            with subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    result = child.communicate(timeout=85)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(command.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   capture_output=True, timeout=8, check=False)
                    raise AssertionError("owned Windows command exceeded its deadline") from None
            return child.returncode, result

        def actual_turn(root, name, args):
            rc, text = command_at(root, ["exec", "--skip-git-repo-check", "--json", "--output-last-message", name + ".txt", *args])
            events = list(resume["timeline"](text))
            ids = [row.get("thread_id") for row in events if row.get("type") == "thread.started"]
            check(rc == 0 and len(ids) == 1 and any(row.get("type") == "turn.completed" for row in events)
                  and observed.qsize() == 1, "native turn did not complete on the expected local fixture")
            result = observed.get_nowait()
            check(result[0], "real narrow repair test did not keep the expected model endpoint")
            return ids[0], result[2]

        seed, _ = actual_turn(source, "initialize-history", [resume["SEED"]])
        other, _ = actual_turn(source, "unelected-history", [resume["SEED"]])
        initial, prior_path = proof["find_threads_db"](source, seed)
        _, other_path = proof["find_threads_db"](source, other)
        with closing(sqlite3.connect(initial, timeout=5)) as db:
            for item, name in ((seed, "原自取名稱甲"), (other, "另一個會話乙")):
                check(db.execute("UPDATE threads SET name=?,is_pinned=1 WHERE id=?", (name, item)).rowcount == 1,
                      "native synthetic name/pin metadata failed to initialize")
            db.commit()
        seed_rel, other_rel = prior_path.relative_to(source), other_path.relative_to(source)
        original_rollout, other_rollout = prior_path.read_bytes(), other_path.read_bytes()
        relative_index = initial.relative_to(source)
        source.rename(destination)
        index = destination / relative_index
        before = proof["hash_file"](index)

        def repair(action, key, success):
            rc, log = command_at(destination, ["--repair-moved-session", action, key])
            tape = log.decode("utf-8", errors="replace")
            fixed = [word for word in ("[CODEX-REPAIR-STOP]", "正在使用", "未改变", "已还原", "已修复", "已变化",
                                     "日志文件", "副本", "安全原子替换", "原索引及备份保留", "source digest", "packaged")
                     if word in tape]
            print(f"REPAIR_SCENARIO action={action} rc={rc} expected_success={success} safe_markers={fixed}", flush=True)
            check((rc == 0) == success and observed.empty(), "maintenance gave an unexpected exit or invoked a model")
            return tape

        with simulated_live_launcher_lock(destination / ".codex-portable.instance.lock"):
            repair("preview", seed, False)
        repair("preview", str(uuid.uuid4()), False)
        log = repair("preview", seed, True)
        plan = re.search(r"修复 ID：([a-f0-9-]{36})", log)
        check(plan is not None and proof["hash_file"](index) == before,
              "preview did not preserve the original or emit its own repair reference")
        backup = destination / "sqlite/resume-repair-backups" / plan[1] / "original.sqlite"
        check(proof["hash_file"](backup) == before, "prepared backup not byte-identical to original")
        repair("apply", plan[1], True)
        repaired = proof["hash_file"](index)
        check(repaired != before, "explicit repair did not change the intended live index")
        repair("undo", plan[1], True)
        check(proof["hash_file"](index) == before, "explicit undo did not restore exact index bytes")
        repair("apply", plan[1], True)
        check(proof["hash_file"](index) == repaired, "repeat explicit apply differs from its qualified copy")

        saved, context = actual_turn(destination, "rescued-history", ["resume", seed, resume["CONTINUE"]])
        check(saved == seed and context == (("user", resume["SEED"]), ("assistant", api["RETURN"]),
                                              ("user", resume["CONTINUE"])), "actual resume did not recover old context")
        again, following = actual_turn(destination, "rescued-again", ["resume", seed, resume["CONTINUE"]])
        check(again == seed and following[:2] == context[:2], "second native resume after repair lost its original context")
        check((destination / seed_rel).read_bytes().startswith(original_rollout) and
              (destination / seed_rel).stat().st_size > len(original_rollout) and
              (destination / other_rel).read_bytes() == other_rollout, "native continuation changed unrelated history")
        with closing(proof["readonly"](index)) as db:
            db.row_factory = sqlite3.Row
            rows = {r["id"]: dict(r) for r in db.execute("SELECT * FROM threads WHERE id IN (?,?)", (seed, other))}
        check(rows[seed]["name"] == "原自取名稱甲" and rows[seed]["is_pinned"] == 1 and
              rows[other]["name"] == "另一個會話乙" and rows[other]["is_pinned"] == 1,
              "repair lost native name or pin metadata")
        changed_native = proof["hash_file"](index)
        check(changed_native != repaired, "native second turn did not advance its index metadata")
        reject = repair("undo", plan[1], False)
        check("已变化" in reject and proof["hash_file"](index) == changed_native
              and proof["hash_file"](backup) == before, "undo overwrote newer index or lost its original snapshot")
        check((destination / "env.local.ps1").read_bytes() == payload, "tool changed portable preferences")
        print("PASS preview and explicit two-phase repair; exact rollback; two genuine resumed turns; protects newer metadata",
              flush=True)
    check(not source.exists() and sentinel.read_bytes() == b"outside synthetic file intact" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "opt-in repair accessed the detached original path or changed fake-host files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    tree = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    api = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    proof = runpy.run_path(str(HERE.with_name("codex-rebase-index-proof.py")))
    with tempfile.TemporaryDirectory(prefix="ai-optional-index-repair-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        source, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        tree["download_baseline"](archive)
        original = tree["stage_tree"](archive, source)
        current = exercise(parent, source, host, native, resume, api, proof)
        tree["assert_unchanged"](current, original)
        print("PASS exact shipped test package files unchanged; expanded to disposable tree only", flush=True)


if __name__ == "__main__":
    main()
