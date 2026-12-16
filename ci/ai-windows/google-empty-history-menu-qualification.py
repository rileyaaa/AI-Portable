"""An empty genuine Google history list must not ask for a conversation ID."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "f176560a11d9d82d1b8c77bf3cc52ead3d8c32a9a9353fc4ee6ff06b2e449c84"
OLD = "c58552422bdf94aebbe81c0d11a629b4f7ebd001"
NEW = "78a2a6704d94ffbea740f863e30353513059c09b"
NEW_SHA = "dcb8d691ec05cc48ea785cdc87e3aa3d27bbfc52622bf74bfcdd4648d104bd01"
EDIT = json.loads(r'''[["                elif action == \"3\":\n                    if self.native([\"conversations\", \"list\"]) == 0:\n                        # Showing local IDs still helps after a move. Don't","                elif action == \"3\":\n                    # The native list reports an empty profile with exit 0.\n                    # Do not ask the user for an ID when there is none to copy.\n                    if self.known_empty_history():\n                        say(\"本机没有保存的 Google 会话。[AGY-HISTORY-EMPTY]\")\n                        continue\n                    if self.native([\"conversations\", \"list\"]) == 0:\n                        # Showing local IDs still helps after a move. Don't"]]''')[0]


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original history menu differs")
    s = raw.decode("utf-8")
    a, b = EDIT
    check(s.count(a) == 1, "history menu anchor differs")
    data = s.replace(a, b, 1).encode()
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "exact candidate history menu differs")
    return data


def trial(root, env, helpers, *, changed):
    with helpers["Console"](root, env, columns=260, codepage=936) as terminal:
        terminal.need("AI Portable")
        terminal.send("G")
        terminal.need("更多：历史、账号")
        terminal.send("4")
        terminal.need("选择 [1]")
        terminal.send("3")
        if changed:
            terminal.need("[AGY-HISTORY-EMPTY]")
            terminal.need("选择 [1]")
            view = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", terminal.text[terminal.mark:])
            check("要继续的会话 ID".encode() not in view and b"No saved conversations found." not in view,
                  "candidate still asks for an ID or displays duplicate empty notice")
            print("GOOGLE_HISTORY_MENU case=candidate empty_notice=once continue_id_prompt=absent", flush=True)
        else:
            terminal.need("No saved conversations found.")
            terminal.need("要继续的会话 ID")
            print("GOOGLE_HISTORY_MENU case=original native_empty_then_id_prompt=present", flush=True)
            terminal.send("")
            terminal.need("选择 [1]")
        terminal.send("0")
        terminal.need("AI Portable")
        terminal.send("0")
        terminal.finish()
        check(b"https://accounts.google.com/" not in terminal.text and b"[AGY-AUTH-" not in terminal.text,
              "history started Google auth or displayed an account challenge")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-empty-history-menu-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "original portable package differs")
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        prefs = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
        pref.write_bytes(prefs)
        trial(root, env, helpers, changed=False)
        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        trial(root, env, helpers, changed=True)
        check(pref.read_bytes() == prefs and not list(pref.parent.rglob("*oauth-token*")) and not list(host.iterdir()),
              "empty history changed preferences, account state, or unrelated host")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; real Google history in the Windows interactive menu, no login", flush=True)


if __name__ == "__main__":
    main()
