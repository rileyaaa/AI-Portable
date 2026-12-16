"""Ctrl+C on real Codex device-login while an owned proxy holds its connection."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import socket
import tempfile
import threading
import time

HERE = Path(__file__).resolve()
PRODUCT = "run-ai.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "e031048676c460cf9e9c1893f97d98fa72763f9de7acb3a971f34ecd0e170e01"
OLD = "772daf248adbb551adb59f312ea5a0ab9b33d810"
NEW = "58309116ce749103b1f9eaee994474b691f4547a"
NEW_SHA = "5f66f7dafd3f94f9a5823dbc084ce25529141c1c3f71734b5cb39007f168c7f4"
DRIVER = "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff"
EDIT = json.loads(r'''["$codexManualLogin = $provider -eq 'codex' -and $forward.Count -eq 1 -and $forward[0] -ceq 'login'\n$ownsCancelableFileHost = $false\nif (!$picker -and ($codexExec -or $googleManualLogin -or $codexManualLogin)) {","$codexAccountLogin = $provider -eq 'codex' -and $forward.Count -in @(1,2) -and\n    $forward[0] -ceq 'login' -and ($forward.Count -eq 1 -or $forward[1] -ceq '--device-auth')\n$ownsCancelableFileHost = $false\nif (!$picker -and ($codexExec -or $googleManualLogin -or $codexAccountLogin)) {"]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected original dispatcher")
    s = raw.decode("utf-8")
    a, b = EDIT
    check(s.count(a) == 1, "device cancellation guard anchor differs")
    data = s.replace(a, b, 1).encode("utf-8")
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate bytes differ")
    return data


def console_driver(stage, base):
    raw = stage["public_source"]("ci/ai-windows/public-launchers.py", DRIVER)
    before = (
        '            check(manual_codex == "manual", "explicit owned Codex authorization fixture")\n'
        '            argv.extend(("--codex", "login"))'
    ).encode()
    after = (
        '            check(manual_codex == "device", "explicit owned Codex device-authorization fixture")\n'
        '            argv.extend(("--codex", "login", "--device-auth"))'
    ).encode()
    check(raw.count(before) == 1, "owned driver exact command anchor differs")
    owned = base / "device-console-fixture.py"
    owned.write_bytes(raw.replace(before, after, 1))
    return runpy.run_path(str(owned))


@contextmanager
def holding_proxy():
    """Accept a CONNECT prefix on loopback; never send headers or forward anything."""
    hit, stop = threading.Event(), threading.Event()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(2)
        listener.settimeout(.25)
        def wait():
            while not stop.is_set():
                try:
                    connection, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError:
                    return
                with connection:
                    connection.settimeout(.5)
                    prefix = bytearray()
                    try:
                        while len(prefix) < 8:
                            part = connection.recv(8 - len(prefix))
                            if not part:
                                return
                            prefix.extend(part)
                    except OSError:
                        return
                    if bytes(prefix) == b"CONNECT ":
                        hit.set()
                        stop.wait(95)
                    # Do not read the destination, headers, credentials or body.
                    return
        thread = threading.Thread(target=wait, daemon=True)
        thread.start()
        try:
            yield listener.getsockname()[1], hit
        finally:
            stop.set()
            thread.join(2)


def rc_after_signal(terminal):
    end = time.monotonic() + 25
    replied = False
    prompts = tuple(s.encode("utf-8") for s in ("Terminate batch job", "终止批处理", "終止批次"))
    while time.monotonic() < end:
        with terminal.cv:
            clean = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", terminal.text[terminal.mark:])
            match = re.search(rb"FIXTURE_CODEX_LOGIN_CTRL_C_RC=(-?[0-9]+)[\r\n]", clean)
            if match:
                return int(match[1]), replied
            wanted = not replied and any(p in clean for p in prompts)
            if not wanted:
                if terminal.closed or len(terminal.text) > 131072:
                    break
                terminal.cv.wait(.20)
                continue
        terminal.send("N")
        replied = True
    raise AssertionError("no bounded exit receipt from the isolated CMD")


def trial(root, host, helpers, label):
    home = root / "home"
    lock = root / ".codex-portable.instance.lock"
    transition = home / "auth-transition.block"
    previous = {home / n: (home / n).read_bytes() for n in ("mode", "auth-browser.json", "auth.json")}
    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    with holding_proxy() as (port, hit):
        settings = (
            '$env:CODEX_AUTH_MODE="browser"\n'
            '$env:CODEX_BROWSER_LOGIN_FLOW="manual_url"\n'
            '$env:CODEX_STARTUP_INTERACTIVE="true"\n'
            '$env:CODEX_PROXY_ENABLED="true"\n'
            '$env:CODEX_PROXY_BYPASS_MODEL="false"\n'
            '$env:CODEX_PROXY_PROTOCOL="http"\n'
            '$env:CODEX_PROXY_HOST="127.0.0.1"\n'
            f'$env:CODEX_PROXY_PORT="{port}"\n'
        ).encode()
        (root / "env.local.ps1").write_bytes(settings)
        with helpers["Console"](root, dict(env, AI_PUBLIC_CODEX_CTRL_C_LOGIN="device"), columns=480,
                                codepage=65001) as terminal:
            terminal.need("完成设备码授权", timeout=55)
            check(hit.wait(30), "pinned native device-code client did not enter the held loopback connection")
            check(helpers["held"](lock) and transition.is_file() and not (home / "auth.json").exists(),
                  "explicit login did not isolate the previous inert active state")
            cancel = terminal.interrupt_manual_login()
            rc, prompt = rc_after_signal(terminal)
            check(helpers["k"].WaitForSingleObject(terminal.proc.process, 13000) == 0, "owned device-code fixture did not exit")
    check(not helpers["held"](lock) and not transition.exists() and not list(home.glob("auth.json.invalid-transition-*"))
          and not list(host.iterdir()) and all(p.read_bytes() == data for p, data in previous.items()),
          "cancel lost inert snapshots, retained pending state or touched unrelated host")
    print(f"CODEX_DEVICE_CTRL_C mode={label} bat_rc={rc} cmd_prompt={prompt} "
          f"cancel_observed={cancel != 'no explicit interrupt receipt before controlled close'} "
          "held_loopback=never_forwarded previous_state=byte_exact", flush=True)
    return rc


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-device-login-ctrl-c-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        helpers = console_driver(stage, base)

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "baseline package or dispatcher differs")
        inert = b'{"auth_mode":"chatgpt","tokens":{"access_token":"inert-device-test-marker-not-a-token"}}\n'
        for name in ("auth.json", "auth-browser.json"):
            (root / "home" / name).write_bytes(inert)
        (root / "home/mode").write_bytes(b"browser")
        old_rc = trial(root, host, helpers, "original")
        if old_rc == 130:
            stage["assert_unchanged"](root, files)
            print("RESULT=NO_CHANGE; original returned correct device cancellation status", flush=True)
            return
        check(old_rc == 0, "device login returned a different baseline exit code")
        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        check(trial(root, host, helpers, "candidate") == 130, "candidate did not propagate device cancellation")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; true Windows and pinned Codex, no device code issued or forwarded", flush=True)


if __name__ == "__main__":
    main()
