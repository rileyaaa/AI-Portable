"""Compare factory reset against files created by real Git on NTFS."""
import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/portable-reset.py"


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
    return git_object, readonly


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-owned-git-work-clean-", dir=os.environ["RUNNER_TEMP"]) as d:
        owned = Path(d).resolve()
        root, host, archive = owned / "便携", owned / "unrelated", owned / "existing-release.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        check(blob((root / PRODUCT).read_bytes()) == "bda8b2e48f6e1c0ce7f4280f9d533804d0b7ed46", "exact portable reset helper changed")
        tools = driver(stage, owned, "-CleanWork", "-PreservePlugins", "-PreserveSkills")
        env = tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        work = root / "work"
        work.mkdir(exist_ok=True)
        obj, readonly = read_git_artifacts(tools, work / "owned-git", env)
        props = obj.stat().st_file_attributes
        before = obj.read_bytes()
        print(f"WINDOWS_GIT_FIXTURE genuine_ntfs_object=True single_link=True readonly={readonly}", flush=True)
        common = root / "tmp/owned-cache.log"
        common.parent.mkdir(exist_ok=True)
        common.write_bytes(b"safe disposable test cache")
        marker = root / "tmp/keep-user.ps1"
        marker.write_bytes(b"# only a disposable fixture script; kept\n")
        pref = root / "home/auth-browser.json"
        pref.write_bytes(b"{not a token; only a disposable marker}")
        with tools["Console"](root, dict(env, AI_PUBLIC_MIXED_RESET="1"), columns=220, codepage=936) as term:
            term.need("CLEANUP_PREVIEW", timeout=60)
            term.need("owned-git")
            term.need("输入 RESET")
            check(obj.read_bytes() == before and common.is_file(), "preview changed approved fixture")
            term.send("RESET")
            result, _ = term.need_one(("CLEANUP_STOPPED", "CLEANUP_RESET_OK"), timeout=60)
            term.need("FIXTURE_GIT_RESET_EXIT=" + ("2" if result == "CLEANUP_STOPPED" else "0"))
            term.finish()
        if readonly:
            check(result == "CLEANUP_STOPPED" and common.is_file() and obj.read_bytes() == before
                  and obj.stat().st_file_attributes == props, "could not reproduce clean-work refusal on a genuine Git object")
            print("GIT_WORK_RESET=PRODUCT_REFUSAL; true read-only Git object blocks selected work and unrelated cache cleanup before mutation", flush=True)
        else:
            check(result == "CLEANUP_RESET_OK" and not obj.exists() and not common.exists(),
                  "normal repository cleanup did not finish")
            print("GIT_WORK_RESET=NATIVE_GIT_SAFE_NO_CHANGE; runner Git emits ordinary writable objects and selected reset succeeds", flush=True)
        check(marker.read_bytes() == b"# only a disposable fixture script; kept\n"
              and pref.read_bytes() == b"{not a token; only a disposable marker}"
              and not list(host.iterdir()), "reset unexpectedly changed preserved data or host sentinel")
        stage["assert_unchanged"](root, files)
    print("RESULT=GIT_WORK_CLEAN_OBSERVED; no production workspace, network calls, credentials or uploads", flush=True)


if __name__ == "__main__":
    main()
