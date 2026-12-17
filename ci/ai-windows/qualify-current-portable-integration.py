"""Whole portable package early setup failure, concurrent stream, then clean provider reopen."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
CURRENT = "13fd8e670b858afa299427bbf380b202664586c1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
INVENTORY = "d527fee7fb4293c3dbec1daa861859210c90ac4185a1962450a5f9142c2b3fec"
MODEL_CUE = "[CODEX-API-KEY]"
CANCEL_CUE = "[AGY-AUTH-CANCEL]"


def check(ok, msg):
    if not ok:
        raise AssertionError(msg)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    loop = runpy.run_path(str(HERE.with_name("codex-loopback-during-google-wait.py")))
    proof = runpy.run_path(str(HERE.with_name("login-probe.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    cleaner = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    header = subprocess.check_output(["git", "cat-file", "commit", "HEAD"],
                                     cwd=HERE.parents[2], timeout=15).split(b"\n\n", 1)[0]
    check(b"parent " + CURRENT.encode("ascii") in header.splitlines(),
          "unexpected temporary verification parent")
    with tempfile.TemporaryDirectory(prefix="portable-latest-native-integration-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "AI 便携 整体验收", base / "unrelated", base / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        expected = pack["owner_inventory"]({**files,
            CLEANER: {"size": len(cleaner), "sha256": hashlib.sha256(cleaner).hexdigest()},
            CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        check(len(files) == 8725 and expected == INVENTORY, "the entire current product tree must be pinned")
        stage["windows_test"](root, host, files)
        print(f"LATEST_PORTABLE_INTEGRATION offline=passed shipped_files={len(files)}", flush=True)
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        google_prefs = root / "antigravity/home/menu.json"
        codex_prefs = root / "env.local.ps1"
        google_lock = root / ".antigravity.instance.lock"
        codex_lock = root / ".codex-portable.instance.lock"
        work = root / "work"
        check(not google_prefs.exists() and not codex_prefs.exists(), "expected fresh packaged settings")
        output = "integrated-utf8.txt"
        rendered = work / output
        cmd = helpers["CMD"]

        def write_api(*, key="", interactive="true", base_url="http://127.0.0.1:1/v1"):
            config = dict(OPENAI_API_KEY=key, CODEX_AUTH_MODE="menu", CODEX_PROVIDER_MODE="custom_provider",
                          CODEX_BASE_URL=base_url, CODEX_MODEL=wire["MODELS"][0], CODEX_DISABLE_WEBSOCKET="true",
                          CODEX_DISABLE_APPS="true", CODEX_ENABLE_PLUGINS="false", CODEX_PROXY_ENABLED="false",
                          CODEX_STARTUP_INTERACTIVE=interactive)
            data = "".join(f'$env:{n}="{v}"\r\n' for n, v in config.items()).encode("ascii")
            codex_prefs.write_bytes(data)
            return data

        missing = write_api()
        with helpers["Console"](root, env, columns=512, codepage=950) as google:
            google.need("AI Portable")
            google.send("G")
            google.need("Google 设置")
            google.send("1")
            google.need("本地代理（仅 Google CLI")
            google.send("2")
            google.need("端口或完整代理地址")
            google.send("1")
            google.need("已保存设置")
            google.send("D")
            google.need("已保存设置")
            google.send("0")
            google.need("AI Portable")
            g_state = google_prefs.read_bytes()
            google.send("2")
            google.need("复制下方完整网址")
            google.need_google_link(proof["has_google_signin_url"])
            check(helpers["held"](google_lock), "native Google did not hold its distinct wait lock")
            with helpers["Console"](root, env, columns=160, codepage=936) as codex:
                codex.need("AI Portable")
                codex.send("1")
                codex.need("请选择登录方式")
                codex.send("１")
                codex.need(MODEL_CUE)
                codex.need("AI Portable")
                check("请选择思考强度".encode() not in codex.text and codex_prefs.read_bytes() == missing and
                      helpers["held"](google_lock) and not helpers["held"](codex_lock),
                      "rejecting a Codex setup problem disturbed Google or retained the Codex lock")
                codex.send("0")
                codex.finish()
            print("LATEST_PORTABLE_INTEGRATION Codex_menu=rejects_missing_key Google_wait=unchanged "
                  "locks=independent", flush=True)

            with loop["loopback"](wire) as (endpoint, seen, release):
                approved = write_api(key=wire["MARKER"], interactive="false", base_url=endpoint)
                child = subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                                          "--skip-git-repo-check", "--json", "--output-last-message",
                                          output, wire["PROMPTS"][0]], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                try:
                    check(seen.get(timeout=60) == "owned_request" and child.poll() is None and
                          helpers["held"](codex_lock) and helpers["held"](google_lock) and
                          (not rendered.exists() or rendered.stat().st_size == 0),
                          "did not prove both independent original processes before unlocking the fixture response")
                    release.set()
                    visible = child.communicate(timeout=45)[0]
                    wire["assert_receipts"](visible, rendered, want_success=True)
                    check(child.returncode == 0 and seen.empty() and not helpers["held"](codex_lock) and
                          helpers["held"](google_lock) and google_prefs.read_bytes() == g_state,
                          "Codex completion or cleanup changed Google")
                finally:
                    release.set()
                    if child.poll() is None:
                        subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                        child.wait(timeout=5)
            print("LATEST_PORTABLE_INTEGRATION actual_Codex=unicode_local_stream actual_Google=still_waiting", flush=True)

            for attempt in range(2):
                google.send("\x1a")
                google.need(CANCEL_CUE)
                google.need("S=重新开始会话")
                google.send("0")
                google.need("AI Portable")
                check(not helpers["held"](google_lock) and google_prefs.read_bytes() == g_state,
                      "Google cancellation left the provider busy or changed settings")
                if attempt == 0:
                    google.send("2")
                    google.need("复制下方完整网址")
                    google.need_google_link(proof["has_google_signin_url"])
            google.send("0")
            google.finish()
        print("LATEST_PORTABLE_INTEGRATION Google=signed_out_cancel_and_reopen_twice preferences=preserved", flush=True)

        check(not helpers["held"](codex_lock) and not helpers["held"](google_lock)
              and codex_prefs.read_bytes() == approved and google_prefs.read_bytes() == g_state
              and not list(google_prefs.parent.rglob("*oauth-token*"))
              and not any((root / p).exists() for p in ("home/auth-browser.json", "home/auth-account-json.json"))
              and not list(host.iterdir()), "provider state escaped or created/altered account state")
        stage["assert_unchanged"](root, files)
        print(f"LATEST_PORTABLE_INTEGRATION final_unchanged={len(files)} tree={stage['TREE_SHA256']} host=unchanged", flush=True)
    check(not base.exists(), "private disposable workspace remained")
    print("RESULT=LATEST_WHOLE_PORTABLE_INTEGRATION; no real OAuth, Google chat or released files")


if __name__ == "__main__":
    main()
