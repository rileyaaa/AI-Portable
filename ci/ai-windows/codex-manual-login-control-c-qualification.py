"""Real Windows Codex manual browser login: explicit Ctrl+C must not report success."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
import time


HERE = Path(__file__).resolve()
PRODUCT = "run-ai.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "e31e6dcb2cf8ecd76872b14918079483c9fab6ba4bb3003ef5041335cd980ea4"
OLD = "e7b9ffaa6bfeb5babb9520ad84e6d028f25b527f"
NEW = "772daf248adbb551adb59f312ea5a0ab9b33d810"
NEW_SHA = "91d5b3cbde8f7faf740180f881c481906fe42a5a3844dd8236fc5ad5f7a0da84"
DRIVER = "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff"
EDIT = json.loads(r'''["$ownsCancelableFileHost = $false\nif (!$picker -and ($codexExec -or $googleManualLogin)) {","$codexManualLogin = $provider -eq 'codex' -and $forward.Count -eq 1 -and $forward[0] -ceq 'login'\n$ownsCancelableFileHost = $false\nif (!$picker -and ($codexExec -or $googleManualLogin -or $codexManualLogin)) {"]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected original dispatcher host")
    s = raw.decode("utf-8")
    a, b = EDIT
    check(s.count(a) == 1, "explicit manual login guard anchor changed")
    data = s.replace(a, b, 1).encode("utf-8")
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate bytes differ")
    return data


def rc_after_signal(terminal):
    until = time.monotonic() + 30
    replied = False
    prompts = tuple(s.encode("utf-8") for s in ("Terminate batch job", "终止批处理", "終止批次"))
    while time.monotonic() < until:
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
        terminal.send("N")  # Preserve the signed-out fixture CMD's own exit code.
        replied = True
    raise AssertionError("no bounded explicit exit receipt from owned CMD")


def trial(root, host, helpers, probe, mode):
    login = runpy.run_path(str(root / "tool/codex-manual-login.py"))
    home = root / "home"
    lock = root / ".codex-portable.instance.lock"
    transaction = home / "auth-transition.block"
    notes = {home / n: (home / n).read_bytes() for n in ("mode", "auth-browser.json", "auth.json")}
    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    with helpers["Console"](root, dict(env, AI_PUBLIC_CODEX_CTRL_C_LOGIN="manual"), columns=512,
                            codepage=65001) as terminal:
        _, raw = terminal.need_one(["等待官方本机回调"], timeout=60)
        check(probe["has_codex_signin_url"](raw, login) and helpers["held"](lock)
              and transaction.is_file() and not (home / "auth.json").exists(),
              "original browser authorization must be active, with inert previous file isolated")
        cancel = terminal.interrupt_manual_login()
        rc, prompt = rc_after_signal(terminal)
        check(helpers["k"].WaitForSingleObject(terminal.proc.process, 15000) == 0, "owned sign-in fixture did not exit")
    check(not helpers["held"](lock) and not transaction.exists() and not list(home.glob("auth.json.invalid-transition-*"))
          and not list(host.iterdir()) and all(p.read_bytes() == data for p, data in notes.items()),
          "cancel lost previous inert snapshots, left pending state or affected host")
    print(f"CODEX_MANUAL_CTRL_C mode={mode} bat_rc={rc} cmd_batch_prompt={prompt} "
          f"interrupt_observed={cancel != 'no explicit interrupt receipt before controlled close'} "
          "previous_site_state=restored", flush=True)
    return rc


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    stage["public_source"]("ci/ai-windows/public-launchers.py", DRIVER)
    with tempfile.TemporaryDirectory(prefix="codex-manual-auth-ctrl-c-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携登录", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        before = product.read_bytes()
        check(owner() == OWNER and blob(before) == OLD, "baseline dispatcher/package differs")
        (root / "env.local.ps1").write_bytes(
            b'$env:CODEX_AUTH_MODE="browser"\n$env:CODEX_BROWSER_LOGIN_FLOW="manual_url"\n'
            b'$env:CODEX_STARTUP_INTERACTIVE="true"\n$env:CODEX_PROXY_ENABLED="false"\n'
        )
        inert = b'{"auth_mode":"chatgpt","tokens":{"access_token":"fixture-inert-not-a-token"}}\n'
        for name in ("auth.json", "auth-browser.json"):
            (root / "home" / name).write_bytes(inert)
        (root / "home/mode").write_bytes(b"browser")

        old_rc = trial(root, host, helpers, probe, "original")
        if old_rc == 130:
            print("RESULT=NO_PRODUCT_CHANGE; original explicit Codex manual login already returned 130", flush=True)
            return
        check(old_rc == 0, "original explicit Codex login returned a different non-success code")
        data = candidate(before)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        check(trial(root, host, helpers, probe, "candidate") == 130, "manual auth Ctrl+C not propagated")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; original Windows Codex active authorization interrupted without accepting a callback", flush=True)


if __name__ == "__main__":
    main()
