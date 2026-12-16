"""Distinguish a real Codex sharing conflict from an invalid lock on Windows."""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as wt
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
LOCK = ".codex-portable.instance.lock"
PRODUCTS = {"run-ai.ps1":{"old":"58309116ce749103b1f9eaee994474b691f4547a","new":"f5796bb520507b536d34da0c9308b333bcb0fc57","edits":[["$adapter = Join-Path $PSScriptRoot \"run-$provider.ps1\"","$PortableAISharedPicker = $picker -and $provider -eq 'codex'\n$adapter = Join-Path $PSScriptRoot \"run-$provider.ps1\""]]},"run-codex.ps1":{"old":"3f330b259865f675f0c04e0eab6288c756e59292","new":"98b18efa5f55b86b9282763203f7f5873dffcd4c","edits":[["$ErrorActionPreference = \"Stop\"\r\nRemove-Item Env:CODEX_PORTABLE_MAINTENANCE_LAUNCHER -ErrorAction SilentlyContinue","$ErrorActionPreference = \"Stop\"\r\n# Read the picker's caller-local flag, never a user or provider environment value.\r\n$CodexPickerInvocation = ($args.Count -eq 0 -and $PortableAISharedPicker -eq $true)\r\nRemove-Item Env:CODEX_PORTABLE_MAINTENANCE_LAUNCHER -ErrorAction SilentlyContinue"],["$PortableInstanceMutex = $null\r\n$PortableInstanceMutexHeld = $false\r\n$PortableInstanceFileLock = $null\r\ntry {\r\n$PortableInstanceMutex = New-Object","function Stop-CodexPackageBusy {\r\n    Write-Host 'Codex 已在另一个窗口运行，或便携包正在维护。请等它退出后再试。[CODEX-BUSY]' -ForegroundColor Yellow\r\n    if ($CodexPickerInvocation) { exit 80 }\r\n    exit 2\r\n}\r\n$PortableInstanceMutex = $null\r\n$PortableInstanceMutexHeld = $false\r\n$PortableInstanceFileLock = $null\r\ntry {\r\n$PortableInstanceMutex = New-Object"],["    Write-Host \"这个 Codex Portable 目录已有一个实例正在运行。为避免登录凭证和配置互相覆盖，本次启动已取消。\" -ForegroundColor Red\r\n    exit 2","    Stop-CodexPackageBusy"],["} catch {\r\n    if ($PortableInstanceMutexHeld) {\r\n        try { $PortableInstanceMutex.ReleaseMutex() } catch {}\r\n        $PortableInstanceMutexHeld = $false\r\n    }\r\n    if ($null -ne $PortableInstanceMutex) { $PortableInstanceMutex.Dispose() }\r\n    Write-Host \"这个 Codex Portable 目录已被另一个实例占用，或无法安全创建包级锁文件。本次启动已取消。\" -ForegroundColor Red\r\n    exit 2\r\n}","} catch {\r\n    $lockCause = $_.Exception\r\n    while ($lockCause.InnerException) { $lockCause = $lockCause.InnerException }\r\n    if ($PortableInstanceMutexHeld) {\r\n        try { $PortableInstanceMutex.ReleaseMutex() } catch {}\r\n        $PortableInstanceMutexHeld = $false\r\n    }\r\n    if ($null -ne $PortableInstanceMutex) { $PortableInstanceMutex.Dispose() }\r\n    if ($lockCause -is [IO.IOException] -and (($lockCause.HResult -band 0xffff) -in @(32,33))) {\r\n        Stop-CodexPackageBusy\r\n    }\r\n    Write-Host '无法打开 Codex 的便携状态锁，请检查目录写入权限。[CODEX-LOCK-OPEN]' -ForegroundColor Red\r\n    exit 2\r\n}"]]}}


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


@contextmanager
def owned_lock(path):
    k = c.WinDLL("kernel32", use_last_error=True)
    create = k.CreateFileW
    create.argtypes = (wt.LPCWSTR, wt.DWORD, wt.DWORD, c.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE)
    create.restype = wt.HANDLE
    k.CloseHandle.argtypes = (wt.HANDLE,)
    h = create(str(path), 0x80000000, 0, None, 4, 0, None)
    check(h != wt.HANDLE(-1).value, "unable to take the owned NTFS lock")
    try:
        yield
    finally:
        k.CloseHandle(h)


