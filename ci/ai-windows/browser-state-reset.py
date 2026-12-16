"""Normal, offline Chromium persistence and factory-reset contract on Windows."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import threading

HERE = Path(__file__).resolve()
COOKIE = "portable_browser_fixture=v1"


def check(value, reason):
    if not value:
        raise AssertionError(reason)


class LocalPage(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/hold":
            self.server.ready.set()
            if not self.server.release.wait(90):
                self.send_error(503)
                return
        elif self.path == "/verify":
            self.server.observed.append(COOKIE in self.headers.get("Cookie", ""))
        elif self.path != "/seed":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path == "/seed":
            self.send_header("Set-Cookie", COOKIE + "; Path=/; Max-Age=3600; SameSite=Lax")
        elif self.path == "/verify":
            self.send_header("X-Portable-Fixture", "seen" if self.server.observed[-1] else "absent")
        self.end_headers()
        self.wfile.write(b"<!doctype html><meta charset=utf-8><title>Local portable browser fixture</title>")


def collect(child, taskkill, wait=120):
    try:
        return child.communicate(timeout=wait)[0]
    except subprocess.TimeoutExpired:
        subprocess.run([str(taskkill), "/pid", str(child.pid), "/t", "/f"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10, check=False)
        child.wait(timeout=12)
        raise AssertionError("disposable Windows process timed out") from None



def host_scope(host, label):
    children = [p for p in host.rglob("*") if p.name != "unrelated-file.txt"]
    dirs = sorted(p.relative_to(host).as_posix() for p in children if p.is_dir())
    visible = [name for name in dirs if name in
               {"AppData", "AppData/Local", "AppData/LocalLow", "AppData/LocalLow/Temp", "AppData/Roaming",
                "Microsoft", "Microsoft/Windows", "Microsoft/Windows/PowerShell"}]
    files = sum(p.is_file() for p in children)
    print(f"HOST_OBS stage={label} extra_dirs={len(dirs)} extra_files={files} recognized={visible}", flush=True)
    return len(dirs), files


def perform(root, env, originals, pipeline, host):
    launch = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    system = Path(os.environ["SystemRoot"]) / "System32"
    ps = system / "WindowsPowerShell/v1.0/powershell.exe"
    cmd = system / "cmd.exe"
    taskkill = system / "taskkill.exe"
    work = root / "work/browser-fixture"
    work.mkdir(parents=True, exist_ok=True)
    source = work / "cookie.cjs"
    base = [str(ps), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
            str(root / "tool/automation/start-browser.ps1"), "-Workspace", r"work\browser-fixture",
            "-TaskScript", r"work\browser-fixture\cookie.cjs"]
    credentials = {
        "home/auth-browser.json": b"synthetic inert Codex slot; not a credential",
        "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token":
            b"synthetic inert Google slot; not a credential",
    }
    for name, content in credentials.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    # Restrict the test itself to fixed, harmless local pages and two checked-in product entry points.
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalPage) as httpd:
        httpd.ready, httpd.release, httpd.observed = threading.Event(), threading.Event(), []
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{httpd.server_address[1]}"
        def write_task(seed):
            steps = ("const set = await page.goto(BASE + '/seed'); if (!set.ok()) throw Error('seed'); "
                     "const wait = await page.goto(BASE + '/hold'); if (!wait.ok()) throw Error('hold'); "
                     "return {seeded:true};") if seed else (
                     "const read = await page.goto(BASE + '/verify'); if (!read.ok()) throw Error('verify'); "
                     "return {seen:(await read.headerValue('x-portable-fixture')) === 'seen'};")
            source.write_text(f"const BASE = {json.dumps(origin)};\n"
                              "module.exports = async ({page}) => { " + steps + " };\n", encoding="utf-8")
        def start(extra):
            return subprocess.Popen(base + extra, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        def task(*extra):
            with start(list(extra)) as child:
                output = collect(child, taskkill)
                return child.returncode, output
        try:
            write_task(True)
            rc, result = task("-Check")
            check(rc == 0 and b"pinned-executable-verified" in result and
                  b"Confirming RESET in cleanup deletes" in result and
                  b"even when work, plugins and skills are kept" in result and
                  b"Default cache cleanup preserves" not in result,
                  "check mode misreports web Cookie retention or native executable identity")
            print("PASS packaged Chromium identity and confirmed-reset warning",
                  flush=True)
            host_scope(host, "check")
            with start(["-TaskAuthorized", "-TaskTimeoutSec", "160"]) as child:
                try:
                    check(httpd.ready.wait(80), "original Chromium did not reach the held normal page")
                    host_scope(host, "browser-active")
                    rc, busy = task("-TaskAuthorized", "-TaskTimeoutSec", "20")
                    check(rc != 0 and b"Browser state is in use" in busy,
                          "a second task did not recognize the held shared profile lock")
                    with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "清理缓存.bat", "-WhatIf"],
                                          cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT) as cleaner:
                        output = collect(cleaner, taskkill)
                        check(cleaner.returncode != 0 and b"CLEANUP_STOPPED stage=LOCK_BROWSER" in output,
                              "cleanup preview did not defer to the actual live browser lock")
                finally:
                    httpd.release.set()
                    output = collect(child, taskkill)
                check(child.returncode == 0 and b'{"seeded":true}' in output,
                      "original Chromium did not close successfully after the lock checks")
            print("PASS a second task and cleanup both wait behind a genuinely running browser profile owner", flush=True)
            host_scope(host, "browser-closed")
            write_task(False)
            rc, result = task("-TaskAuthorized", "-TaskTimeoutSec", "100")
            check(rc == 0 and b'{"seen":true}' in result and httpd.observed == [True],
                  "actual browser did not reuse the persistent page Cookie on next task")
            print("PASS normally closed real Chromium reuses the same synthetic page Cookie", flush=True)

            host_scope(host, "browser-reopened")
            # Same retention as pressing Enter for all three default questions.
            # Only the maintained test dummy tree will receive the explicit RESET.
            with launch["Console"](root, dict(env, AI_PUBLIC_OLD_AGY_LOG_RESET="1"),
                                   columns=130, codepage=936) as console:
                console.need("CLEANUP_PREVIEW", timeout=100)
                console.need("输入 RESET", timeout=100)
                check((root / "cache/browser/profile").is_dir(), "preview removed the browser profile")
                check(all((root / name).read_bytes() == content for name, content in credentials.items()),
                      "cleanup preview touched a synthetic AI slot")
                console.send("RESET")
                console.need("CLEANUP_RESET_OK", timeout=120)
                console.finish()
            host_scope(host, "cleanup-completed")
            check(not (root / "cache/browser").exists(), "default selections retained the browser state")
            check(source.is_file() and all((root / name).read_bytes() == content
                                           for name, content in credentials.items()),
                  "default confirmed reset removed work or either synthetic AI file")
            rc, result = task("-TaskAuthorized", "-TaskTimeoutSec", "100")
            check(rc == 0 and b'{"seen":false}' in result and httpd.observed == [True, False],
                  "new normal browser after reset reused an old site's state")
            print("PASS default-retention RESET deletes actual web Cookie while preserving work and both AI file slots",
                  flush=True)
            pipeline["assert_unchanged"](root, originals)
        finally:
            httpd.release.set()
            httpd.shutdown()
            thread.join(timeout=6)
            check(not thread.is_alive(), "owned local HTTP worker did not stop")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "not disposable Windows")
    pipeline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    launch = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-browser-reset-", dir=os.environ["RUNNER_TEMP"]) as active:
        scratch = Path(active).resolve()
        root, host, baseline = scratch / "AI Portable", scratch / "host-sentinel", scratch / "public.zip"
        host.mkdir()
        env = launch["fixture_environment"](host)
        seed = host / "unrelated-file.txt"
        seed.write_bytes(b"untouched synthetic host")
        pipeline["download_baseline"](baseline)
        originals = pipeline["stage_tree"](baseline, root)
        perform(root, env, originals, pipeline, host)
        host_scope(host, "third-browser-closed")
        check(seed.read_bytes() == b"untouched synthetic host", "sentinel contents were modified")
        print("PASS all originally shipped files and unrelated host sentinel bytes unchanged; local pages only", flush=True)
    check(not scratch.exists(), "owned Windows fixture was not removed")


if __name__ == "__main__":
    main()
