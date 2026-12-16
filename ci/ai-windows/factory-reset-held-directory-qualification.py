"""An open Windows cache directory must not cause a half-applied portable reset."""
import ctypes as c
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/portable-reset.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "e05e97f4d6023244138456bb03c72588c08a71e084601c50493251e6bfa43a34"
OLD = "1f00fa3e43455249348f7ee51896a24a8bf01c86"
NEW = "bda8b2e48f6e1c0ce7f4280f9d533804d0b7ed46"
DRIVER = "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff"
EDITS = json.loads(r'''[["        directory = kind == \"dir\"\n        inspect = kind == \"verify\"","        directory = kind in (\"dir\", \"preflight-rmdir\")\n        inspect = kind == \"verify\""],["        handle = open_handle(str(path), 0x80 | (0 if directory or inspect else 0x10000),","        delete_access = kind == \"preflight-rmdir\" or not directory and not inspect\n        handle = open_handle(str(path), 0x80 | (0x10000 if delete_access else 0),"],["    for name, source in restore:\n        path = root / name","        # An open directory may allow inspection while refusing deletion.\n        # Check that before clearing any earlier cache file.\n        for name in dirs:\n            try:\n                with parents(root, name, snapshot):\n                    unchanged(root / name, snapshot[name])\n                    with win_handle(root / name, \"preflight-rmdir\", snapshot[name]):\n                        pass\n            except OSError as exc:\n                if getattr(exc, \"winerror\", None) in (5, 32, 33):\n                    raise Stop(\"清理目录被占用或没有删除权限，尚未修改任何文件。\") from None\n                raise\n    for name, source in restore:\n        path = root / name"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original cleanup helper differs")
    for x, y in EDITS:
        before, after = x.encode(), y.encode()
        check(raw.count(before) == 1, "directory preflight injection differs")
        raw = raw.replace(before, after, 1)
    check(blob(raw) == NEW, "candidate cleanup helper differs")
    return raw


def fixture_driver(stage, base):
    raw = stage["public_source"]("ci/ai-windows/public-launchers.py", DRIVER)
    batch = "清理缓存.bat"
    before = f'argv.extend(("{batch}", "-InteractiveMode", "-PreserveWork", "-CleanSkills"))'.encode()
    after = f'argv.extend(("{batch}", "-PreserveWork", "-PreservePlugins", "-PreserveSkills"))'.encode()
    check(raw.count(before) == 1, "disposable driver argument differs")
    raw = raw.replace(before, after, 1)
    check(raw.count(b'        check(rc == 0, f"Launcher exit rc={rc}")\n') == 1,
          "disposable driver exit receipt anchor differs")
    raw = raw.replace(b'        check(rc == 0, f"Launcher exit rc={rc}")\n',
                      b'        os.write(display, f"FIXTURE_RESET_EXIT={rc}\\r\\n".encode("ascii"))\n'
                      b'        check(rc == 2, f"Fixture expected observed reset refusal rc=2, got {rc}")\n', 1)
    driver = base / "test-held-directory-console.py"
    driver.write_bytes(raw)
    return runpy.run_path(str(driver))


@contextmanager
def directory_open_without_delete_share(helpers, path):
    from ctypes import wintypes as w
    k = helpers["k"]
    create = k.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    # Read file-list data, not only attributes: attribute-only opens need not
    # participate in delete sharing on Windows.
    file = create(str(path), 0x80000000, 3, None, 3, 0x02200000, None)
    check(file != w.HANDLE(-1).value, "could not hold normal disposable directory without share-delete")
    try:
        yield
    finally:
        k.CloseHandle(file)


def trial(root, env, tools, blocked, log, kept, content, *, changed):
    check(blocked.is_dir() and not list(blocked.iterdir()), "fixture directory must be empty")
    with directory_open_without_delete_share(tools, blocked):
        with tools["Console"](root, dict(env, AI_PUBLIC_MIXED_RESET="1"), columns=255, codepage=936) as term:
            term.need("CLEANUP_PREVIEW", timeout=65)
            term.need("cache-fixture.log")
            term.need("directory-held-open")
            term.need("输入 RESET")
            check(log.read_bytes() == content and blocked.is_dir(),
                  "preview wrote or deleted the disposable cache")
            # Explicitly authorize only this runner fixture; don't touch real files.
            term.send("RESET")
            outcome, _ = term.need_one(("CLEANUP_STOPPED", "CLEANUP_RESET_OK", "CLEANUP_CANCELLED"), timeout=45)
            check(outcome == "CLEANUP_STOPPED", "unexpected real reset result: " + outcome)
            term.need("FIXTURE_RESET_EXIT=2")
            term.finish()
        check(blocked.is_dir() and all(p.is_file() for p in kept), "reset removed held dir or protected files")
        if changed:
            check(log.read_bytes() == content, "new preflight removed an earlier cache file")
        else:
            check(not log.exists(), "old partial application did not reproduce")
    print(f"RESET_HELD_DIRECTORY candidate={changed} exit=2 "
          f"ordinary_earlier_log_retained={changed} protected_files_retained=True", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-reset-held-dir-", dir=os.environ["RUNNER_TEMP"]) as temp:
        base = Path(temp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        helpers = fixture_driver(stage, base)
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        helper = root / PRODUCT
        old = helper.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "original fixture package differs")
        blocked = root / "tmp/directory-held-open"
        blocked.mkdir(parents=True)
        log = root / "tmp/cache-fixture.log"
        content = b"only synthetic cache contents"
        log.write_bytes(content)
        protected = {root / "tmp/preserve-user.ps1": b"# synthetic fixture script",
                     root / "home/auth-browser.json": b"synthetic inert marker, not a credential"}
        for p, data in protected.items():
            check(not p.exists(), "fixture conflict")
            p.write_bytes(data)
        trial(root, env, helpers, blocked, log, protected, content, changed=False)
        log.write_bytes(content)
        fixed = candidate(old)
        helper.write_bytes(fixed)
        files[PRODUCT] = item(fixed)
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        trial(root, env, helpers, blocked, log, protected, content, changed=True)
        check(all(p.read_bytes() == data for p, data in protected.items()) and not list(host.iterdir()),
              "reset changed protected fixture bytes or unrelated host")
        for name in (".codex-portable.instance.lock", ".antigravity.instance.lock",
                     ".codex-browser.instance.lock"):
            check(not helpers["held"](root / name), "reset left another package lock held")
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(fixed)} sha256={item(fixed)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=WINDOWS_PREFLIGHT_FIX; genuine Windows handles; no user files", flush=True)


if __name__ == "__main__":
    main()
