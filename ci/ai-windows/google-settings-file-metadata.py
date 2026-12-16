"""Observe ordinary Windows settings-file metadata and verify the exact portable fix."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
OLD = "71d536e46735377c25f564923e821d6d08df5fd4"
NEW = "ab533955d59543502690d9e7a03707353aaf96e9"
BEFORE = "    def stamp(info):\n        return (info.st_dev, info.st_ino, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)\n\n    try:\n        before = path.lstat()\n        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > DISPLAY_SETTINGS_LIMIT:\n            raise PortableError(\"--settings 须使用不超过 16 KiB 的普通 JSON 文件。\")\n        with path.open(\"rb\") as source:\n            if stamp(os.fstat(source.fileno())) != stamp(before):\n                raise PortableError(\"--settings 文件已变更，请重新选择。\")\n            data = source.read(DISPLAY_SETTINGS_LIMIT + 1)\n            if len(data) > DISPLAY_SETTINGS_LIMIT or stamp(os.fstat(source.fileno())) != stamp(before):\n                raise PortableError(\"--settings 文件已变更或过大。\")\n"
AFTER = "    def identity(info):\n        return (info.st_dev, info.st_ino, info.st_nlink, info.st_size, info.st_mtime_ns)\n\n    def revision(info):\n        return (identity(info), info.st_ctime_ns)\n\n    try:\n        before = path.lstat()\n        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > DISPLAY_SETTINGS_LIMIT:\n            raise PortableError(\"--settings 须使用不超过 16 KiB 的普通 JSON 文件。\")\n        with path.open(\"rb\") as source:\n            opened = os.fstat(source.fileno())\n            # Windows path and descriptor stats can assign different meanings\n            # to st_ctime. Compare that timestamp only within the same API.\n            if not stat.S_ISREG(opened.st_mode) or identity(opened) != identity(before):\n                raise PortableError(\"--settings 文件已变更，请重新选择。\")\n            data = source.read(DISPLAY_SETTINGS_LIMIT + 1)\n            if (len(data) > DISPLAY_SETTINGS_LIMIT or revision(os.fstat(source.fileno())) != revision(opened)\n                    or revision(path.lstat()) != revision(before)):\n                raise PortableError(\"--settings 文件已变更或过大。\")\n"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
SETTINGS_NAME = "presentation-test.json"
SETTINGS = b'\xef\xbb\xbf { "colorScheme":"tokyo night", "showTips":false }\r\n'
APPROVED = {"colorScheme": "tokyo night", "showTips": False}
FIELDS = ("st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")


def check(ok, text):
    if not ok:
        raise AssertionError(text)


def item(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def probe(root, label):
    api = runpy.run_path(str(root / PRODUCT))
    settings = root / "work" / SETTINGS_NAME
    named = settings.lstat()
    with settings.open("rb") as stream:
        opened = os.fstat(stream.fileno())
    different = ",".join(x for x in FIELDS if getattr(named, x) != getattr(opened, x)) or "-"
    try:
        approved = api["display_settings_file"](settings)
        check(json.loads(approved) == APPROVED, "settings changed during a harmless snapshot")
        code = "SNAPSHOT"
    except api["PortableError"] as exc:
        check("文件已变更" in str(exc), "unexpected error category for a valid ordinary user file")
        code = "FALSE_CHANGED"
    print(f"AGY_SETTINGS_METADATA {label} python={sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} "
          f"unequal={different} status={code}", flush=True)


def metadata(exe, root, case, env):
    r = subprocess.run([str(exe), "-I", "-B", "-X", "utf8", str(HERE), "--probe", str(root), case],
                       cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=35)
    values = [x for x in r.stdout.decode("utf-8", "replace").splitlines() if x.startswith("AGY_SETTINGS_METADATA ")]
    check(r.returncode == 0 and len(values) == 1, f"settings metadata probe stopped: {case}, rc={r.returncode}")
    print(values[0], flush=True)
    return values[0]


def bat(root, win, env, args):
    r = subprocess.run([str(win["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args, "--version"],
                       cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=65)
    data = r.stdout + b"\n" + r.stderr
    check(b"https://accounts.google.com/" not in data, "an information-only command started authorization")
    return r.returncode, data


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-ordinary-settings-file-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        work = root / "work"
        work.mkdir(exist_ok=True)
        saved = work / SETTINGS_NAME
        saved.write_bytes(SETTINGS)
        time.sleep(.08)
        now = time.time_ns()
        os.utime(saved, ns=(now, now - 45_000_000_000))  # ordinary editor-preserved timestamp
        original_lstat = saved.lstat()
        python = root / "tool/python/python.exe"
        before_runner = metadata(sys.executable, root, "before-runner", env)
        before_bundled = metadata(python, root, "before-portable", env)
        check(any("unequal=st_ctime_ns status=FALSE_CHANGED" in line for line in (before_runner, before_bundled)),
              "ordinary-file false rejection was not reproduced on either Python")
        rc, output = bat(root, win, env, ["--settings", SETTINGS_NAME])
        if "status=FALSE_CHANGED" in before_bundled:
            check(rc == 2 and "文件已变更".encode("utf-8") in output, "BAT does not reproduce the package Python result")
        else:
            check(rc == 0 and b"1.5.29" in output, "BAT baseline differs from the package Python")
        print(f"AGY_SETTINGS_FILE_BAT before_rc={rc} ordinary_file=True", flush=True)

        product = root / PRODUCT
        data = product.read_bytes()
        check(blob(data) == OLD and data.count(BEFORE.encode()) == 1, "wrong product baseline or source anchor")
        data = data.replace(BEFORE.encode(), AFTER.encode(), 1)
        check(blob(data) == NEW, "wrong candidate bytes")
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        for label, exe in (("after-runner", sys.executable), ("after-portable", python)):
            check(metadata(exe, root, label, env).endswith("status=SNAPSHOT"), "valid file not accepted")
        for args in (["--settings", SETTINGS_NAME], ["--settings=" + SETTINGS_NAME]):
            rc, output = bat(root, win, env, args)
            check(rc == 0 and b"1.5.29" in output, "exact portable Windows invocation did not return native version")
        check(saved.read_bytes() == SETTINGS and saved.lstat().st_mtime_ns == original_lstat.st_mtime_ns,
              "override rewrote the project file or its write timestamp")
        # A benign but unsupported field remains a validation error before native startup.
        saved.write_text('{"colorScheme":"dark","unsupported":true}', encoding="utf-8")
        rc, output = bat(root, win, env, ["--settings", SETTINGS_NAME])
        check(rc == 2 and "仅支持当前版本的界面显示选项".encode() in output and b"1.5.29" not in output,
              "the accepted ordinary path loosened display-only validation")
        check(not list(host.iterdir()) and not list((root / "antigravity/home").rglob("*oauth-token*"))
              and not win["held"](root / ".antigravity.instance.lock"), "unexpected host write, account state or lock")
        print("AGY_SETTINGS_FILE_BAT after=split_and_equals_pass native_version=1.5.29 display_whitelist=unchanged", flush=True)
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=AGY_ORDINARY_SETTINGS_FILE; pinned Windows executable info path only; no authorization or UI", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--probe":
        probe(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
