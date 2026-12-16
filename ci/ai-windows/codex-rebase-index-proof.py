"""Prove a narrow, reversible relocation on a synthetic native Codex index."""
from contextlib import closing
import hashlib
import json
import os
import shutil
from pathlib import Path
import runpy
import sqlite3
import subprocess
import tempfile

HERE = Path(__file__).resolve()


def check(ok, why):
    if not ok:
        raise AssertionError(why)


def readonly(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=4)


def schema_and_rows(db):
    db.execute("PRAGMA query_only = ON")
    schema = tuple(db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"))
    tables = {}
    for kind, name, _, _ in schema:
        if kind != "table":
            continue
        identifier = '"' + name.replace('"', '""') + '"'
        tables[name] = sorted(db.execute("SELECT * FROM " + identifier).fetchall(), key=repr)
    tag = tuple(db.execute("PRAGMA user_version")) + tuple(db.execute("PRAGMA application_id"))
    return (schema, tag), tables


def hash_file(path):
    with path.open("rb") as body:
        return hashlib.file_digest(body, "sha256").hexdigest()


def db_family(file):
    yield file
    for suffix in ("-wal", "-shm", "-journal"):
        item = file.with_name(file.name + suffix)
        if item.is_file():
            yield item


def move_family(file, target):
    target.mkdir()
    saved = {}
    for member in db_family(file):
        saved[member.name] = hash_file(member)
        member.rename(target / member.name)
    return saved


def find_threads_db(package, thread):
    for file in sorted((package / "sqlite").glob("state*.sqlite")):
        with closing(readonly(file)) as db:
            if db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name='threads'").fetchone():
                row = db.execute("SELECT rollout_path FROM threads WHERE id=?", (thread,)).fetchone()
                if row:
                    return file, Path(row[0])
    raise AssertionError("owned native state index not found")


def one_row_copy(original, candidate, session, exact_old, exact_new):
    # Both arguments are ordinary paths in this test's own synthetic tree.
    # Read no historical files beyond the already verified fixture transcripts.
    with closing(readonly(original)) as src, closing(sqlite3.connect(candidate, timeout=4)) as dst:
        before, original_rows = schema_and_rows(src)
        check(dst.execute("PRAGMA query_only").fetchone() == (0,), "candidate connection is not the copy writer")
        # The publisher schema includes timestamp triggers on INSERT and
        # UPDATE OF timestamp fields, not on rollout_path. Keep the actual
        # definitions, and refuse any trigger-originated side-effect during
        # this single-column edit rather than disabling or dropping triggers.
        triggers = [row for row in before[0] if row[0] == "trigger" and row[2] == "threads"]
        print(f"INDEX_PROOF untouched_native_thread_triggers={len(triggers)}", flush=True)
        col = {name: i for i, name, *_ in src.execute("PRAGMA table_info(threads)")}
        check({"id", "rollout_path", "title", "cwd", "archived", "updated_at"} <= set(col),
              "native state schema does not match the qualify-only migration")
        src.backup(dst)
        rowid = col["id"]
        pathcol = col["rollout_path"]
        candidates = [row for row in original_rows["threads"] if row[rowid] == session]
        check(len(candidates) == 1 and candidates[0][pathcol] == str(exact_old),
              "source DB did not hold the independently verified former path")
        def dedicated_update_only(action, first, second, dbname, origin):
            if action in (sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_TRANSACTION):
                return sqlite3.SQLITE_OK if not origin else sqlite3.SQLITE_DENY
            if (action, first, second, dbname, origin) == (sqlite3.SQLITE_UPDATE, "threads", "rollout_path", "main", None):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        dst.set_authorizer(dedicated_update_only)
        try:
            changed = dst.execute("UPDATE threads SET rollout_path=? WHERE id=? AND rollout_path=?",
                                  (str(exact_new), session, str(exact_old))).rowcount
            check(changed == 1, "test migration did not edit exactly one stipulated row")
            dst.commit()
        finally:
            dst.set_authorizer(None)
        check(dst.execute("PRAGMA quick_check").fetchone() == ("ok",), "candidate database integrity check failed")
        after, repaired_rows = schema_and_rows(dst)
        patched = list(candidates[0])
        patched[pathcol] = str(exact_new)
        expected = {**original_rows, "threads": sorted(
            [row for row in original_rows["threads"] if row[rowid] != session] + [tuple(patched)], key=repr)}
        check(after == before and repaired_rows == expected,
              "some metadata, index schema or row other than the one allowed path changed")
        print(f"PASS copied state metadata comparison: tables={len(original_rows)}, threads={len(original_rows['threads'])}, "
              "only the independently verified target rollout_path differs", flush=True)


def prove(parent, source, host, helpers, resume, common):
    destination = parent / "Relocated 便攜 AI"
    cmd = helpers["CMD"]
    env = helpers["fixture_environment"](host)
    work = source / "work"
    work.mkdir(exist_ok=True)
    outside = host / "untouched.txt"
    outside.write_bytes(b"synthetic external file unchanged")
    with resume["local_responses"](common) as (url, captured):
        params = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": url, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        (source / "env.local.ps1").write_bytes("".join(f'$env:{k} = "{v}"\n' for k, v in params.items()).encode())

        def launch(package, name, args):
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check",
                    "--json", "--output-last-message", name + ".txt", *args]
            with subprocess.Popen(argv, cwd=package, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    got = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError("owned native recovery control timed out") from None
            rows = list(resume["timeline"](got))
            ids = [item.get("thread_id") for item in rows if item.get("type") == "thread.started"]
            done = any(item.get("type") == "turn.completed" for item in rows)
            print(f"INDEX_PROOF case={name} rc={child.returncode} starts={len(ids)} native_done={done} "
                  f"one_local_request={captured.qsize()==1}", flush=True)
            check(child.returncode == 0 and len(ids) == 1 and done and captured.qsize() == 1,
                  "native thread control did not finish")
            ticket = captured.get_nowait()
            check(ticket[0] and not helpers["held"](package / ".codex-portable.instance.lock"),
                  "native qualification used another model or left a lock")
            return ids[0], ticket[2]

        one, _ = launch(source, "first", [resume["SEED"]])
        other, _ = launch(source, "second-control", [resume["SEED"]])
        check(one != other, "fixture did not create separate threads")
        index, old_path = find_threads_db(source, one)
        _, other_old = find_threads_db(source, other)
        one_rel, other_rel = old_path.relative_to(source), other_old.relative_to(source)
        check(one_rel.is_relative_to(Path("home/sessions")) and other_rel.is_relative_to(Path("home/sessions")),
              "synthetic indexed paths are not in the expected original package")
        one_bytes = old_path.read_bytes()
        titles = {one: "合成摘要甲", other: "合成摘要乙"}
        names = {one: "用户自取名稱甲", other: "用户自取名稱乙"}
        with closing(sqlite3.connect(index, timeout=4)) as own:
            for ident in (one, other):
                check(own.execute("UPDATE threads SET title=?, name=?, is_pinned=1 WHERE id=?",
                                  (titles[ident], names[ident], ident)).rowcount == 1,
                      "synthetic metadata fixture could not initialize")
            own.commit()

        def records(database):
            with closing(readonly(database)) as db:
                db.row_factory = sqlite3.Row
                return {item["id"]: dict(item) for item in db.execute("SELECT * FROM threads WHERE id IN (?,?)", (one, other))}

        ordinary_id, _ = launch(source, "ordinary-other-resume", ["resume", other, resume["CONTINUE"]])
        check(ordinary_id == other and old_path.read_bytes() == one_bytes,
              "ordinary no-move control did not preserve the separate target thread")
        before_move = records(index)
        ordinary_summary = before_move[other]["title"] != titles[other]
        check(before_move[other]["name"] == names[other] and before_move[other]["is_pinned"] == 1
              and before_move[one]["name"] == names[one] and before_move[one]["title"] == titles[one],
              "same-path control did not preserve chosen names and secondary metadata")
        print(f"INDEX_PROOF ordinary_resume_recomputed_summary={ordinary_summary} ordinary_name_preserved=yes", flush=True)
        other_bytes = other_old.read_bytes()
        index_rel = index.relative_to(source)
        source.rename(destination)
        new_path = destination / one_rel
        check(new_path.read_bytes() == one_bytes and (destination / other_rel).read_bytes() == other_bytes,
              "move changed a fixture transcript")
        item = json.loads(new_path.read_bytes().splitlines()[0])
        check(item["type"] == "session_meta" and item["payload"]["id"] == one,
              "moved rollout does not identify the requested synthetic thread")

        live = destination / index_rel
        original_bytes = {file.name: hash_file(file) for file in db_family(live)}
        verification_image = parent / "read-only-original-image"
        verification_image.mkdir()
        for side in db_family(live):
            shutil.copyfile(side, verification_image / side.name)
        repaired = parent / "verified-copy.sqlite"
        one_row_copy(verification_image / live.name, repaired, one, old_path, new_path)
        check({file.name: hash_file(file) for file in db_family(live)} == original_bytes,
              "inspection or repair changed the unselected original DB family")
        original_location = parent / "verified-original-database"
        kept = move_family(live, original_location)
        check(original_bytes == kept, "backup did not preserve exact original files before activation")
        repaired.rename(live)

        recovered, context = launch(destination, "recover-with-metadata", ["resume", one, resume["CONTINUE"]])
        check(recovered == one and context == (("user", resume["SEED"]), ("assistant", common["RETURN"]),
                                               ("user", resume["CONTINUE"])),
              "native explicit resume did not regain the original turn from the repaired copy")
        check(new_path.read_bytes().startswith(one_bytes) and new_path.stat().st_size > len(one_bytes)
              and (destination / other_rel).read_bytes() == other_bytes,
              "actual resume did not append only to the selected conversation")
        after_resume = records(live)
        selected = after_resume[one]
        repaired_summary = selected["title"] != titles[one]
        same_other = after_resume[other] == before_move[other]

        def local_spelling(raw):
            raw = str(raw)
            if raw.startswith("\\\\?\\"):
                raw = raw[4:]
            return Path(os.path.normcase(os.path.normpath(raw)))

        recorded = local_spelling(selected["rollout_path"])
        if recorded == local_spelling(new_path):
            pointer = "relocated"
        elif recorded == local_spelling(old_path):
            pointer = "former"
        elif recorded.is_relative_to(local_spelling(destination)):
            pointer = "different-location-inside-disposable-package"
        else:
            pointer = "other-spelling"
        print(f"INDEX_PROOF relocated_resume_recomputed_summary={repaired_summary} "
              f"user_name_preserved={selected['name'] == names[one]} pin_preserved={selected['is_pinned'] == 1} "
              f"other_thread_row_unchanged={same_other} target_index_after_resume={pointer}", flush=True)
        check(selected["name"] == names[one] and selected["is_pinned"] == 1 and
              selected["archived"] == before_move[one]["archived"] and
              same_other and ordinary_summary == repaired_summary,
              "relocated resume changed durable user metadata differently from usual native resume")
        if pointer == "relocated":
            again, second_context = launch(destination, "recover-a-second-time", ["resume", one, resume["CONTINUE"]])
            check(again == one and second_context[:2] == (("user", resume["SEED"]), ("assistant", common["RETURN"])),
                  "second native recovery did not keep the original session")
            repeated = records(live)[one]["rollout_path"]
            print(f"OBSERVED second_native_recovery=success target_index_still_relocated="
                  f"{local_spelling(repeated) == local_spelling(new_path)}", flush=True)
        else:
            print("OBSERVED one-turn recovery succeeded but the native writer did not keep the relocated state index; "
                  "no durable repair claimed", flush=True)
        check(all(hash_file(original_location / n) == digest for n, digest in kept.items()),
              "native recovery modified the preserved original physical database family")
        print("PASS identical old context recovered; both titles and unrelated conversation content intact", flush=True)
        current_backup = parent / "synthetic-index-after-recovery"
        move_family(live, current_backup)
        for name, digest in kept.items():
            item = original_location / name
            restored = live.parent / name
            item.rename(restored)
            check(hash_file(restored) == digest, "physical database restoration differs from the initial snapshot")
        check(not source.exists() and not original_location.joinpath(live.name).exists() and
              new_path.read_bytes().startswith(one_bytes), "restoration altered a synthetic transcript or former root")
        print("PASS exact original SQLite files restored in the fixture; recovered turn's JSONL still present", flush=True)
    check(outside.read_bytes() == b"synthetic external file unchanged" and
          not any(file.is_file() and file != outside for file in host.rglob("*")),
          "synthetic index qualification wrote an unrelated external file")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-rebase-proof-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        source, host = parent / "AI Portable", parent / "fake-host"
        source.mkdir()
        host.mkdir()
        helpers["fixture"](source, host, official=False)
        helpers["stage_real_codex"](source)
        prove(parent, source, host, helpers, resume, common)


if __name__ == "__main__":
    main()
