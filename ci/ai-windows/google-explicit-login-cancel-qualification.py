"""Check exit status of original agy manual authorization cancelled at the Windows BAT."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import time


HERE = Path(__file__).resolve()
PRODUCT = "run-ai.ps1"
TEST_DRIVER = "ci/ai-windows/public-launchers.py"
DRIVER_BLOB = "82bd298bd9ec1e393a895b1966c6e6be4d6e4ba7"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "9da3c3027b7794cb9314ac99e3a5481d7d9ad8c4fa989634273d0aa4642e68f9"
CANCELLED = (130, -1073741510, 3221225786)
PATCHES = (
    ("# Windows PowerShell 5.1 -File otherwise reports 0 for Ctrl+C, even\n# when the adapter did not finish. Only fix the independent exec host.\n$ownsExecFileHost = $false\nif (!$picker -and $provider -eq 'codex' -and $forward.Count -gt 0 -and $forward[0] -cin @('exec','e')) {", "# Windows PowerShell 5.1 -File otherwise reports 0 for Ctrl+C, even\n# when the adapter did not finish. Only fix explicit commands in our own host.\n$codexExec = $provider -eq 'codex' -and $forward.Count -gt 0 -and $forward[0] -cin @('exec','e')\n$googleManualLogin = $provider -eq 'antigravity' -and $forward.Count -in @(1,2) -and\n    $forward[0] -ceq 'login' -and ($forward.Count -eq 1 -or $forward[1] -ceq '--no-browser')\n$ownsCancelableFileHost = $false\nif (!$picker -and ($codexExec -or $googleManualLogin)) {"),
    ("$ownsExecFileHost = [IO.Path]::GetFullPath", "$ownsCancelableFileHost = [IO.Path]::GetFullPath"),
    ("if ($ownsExecFileHost -and", "if ($ownsCancelableFileHost -and"),
)


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identify(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == "df3bfb4b5e93cd21b8f54f41831678f18cdb4688", "wrong original BAT host source")
    nl = b"\r\n" if b"\r\n" in raw else b"\n"
    for before, after in PATCHES:
        anchor = before.encode("utf-8").replace(b"\n", nl)
        check(raw.count(anchor) == 1, "manual login host patch not exact")
        raw = raw.replace(anchor, after.encode("utf-8").replace(b"\n", nl), 1)
    check(blob(raw) == "e7b9ffaa6bfeb5babb9520ad84e6d028f25b527f" and
          identify(raw)["sha256"] == "d0884a441b5f04687979c7399d5f93700cfc93e15c2302bb5e3cd07084fd4e72", "exact candidate source bytes mismatch")
    print(f"CANDIDATE member={PRODUCT} git={blob(raw)} sha256={identify(raw)['sha256']}", flush=True)
    return raw


def visible(body):
    return re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", body)


def driver_rc(terminal, tools):
    deadline = time.monotonic() + 34
    prompts = ("Terminate batch job", "终止批处理", "終止批次")
    answered = False
    while time.monotonic() < deadline:
        with terminal.cv:
            chunk = visible(bytes(terminal.text[terminal.mark:]))
            match = re.search(rb"FIXTURE_DIRECT_AGY_RC=(-?[0-9]+)[\r\n]", chunk)
            if match:
                return int(match[1]), answered
            pending = any(text.encode("utf-8") in chunk for text in prompts)
            if not pending or answered:
                if terminal.closed or len(terminal.text) > 131072:
                    break
                terminal.cv.wait(.22)
                continue
        terminal.send("N")  # Keep the genuine explicit BAT exit status.
        answered = True
    raise AssertionError("no explicit command exit receipt from the test-owned console")


def run_case(root, host, tools, flow, test_probe, native_probe):
    env = tools["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    lock = root / ".antigravity.instance.lock"
    prefs = root / "antigravity/home/menu.json"
    raw_before = prefs.read_bytes()
    with tools["Console"](root, dict(env, AI_PUBLIC_AGY_DIRECT_LOGIN=flow), columns=512, codepage=950) as t:
        t.need("不回显字符", timeout=40)
        test_probe["wait_current_attempt"](t, tools, native_probe)
        check(tools["held"](lock), "real explicit Google authorization was not active")
        # Input is a control event on the disposable console, not a credential
        # or an implicit choice in the application's main menu.
        observed_cancel = t.interrupt_manual_login()
        rc, prompt = driver_rc(t, tools)
        check(tools["k"].WaitForSingleObject(t.proc.process, 15000) == 0, "owned Ctrl+C fixture did not exit")
        print(f"GOOGLE_LOGIN_CTRL_C form={flow} bat_rc={rc} "
              f"windows_batch_prompt={prompt} app_cancel_receipt={observed_cancel == 'adapter cancel receipt'}",
              flush=True)
    check(not tools["held"](lock) and prefs.read_bytes() == raw_before and
          not list(prefs.parent.rglob("*oauth-token*")) and not list(host.iterdir()),
          "cancel lifecycle touched preferences, credentials, host or left the Google instance held")
    return rc


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows required")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tool = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    probes = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    login_probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    stage["public_source"](TEST_DRIVER, DRIVER_BLOB)
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-explicit-cancel-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携 Google 取消", base / "fake-host", base / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identify(template),
                                              CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "unexpected initial owner package")
        prefs = root / "antigravity/home/menu.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text(json.dumps({"model": "", "effort": "", "mode": "", "workspace": ".",
                                     "proxy": "http://127.0.0.1:1", "screen": "default"}), encoding="utf-8")
        initial = run_case(root, host, tool, "no-browser", probes, login_probe)
        if initial in CANCELLED:
            alias = run_case(root, host, tool, "login", probes, login_probe)
            if alias in CANCELLED:
                stage["assert_unchanged"](root, files)
                print("RESULT=NO_PRODUCT_CHANGE; official Google explicit cancellation was already non-success "
                      "under both ordinary CLI forms; no callback or actual account used", flush=True)
                return
            initial = alias
        check(initial == 0, "old explicit login produced another non-success status, not false success")
        print("PASS before: native Google authorization was cancelled yet the exact BAT reports success", flush=True)

        path = root / PRODUCT
        data = candidate(path.read_bytes())
        path.write_bytes(data)
        files[PRODUCT] = identify(data)
        for form in ("no-browser", "login"):
            patched = run_case(root, host, tool, form, probes, login_probe)
            check(patched == 130, "Windows explicit manual authorization cancellation not returned as 130")
        print("PASS after: both explicit original Google authorization BAT forms return 130 with no account change",
              flush=True)
        cmd = tool["CMD"]
        env = tool["fixture_environment"](host)
        regular = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity",
                                  "login", "--no-browser"], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=55)
        status = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity",
                                 "login", "--status"], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=55)
        check(regular.returncode == 2 and b"[AGY-TTY]" in regular.stderr and status.returncode == 1
              and "尚未登录".encode() in status.stderr, "ordinary redirected failure or status lost its exit code")
        print("PASS redirected ordinary authorization stays rc2; native signed-out status stays rc1", flush=True)

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identify(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={identify(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; official Windows cancellation but no auth submission, new archive or artifact",
              flush=True)


if __name__ == "__main__":
    main()
