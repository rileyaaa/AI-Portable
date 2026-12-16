"""Windows proof for local Antigravity history with unavailable menu preferences."""
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "9bf5efc10494711b7eedd627f6ab95a0271d29ff"
EDITS = [["    settings = args == [\"--antigravity-menu\"]\n    try:\n        session = Session(root, home, work)","    settings = args == [\"--antigravity-menu\"]\n    local_history = read_only_history(args)\n    history_notice = \" 本次只查看便携包内的 Google 会话或帮助，不修改设置或账号。\"\n    try:\n        session = Session(root, home, work)"],["        if read_only_cli_info(args):\n            say(str(exc) + \" 本次只查询版本或帮助。\")\n            session = Session(root, home, work, recover=True)","        if local_history or read_only_cli_info(args):\n            say(str(exc) + (history_notice if local_history else \" 本次只查询版本或帮助。\"))\n            session = Session(root, home, work, recover=True)"],["        if read_only_cli_info(args):\n            # Version/help are needed to diagnose a broken launcher profile.\n            # Do not use fallback preferences for auth, account status or tasks.","        if local_history:\n            # Native conversation listings are local and do not use saved proxy\n            # or workspace settings. Keep auth and session resume gated below.\n            say(\"Google 设置无法读取。\" + history_notice)\n        elif read_only_cli_info(args):\n            # Version/help are needed to diagnose a broken launcher profile.\n            # Do not use fallback preferences for auth, account status or tasks."]]
BROKEN = b'{"model":"demo", "proxy":'
VALID = b'{"model":"","effort":"","mode":"","proxy":"","workspace":".","screen":"always"}'
HISTORY = b"No saved conversations found."
NOTICE = "本次只查看便携包内的 Google 会话或帮助".encode()


def check(ok, hint):
    if not ok:
        raise AssertionError(hint)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def invoke(root, env, win, args):
    c = subprocess.run([str(win["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                       cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=65)
    combined = c.stdout + b"\n" + c.stderr
    check(b"https://accounts.google.com/" not in combined, "local-only history attempted authorization")
    return c.returncode, combined


def list_case(root, env, win, phase, args, expected):
    rc, output = invoke(root, env, win, args)
    actual = (HISTORY in output)
    note = NOTICE in output
    check(rc == expected and actual == (expected == 0) and note == (phase.startswith("candidate")),
          f"real native local history case={phase} rc={rc} local_result={actual} notice={note}")
    print(f"AGY_HISTORY_WITHOUT_PREFS case={phase} rc={rc} actual_local_listing={actual} "
          f"clear_notice={note} auth=False", flush=True)


def blocked(root, env, win, args):
    rc, output = invoke(root, env, win, args)
    check(rc == 2 and NOTICE not in output and HISTORY not in output,
          "non-history command borrowed the display-only fallback: " + args[0])


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(REPO / "tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-agy-history-prefs-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host, archive = base / "owned", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = win["fixture_environment"](host)
        for name in ("OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"):
            env.pop(name, None)
        product = root / PRODUCT
        original = product.read_bytes()
        check(blob(original) == OLD, "different source baseline")
        revised = original
        for a, b in EDITS:
            a, b = a.encode(), b.encode()
            check(revised.count(a) == 1, "exact patch anchor shifted")
            revised = revised.replace(a, b, 1)
        prefs = root / "antigravity/home/menu.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_bytes(VALID)
        args = ("conversations","list","--limit","1")
        list_case(root, env, win, "healthy-control", args, 0)
        prefs.write_bytes(BROKEN)
        list_case(root, env, win, "baseline-truncated", args, 2)
        check(prefs.read_bytes() == BROKEN, "baseline unexpectedly repaired damaged prefs")
        product.write_bytes(revised)
        list_case(root, env, win, "candidate-truncated", args, 0)
        blocked(root, env, win, ("login","--status"))
        blocked(root, env, win, ("--continue",))
        check(prefs.read_bytes() == BROKEN, "candidate rewrote truncated preferences")

        prefs.write_bytes(VALID)
        with prefs.open("r+b", buffering=0) as h:
            msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 16)
            try:
                product.write_bytes(original)
                list_case(root, env, win, "baseline-locked", ("conversations","list","--sort=size"), 2)
                product.write_bytes(revised)
                list_case(root, env, win, "candidate-locked", ("conversations","list","--sort=size"), 0)
                blocked(root, env, win, ("--continue",))
            finally:
                h.seek(0)
                msvcrt.locking(h.fileno(), msvcrt.LK_UNLCK, 16)
        check(prefs.read_bytes() == VALID and not list(host.iterdir())
              and not list(prefs.parent.rglob("*oauth-token*")), "local diagnostics modified settings, host or auth")
        files[PRODUCT] = item(revised)
        template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"AGY_LOCAL_HISTORY_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)


if __name__ == "__main__":
    main()
