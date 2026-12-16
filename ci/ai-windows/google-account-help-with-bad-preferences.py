"""Read official Google auth help even when the portable settings are unavailable."""
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
OLD = "1b33c38e66323b268ff18bc9bfa8a7e3b4387c63"
NEW = "37d49bbf89dfdce58255ae89272cd3ff1a63de42"
MARKER = "def read_only_history(args):\n"
FUNCTION = "def read_only_cli_info(args):\n    # Exact help forms need neither saved preferences nor a live account.\n    return ((len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args)\n            or tuple(args) in {(\"login\", \"--help\"), (\"login\", \"-h\"),\n                               (\"logout\", \"--help\"), (\"logout\", \"-h\")})\n\n\n"
BEFORE = "if (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args):"
AFTER = "if read_only_cli_info(args):"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
FORMS = (("login", "--help"), ("login", "-h"), ("logout", "--help"), ("logout", "-h"))
VALID = b'{"model":"","effort":"","mode":"plan","proxy":"","workspace":".","screen":"default"}'
BROKEN = b'{"mode":'


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def has_help(output, command):
    body = output.lower()
    return b"usage" in body and command.encode("ascii") in body


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-account-help-on-settings-error-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        settings = root / "antigravity/home/menu.json"
        settings.parent.mkdir(parents=True, exist_ok=True)

        def invoke(args):
            r = subprocess.run([str(win["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                               cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=55)
            data = r.stdout + b"\n" + r.stderr
            check(b"https://accounts.google.com/" not in data, "read-only test entered official authorization")
            return r.returncode, data

        settings.write_bytes(VALID)
        for args in FORMS:
            rc, data = invoke(args)
            check(rc == 0 and has_help(data, args[0]), f"pinned native CLI did not implement exact help: {args}, rc={rc}")
        settings.write_bytes(BROKEN)
        rc, data = invoke(FORMS[0])
        check(rc == 2 and not has_help(data, "login") and "无法读取".encode() in data
              and settings.read_bytes() == BROKEN, "baseline did not demonstrate settings blocking native login help")
        print("AGY_ACCOUNT_HELP before=corrupt_preferences_block_native_signin_help rc=2", flush=True)

        product = root / PRODUCT
        raw = product.read_bytes()
        check(blob(raw) == OLD and raw.count(MARKER.encode()) == 1 and raw.count(BEFORE.encode()) == 2,
              "wrong product baseline or candidate anchor")
        raw = raw.replace(MARKER.encode(), (FUNCTION + MARKER).encode(), 1).replace(BEFORE.encode(), AFTER.encode())
        check(blob(raw) == NEW, "wrong candidate bytes")
        compile(raw, PRODUCT, "exec")
        product.write_bytes(raw)
        files[PRODUCT] = item(raw)
        for args in FORMS:
            rc, data = invoke(args)
            check(rc == 0 and has_help(data, args[0]) and settings.read_bytes() == BROKEN,
                  f"corrupt state blocked native help: {args}, rc={rc}")
        for args in (("login", "--status"), ("logout",), ("login", "--help", "--status")):
            rc, data = invoke(args)
            check(rc == 2 and not has_help(data, args[0]) and "无法读取".encode() in data,
                  f"a non-help action was permitted by the help recovery path: {args}, rc={rc}")
        print("AGY_ACCOUNT_HELP candidate=corrupt_preferences four_exact_forms_pass account_actions_still_blocked", flush=True)

        settings.write_bytes(VALID)
        with settings.open("r+b", buffering=0) as handle:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 16)
            try:
                rc, data = invoke(("logout", "--help"))
                check(rc == 0 and b"[AGY-PREFS-IO]" in data and has_help(data, "logout"),
                      "native read-only account help not reachable while settings are locked")
                rc, data = invoke(("login", "--status"))
                check(rc == 2 and b"[AGY-PREFS-IO]" in data and not has_help(data, "login"),
                      "actual account-status action skipped settings under a read lock")
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 16)
        check(settings.read_bytes() == VALID and not list(host.iterdir())
              and not list(settings.parent.rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"),
              "read-only commands touched persisted state")
        print("AGY_ACCOUNT_HELP candidate=ntfs_read_lock help_pass status_blocked original_bytes_unchanged", flush=True)

        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=GOOGLE_ACCOUNT_HELP_READ_ONLY; pinned Windows Google program help; no account authorization", flush=True)


if __name__ == "__main__":
    main()
