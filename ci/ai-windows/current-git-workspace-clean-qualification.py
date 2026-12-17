"""Qualify explicit cleaning of immutable Windows Git objects without widening reset."""
import hashlib
import os
import json
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import tempfile
import sys

HERE = Path(__file__).resolve()
PRODUCT = "tool/portable-reset.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
NEW = "48e8a54f209e5ed3769784cbf166be3840819137"
EDITS = json.loads(r'''[["REPARSE = getattr(stat, \"FILE_ATTRIBUTE_REPARSE_POINT\", 0x400)","REPARSE = getattr(stat, \"FILE_ATTRIBUTE_REPARSE_POINT\", 0x400)\nREADONLY = getattr(stat, \"FILE_ATTRIBUTE_READONLY\", 1)\nWORK_GIT_OBJECT = re.compile(r\"work/(?:[^/]+/)*\\.git/objects/\"\n                             r\"(?:[0-9a-f]{2}/(?:[0-9a-f]{38}|[0-9a-f]{62})|\"\n                             r\"pack/pack-(?:[0-9a-f]{40}|[0-9a-f]{64})\\.(?:pack|idx|rev|bitmap|mtimes))\")"],["    snapshot = (directory, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)","    snapshot = (directory, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns,\n                bool(attrs & READONLY))"],["    return len(item) == 7","    return len(item) == 8"],["    def dispose(handle):\n        # FileDispositionInfo: remove exactly the object we checked, not a new path.","    def dispose(handle, *, readonly_git_object=False):\n        if readonly_git_object:\n            # FileDispositionInfoEx on the same approved handle; do not\n            # clear the read-only attribute or traverse a different pathname.\n            flags = W.DWORD(0x01 | 0x10)  # DELETE | IGNORE_READONLY_ATTRIBUTE\n            if not kernel.SetFileInformationByHandle(handle, 21, C.byref(flags), C.sizeof(flags)):\n                raise C.WinError(C.get_last_error())\n            return\n        # FileDispositionInfo: remove exactly the object we checked, not a new path."],["        log_alias = kind == \"legacy-log-alias\"","        log_alias = kind == \"legacy-log-alias\"\n        git_object = kind == \"readonly-git-object\""],["        handle = open_handle(str(path), 0x80 | (0x10000 if delete_access else 0),","        access = 0x80 | (0x10000 if delete_access else 0) | (0x100 if git_object else 0)\n        handle = open_handle(str(path), access,"],["                    or not directory and (fields[10] != 1 or (not inspect and fields[0] & 1))\n                    or old and (not old[2] or file_index(handle, fields) != old[2])","                    or not directory and (fields[10] != 1 or (not (inspect or git_object) and fields[0] & READONLY))\n                    or old and (not old[2] or file_index(handle, fields) != old[2]\n                                or bool(fields[0] & READONLY) != old[6])"],["    snapshot, restore, remove, dirs = approved\n    if os.name == \"nt\":","    snapshot, restore, remove, dirs = approved\n    # Only paths in the confirmed removal plan can qualify. Retained work,\n    # ordinary read-only files, shipped files and credential slots never do.\n    read_only_git = {name for name in remove if snapshot[name][6] and WORK_GIT_OBJECT.fullmatch(name.casefold())}\n\n    def removal_kind(name):\n        if name in read_only_git:\n            return \"readonly-git-object\"\n        return \"legacy-log-alias\" if is_legacy_log_snapshot(snapshot[name]) else \"file\"\n\n    def remove_file(name):\n        with parents(root, name, snapshot):\n            path = root / name\n            unchanged(path, snapshot[name])\n            if os.name == \"nt\":\n                with win_handle(path, removal_kind(name), snapshot[name]) as handle:\n                    dispose(handle, readonly_git_object=name in read_only_git)\n            else:\n                path.unlink()\n\n    if os.name == \"nt\":"],["            else:\n                with parents(root, name, snapshot), win_handle(root / name, \"file\", old):\n                    pass\n        # An open directory","            else:\n                with parents(root, name, snapshot):\n                    unchanged(root / name, old)\n                    with win_handle(root / name, removal_kind(name), old):\n                        pass\n        # An open directory"],["    for name, source in restore:\n        path = root / name","    # If this filesystem cannot handle the extended disposal operation, fail\n    # before touching ordinary temp/logs and package restorations.\n    for name in sorted(read_only_git):\n        remove_file(name)\n    for name, source in restore:\n        path = root / name"],["    for name in remove:\n        with parents(root, name, snapshot):\n            path = root / name\n            unchanged(path, snapshot[name])\n            if os.name == \"nt\":\n                old = snapshot[name]\n                kind = \"legacy-log-alias\" if is_legacy_log_snapshot(old) else \"file\"\n                with win_handle(path, kind, old) as handle:\n                    dispose(handle)\n            else:\n                path.unlink()\n    for name in dirs:","    for name in remove:\n        if name not in read_only_git:\n            remove_file(name)\n    for name in dirs:"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def driver(stage, base, *switches):
    data = stage["public_source"]("ci/ai-windows/public-launchers.py", "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff")
    before = 'argv.extend(("清理缓存.bat", "-InteractiveMode", "-PreserveWork", "-CleanSkills"))'.encode()
    after = ("argv.extend(" + repr(("清理缓存.bat", *switches)) + ")").encode()
    status = b'        check(rc == 0, f"Launcher exit rc={rc}")\n'
    check(data.count(before) == data.count(status) == 1, "owned reset driver changed")
    data = data.replace(before, after, 1).replace(status,
            b'        os.write(display, f"FIXTURE_GIT_RESET_EXIT={rc}\\r\\n".encode("ascii"))\n'
            b'        check(rc in (0, 2), "unexpected reset status")\n', 1)
    path = base / ("driver-" + switches[0] + ".py")
    path.write_bytes(data)
    return runpy.run_path(str(path))


def read_git_artifacts(tools, repo, env):
    # Git is a runner fixture generator only. The portable product never
    # invokes a system Git or imports its configuration.
    exe = shutil.which("git.exe")
    check(exe is not None and Path(exe).resolve().is_file(), "Windows runner Git prerequisite not present")
    git_env = dict(env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")

    def run(*args, supplied=None):
        r = subprocess.run([exe, *args], cwd=repo, env=git_env, input=supplied, capture_output=True, timeout=25)
        check(r.returncode == 0, "failed to create owned Git fixture")
        return r.stdout.strip()

    repo.mkdir()
    run("init", "--object-format=sha1", "--initial-branch=main", "--quiet")
    ident = run("hash-object", "-w", "--stdin", supplied=b"synthetic repo artifact; no upstream\n").decode("ascii")
    check(re.fullmatch("[0-9a-f]{40}", ident), "fixture did not create a SHA-1 Git object")
    git_object = repo / ".git/objects" / ident[:2] / ident[2:]
    check(git_object.is_file() and git_object.stat().st_nlink == 1, "expected one ordinary loose Git object")
    readonly = bool(git_object.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
    check(readonly, "genuine Windows Git no longer produces a read-only loose object")
    pack_dir = repo / ".git/objects/pack"
    pack_hash = run("pack-objects", str(pack_dir / "pack"), supplied=(ident + "\n").encode()).decode("ascii")
    check(re.fullmatch("[0-9a-f]{40}", pack_hash), "fixture did not create a SHA-1 pack")
    packed = tuple(pack_dir / f"pack-{pack_hash}.{suffix}" for suffix in ("pack", "idx"))
    check(all(p.is_file() and p.stat().st_nlink == 1 for p in packed), "expected two ordinary pack files")
    return (git_object, *packed)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def verify_reset(root, env, tools, expected, *, label, before, after):
    with tools["Console"](root, dict(env, AI_PUBLIC_MIXED_RESET="1"), columns=220, codepage=936) as term:
        term.need("CLEANUP_PREVIEW", timeout=60)
        term.need("输入 RESET")
        before()
        term.send("RESET")
        result, _ = term.need_one(("CLEANUP_STOPPED", "CLEANUP_RESET_OK"), timeout=60)
        check(result == expected, f"reset terminal outcome mismatch in {label}: {result}")
        term.need("FIXTURE_GIT_RESET_EXIT=" + ("2" if expected == "CLEANUP_STOPPED" else "0"))
        term.finish()
    after()
    print(f"WINDOWS_GIT_RESET case={label} outcome={result}", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-git-work-clean-fix-", dir=os.environ["RUNNER_TEMP"]) as d:
        owned = Path(d).resolve()
        root, host, archive = owned / "便携", owned / "unrelated", owned / "existing-release.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        raw = product.read_bytes()
        check(owner() == "51cfdba5221a7206998ed1ded362e6f10e4f6559b4bb4bba3b183e00707e4fda" and blob(raw) == "bda8b2e48f6e1c0ce7f4280f9d533804d0b7ed46", "exact portable reset helper changed")
        for a, b in EDITS:
            a, b = a.encode(), b.encode()
            check(raw.count(a) == 1, "exact changed reset logic differs")
            raw = raw.replace(a, b, 1)
        check(blob(raw) == NEW, "ready-to-verify reset product differs")
        product.write_bytes(raw)
        files[PRODUCT] = item(raw)
        rendered = pack["render_cleaner"]({n:v for n,v in files.items() if n != CLEANER},
                                          lambda n:template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)

        unit_root = owned / "units"
        (unit_root / "tool").mkdir(parents=True)
        (unit_root / "tests").mkdir()
        (unit_root / "tool/portable-reset.py").write_bytes(raw)
        shutil.copyfile(HERE.parents[2] / "tool/package-release.py", unit_root / "tool/package-release.py")
        shutil.copyfile(HERE.parents[2] / CLEANER, unit_root / CLEANER)
        shutil.copyfile(HERE.parents[2] / "tests/test_portable_reset.py", unit_root / "tests/test_portable_reset.py")
        # This is the actual newly rendered reset logic, not production data.
        unittest = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                   str(unit_root / "tests/test_portable_reset.py")],
                                  cwd=unit_root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        check(unittest.returncode == 0, f"disposable reset unit regression failed\n{unittest.stdout.decode('utf-8','replace')[-3500:]}")
        unit_result = re.search(rb"Ran (\d+) tests?", unittest.stdout)
        check(unit_result is not None, "missing reset unit receipt")
        print(f"WINDOWS_GIT_RESET_UNITS count={unit_result[1].decode()} result=OK", flush=True)
        cleaner = driver(stage, owned, "-CleanWork", "-PreservePlugins", "-PreserveSkills")
        keeper = driver(stage, owned, "-PreserveWork", "-PreservePlugins", "-PreserveSkills")
        env = cleaner["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        work = root / "work"
        work.mkdir(exist_ok=True)
        objects = read_git_artifacts(cleaner, work / "owned-git", env)
        observed = {obj:(obj.stat().st_file_attributes,obj.read_bytes()) for obj in objects}
        print(f"WINDOWS_GIT_RESET native_artifacts={len(objects)} readonly_count="
              f"{sum(bool(a & stat.FILE_ATTRIBUTE_READONLY) for a,_ in observed.values())}",flush=True)
        common = root / "tmp/owned-cache.log"
        common.parent.mkdir(exist_ok=True)
        common.write_bytes(b"safe disposable test cache")
        marker = root / "tmp/keep-user.ps1"
        pref = root / "home/auth-browser.json"
        marker_body, pref_body = b"# owned disposable script\n", b"{not a real authentication file}"
        marker.write_bytes(marker_body)
        pref.write_bytes(pref_body)

        def same_objects():
            check(all(p.is_file() and (p.stat().st_file_attributes,p.read_bytes()) == pair
                      for p,pair in observed.items()), "Git artifact bytes or attribute changed")
        def preserve_ro():
            same_objects()
            check(not common.exists(), "ordinary cache was not cleared when work was retained")
        def unchanged():
            same_objects()
            check(common.is_file() and common.read_bytes() == b"safe disposable test cache",
                  "preview/refused removal unexpectedly changed cache")
        def ready():
            check(all(not p.exists() for p in objects) and not (work / "owned-git").exists()
                  and not common.exists(), "explicit reset left Git objects, repository, or old logs")

        verify_reset(root,env,keeper,"CLEANUP_RESET_OK",label="keep_workspace",before=unchanged,after=preserve_ro)
        common.write_bytes(b"safe disposable test cache")
        other = work / "user-readonly.txt"
        other.write_bytes(b"this fixture is not Git metadata")
        os.chmod(other, stat.S_IREAD)
        verify_reset(root,env,cleaner,"CLEANUP_STOPPED",label="non_git_readonly_still_refuses",
                     before=unchanged,after=unchanged)
        check(other.read_bytes() == b"this fixture is not Git metadata" and other.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY,
              "ordinary read-only file protection was widened")
        os.chmod(other, stat.S_IWRITE)
        other.unlink()  # Only the test-owned negative control is removed here.
        verify_reset(root,env,cleaner,"CLEANUP_RESET_OK",label="explicit_git_restore",before=unchanged,after=ready)

        check(marker.read_bytes() == marker_body and pref.read_bytes() == pref_body and not list(host.iterdir()),
              "reset unexpectedly changed preserved data or host sentinel")
        check(all(not cleaner["held"](root / p) for p in (".codex-portable.instance.lock",
                     ".antigravity.instance.lock", ".codex-browser.instance.lock")), "cleanup lock remained held")
        stage["assert_unchanged"](root, files)
        tree = hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        print(f"GIT_RESET_CANDIDATE git={blob(raw)} sha={item(raw)['sha256']} owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=GIT_WORK_RESET_FIXED; actual selected Windows reset only, no real user data or uploads", flush=True)


if __name__ == "__main__":
    main()