def version(root, env, helpers):
    r = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "--version"],
                       cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=40)
    return r.returncode, r.stdout + r.stderr


def select(t):
    t.need("AI Portable")
    t.send("1")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-busy-picker-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "便携", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        lock = root / LOCK
        conf = root / "antigravity/home/menu.json"
        conf.parent.mkdir(parents=True, exist_ok=True)
        prefs = b'{"model":"","effort":"","mode":"","proxy":"","workspace":".","screen":"always"}'
        conf.write_bytes(prefs)
        (root / "env.local.ps1").write_bytes(
            b'$env:CODEX_AUTH_MODE="menu"\n$env:CODEX_STARTUP_INTERACTIVE="true"\n')
        # Actual Windows file sharing, not a second cleanup run.
        with owned_lock(lock):
            check(tools["held"](lock), "fixture is not conflicting with the Codex file lock")
            with tools["Console"](root, env, columns=320, codepage=950) as t:
                select(t)
                t.need("包级锁文件。本次启动已取消")
                t.need("Session ended with exit code 2")
                t.send("")
                check(tools["k"].WaitForSingleObject(t.proc.process, 18000) == 0, "baseline window did not exit")
        print("CODEX_BUSY baseline=file_conflict whole_picker_exited=True", flush=True)

        for name, spec in PRODUCTS.items():
            path = root / name
            data = path.read_bytes()
            check(git_blob(data) == spec["old"], "wrong baseline launcher")
            for a,b in spec["edits"]:
                old = a.encode()
                check(data.count(old) == 1, "fixture replacement anchor changed")
                data = data.replace(old, b.encode(), 1)
            check(git_blob(data) == spec["new"], "wrong candidate launcher")
            path.write_bytes(data)
            files[name] = item(data)

        with owned_lock(lock):
            with tools["Console"](root, env, columns=320, codepage=950) as t:
                select(t)
                t.need("[CODEX-BUSY]")
                t.need("AI Portable")
                t.send("G")
                t.need("回车=开始会话")
                t.send("0")
                t.need("AI Portable")
                t.send("0")
                t.finish()
            rc, output = version(root, env, tools)
            check(rc == 2 and b"[CODEX-BUSY]" in output and b"========== AI Portable" not in output,
                  "explicit Codex busy command lost the nonzero status")
        print("CODEX_BUSY candidate=file_conflict same_picker=True google_settings_available=True explicit_rc=2", flush=True)

        # The first real Codex launcher owns the named mutex and its file.
        # The second should still return to its own shared picker.
        with tools["Console"](root, env, columns=320, codepage=936) as first:
            select(first)
            first.need("请选择登录方式")
            with tools["Console"](root, env, columns=320, codepage=936) as second:
                select(second)
                second.need("[CODEX-BUSY]")
                second.need("AI Portable")
                second.send("0")
                second.finish()
            check(tools["held"](lock), "the rejected app released the first instance lock")
            first.send("0")
            first.need("AI Portable")
            first.send("0")
            first.finish()
        check(not tools["held"](lock), "ending the real picker did not release the lock")
        print("CODEX_BUSY candidate=real_first_picker second_back=True first_lock_preserved=True", flush=True)

        if lock.exists():
            check(lock.is_file() and lock.stat().st_size == 0, "refusing to modify an unowned or malformed test lock")
            lock.unlink()
        lock.mkdir()
        rc, output = version(root, env, tools)
        check(rc == 2 and b"[CODEX-LOCK-OPEN]" in output and b"[CODEX-BUSY]" not in output
              and lock.is_dir(), "invalid lock shape was mistaken for transient occupancy")
        lock.rmdir()
        check(not list(host.iterdir()) and conf.read_bytes() == prefs and not (root / "home/auth.json").exists(),
              "busy UI test touched profile state")
        print("CODEX_BUSY candidate=invalid_path diagnostic=LOCK_OPEN explicit_rc=2 no_lock_deleted=True", flush=True)

        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        for name, spec in PRODUCTS.items():
            print(f"CANDIDATE member={name} git={spec['new']} sha256={files[name]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=CODEX_BUSY_RETURNS_TO_SHARED_PICKER; normal Windows lock handling, no account use", flush=True)


if __name__ == "__main__":
    main()
