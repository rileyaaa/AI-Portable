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
CANDIDATE_EDITS = {"tool/automation/start-browser.ps1":[["Compatibility switch: task exit and default cache cleanup both retain browser data.","Compatibility switch: normal task exit retains browser data; it does not protect against RESET."],["Default cache cleanup preserves the browser profile, Cookies and site logins. Full reset requires explicit -CleanAll; preview its broader scope with -CleanAll -WhatIf first.","Normal task exit keeps browser data. Confirming RESET in cleanup deletes the browser profile, Cookies, site logins and browser downloads, even when work, plugins and skills are kept. Use cleanup -WhatIf to preview without changes."],["Profile/cache survive sequential tasks and default cleanup; explicit -CleanAll resets them.","Profile/cache survive sequential tasks, not a confirmed package RESET."]],"home/skills/browser-debug/SKILL.md":[["根目录的 `清理缓存.bat` 默认保留本地对话、浏览器 profile、Cookies 和网站登录。仅显式完整重置 `-CleanAll` 才将这些资料列入清理范围；它还可能清理工作区，先用 `清理缓存.bat -CleanAll -WhatIf` 查看范围摘要。","即使保留工作区、插件和技能，`清理缓存.bat` 确认 `RESET` 后也会清除浏览器 profile、Cookies、网站登录和浏览器下载。它们不属于保留的 AI 官方登录凭证。不确定时先运行 `清理缓存.bat -WhatIf` 预览，不会删除文件。"],["旧 `-KeepSessionData` 仅兼容既有命令，默认已经保留。","旧 `-KeepSessionData` 只与浏览器任务正常退出兼容，不能让资料在清理 `RESET` 后继续保留。"]]}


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


def validate_warning_candidate(root, env, baseline, pipeline):
    """Qualify the exact pending source bytes without a package build or write."""
    import base64
    import hashlib
    system = Path(os.environ["SystemRoot"]) / "System32"
    ps = system / "WindowsPowerShell/v1.0/powershell.exe"
    clean = root / pipeline["CLEANER"]
    old = clean.read_bytes()
    manifest = json.loads(base64.b64decode(old.split(b"# AI_FACTORY_BASE64:", 1)[1].strip(), validate=True))
    reviewed = {name: value.copy() for name, value in baseline.items()}
    template = pipeline["public_source"](pipeline["CLEANER"], pipeline["TEMPLATE_BLOB"])
    def identity(data):
        return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    def hashed_inventory(files):
        return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    reviewed[pipeline["CLEANER"]] = identity(template)
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    check(cherry in reviewed, "old reviewed inventory lacks Cherry input")
    # Same reviewed owner policy as verify_owner: Cherry follows the exact commit.
    reviewed[cherry] = {"git_blob": "HEAD:" + cherry}
    check(hashed_inventory(reviewed) == "40f9bae634a38c4740b10d933b6e5f8ffda39a634b6dcb710cae72ffb8492ebd",
          "recounted previous reviewed pin mismatch")
    candidate_members = {}
    for name, edits in CANDIDATE_EDITS.items():
        target = root / name
        blob = target.read_bytes()
        check(identity(blob) == baseline[name], "baseline for warning patch differs")
        for before, after in edits:
            before, after = before.encode("utf-8"), after.encode("utf-8")
            check(blob.count(before) == 1, "warning span does not match baseline uniquely")
            blob = blob.replace(before, after)
        info = identity(blob)
        record = [info["size"], info["sha256"]]
        if len(manifest[name]) == 3:
            record.append(base64.b64encode(blob).decode("ascii"))
        manifest[name] = record
        reviewed[name] = candidate_members[name] = info
        target.write_bytes(blob)
        sha = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
        print(f"CANDIDATE_BLOB {name}={sha}", flush=True)
    new_inventory = hashed_inventory(reviewed)
    payload = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    bootstrap = "\n".join(f"    '{name}' = '{data[1]}'" for name, data in sorted(manifest.items())
                          if name.casefold() in {"tool/portable-reset.py",
                              "tool/python/lib/site-packages/distutils-precedence.pth"}
                          or name.casefold().startswith("tool/python/") and name.count("/") == 2)
    text = template.decode("utf-8-sig")
    for old_text, value in (("@@FACTORY_SHA@@", hashlib.sha256(payload).hexdigest()),
                            ("# @@BOOTSTRAP@@", bootstrap),
                            ("@@FACTORY_DATA@@", base64.b64encode(payload).decode("ascii"))):
        check(text.count(old_text) == 1, "unexpected cleaner template marker")
        text = text.replace(old_text, value)
    candidate_cleaner = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    candidate_members[pipeline["CLEANER"]] = identity(candidate_cleaner)
    clean.write_bytes(candidate_cleaner)
    new_tree = hashed_inventory({**baseline, **candidate_members})
    cmd = system / "cmd.exe"
    run = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                          str(root / "tool/automation/start-browser.ps1"), "-Check"], cwd=root, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=40)
    check(run.returncode == 0 and b"Confirming RESET in cleanup deletes" in run.stdout
          and b"even when work, plugins and skills are kept" in run.stdout
          and b"Default cache cleanup preserves" not in run.stdout
          and b"pinned-executable-verified" in run.stdout, "real Windows -Check lacks the corrected warning")
    print(f"CANDIDATE_PINS owner={new_inventory} tree={new_tree} "
          f"cleaner={candidate_members[pipeline['CLEANER']]['sha256']}", flush=True)
    print("PASS candidate runs existing -Check through Windows and gives an accurate RESET warning; no profile opened", flush=True)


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
                  b"Default cache cleanup preserves the browser profile" in result,
                  "check mode did not report the known warning and pinned executable")
            print("PASS packaged Chromium identity verified; existing -Check claims default cleanup preserves browser Cookies",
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
            print("OBSERVED warning mismatch: the signed-off default-retention reset deletes the web profile and Cookie; "
                  "it preserves work and both AI file slots. -CleanAll is not required to lose web logins.", flush=True)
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
        counts = host_scope(host, "third-browser-closed")
        check(seed.read_bytes() == b"untouched synthetic host", "sentinel contents were modified")
        print("PASS all originally shipped files and unrelated host sentinel bytes unchanged; local pages only", flush=True)
        validate_warning_candidate(root, env, originals, pipeline)
        after = host_scope(host, "candidate-check")
        check(after == counts, "corrected check created additional synthetic host entries")
    check(not scratch.exists(), "owned Windows fixture was not removed")


if __name__ == "__main__":
    main()
