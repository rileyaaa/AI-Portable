"""Real pinned Windows Codex app-server; controlled Unicode input at the CRT boundary."""
from collections import deque
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


HERE = Path(__file__).resolve()
PRODUCT = "tool/codex-manual-login.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "e20e26e3ec06905b9c76ef82c64902b41453f74ac8cdaef8f00ac074d78548fc"
OLD_BLOB = "27877528488c16ac7f1f8f9847002bc5946264a3"
NEW_BLOB = "5dcdccd87d1cf1cc3f5c565f278d16075aef76f6"
NEW_SHA = "0cf64699ec8acda803523ba8f61051d6fb69d8141e36753fcb862facbe3f9699"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def identity(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD_BLOB, "wrong original manual sign-in helper bytes")
    anchor = b"            return char.lower()"
    replacement = """            # The Chinese IME may emit full-width letters at this prompt.
            # Only this two-key menu is normalized, never URL or auth data.
            return char.translate(str.maketrans("ＱｑＲｒ", "QqRr")).lower()""".encode("utf-8")
    check(raw.count(anchor) == 1, "ambiguous console key change")
    data = raw.replace(anchor, replacement, 1)
    check(blob(data) == NEW_BLOB and identity(data)["sha256"] == NEW_SHA, "wrong candidate helper bytes")
    return data


class ControlledConsole(io.StringIO):
    def __init__(self, validate_url, phases):
        super().__init__()
        self.validate_url = validate_url
        self.phases = phases
        self.pending = deque()
        self.served = []
        self.attempts = []
        self.retries = 0
        self.canceled = 0

    def isatty(self):
        return True

    def write(self, fragment):
        # Keep no raw console text or URL. The only output is a redacted
        # result from the test's original parent after the mock is restored.
        if fragment.startswith("https://"):
            self.validate_url(fragment)
            self.attempts.append(hashlib.sha256(fragment.encode("ascii")).digest())
        elif fragment.startswith("等待官方本机回调"):
            check(not self.pending and self.phases, "unexpected authorization wait or missed prior key")
            self.pending.extend(self.phases.popleft())
        elif fragment.startswith("已结束上次登录"):
            self.retries += 1
        elif fragment.startswith("已取消官方账号登录"):
            self.canceled += 1
        return len(fragment)

    def one_key(self):
        key = self.pending.popleft()
        self.served.append(key)
        return key


def qualify(root, *, mode):
    helper = runpy.run_path(str(root / PRODUCT))
    native_main = helper["main"]
    native_scope = native_main.__globals__
    real_attempt = native_scope["login_attempt"]
    real_key = native_scope["console_key"]
    executable = root / "cores/codex/codex.exe"
    children = []
    phases = {"original": (("Ｒ", "r"), ("Ｑ", "q")),
              "candidate-upper": (("Ｒ",), ("Ｑ",)),
              "candidate-lower": (("ｒ",), ("ｑ",))}[mode]
    console = ControlledConsole(helper["authorization_url"], deque(phases))
    crt = SimpleNamespace(kbhit=lambda: bool(console.pending), getwch=console.one_key)

    def bounded_attempt(command, display):
        return real_attempt(command, display, key=real_key, startup_timeout=30, login_timeout=12)

    def original_child(command, **kwargs):
        check(command == [str(executable), "app-server", "--listen", "stdio://"], "unexpected original child")
        process = subprocess.Popen(command, **kwargs)
        children.append(process)
        return process

    controlled_child = SimpleNamespace(Popen=original_child, CREATE_NO_WINDOW=subprocess.CREATE_NO_WINDOW,
                                       TimeoutExpired=subprocess.TimeoutExpired, SubprocessError=subprocess.SubprocessError)
    setup = Path(os.environ["RUNNER_TEMP"]).resolve()
    with tempfile.TemporaryDirectory(prefix="ai-original-no-account-", dir=setup) as temp:
        # Keep all spawned activity inside a second disposable tree. No client
        # uses a shared runner account, a real credential or an external API.
        profiles = Path(temp)
        scopes = {k: profiles / k for k in ("CODEX_HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP")}
        for dst in scopes.values():
            dst.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in
               ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "OS", "PROCESSOR_ARCHITECTURE")}
        env.update({k: str(v) for k, v in scopes.items()})
        env.update(HOME=str(scopes["USERPROFILE"]), PATH=str(Path(os.environ["SystemRoot"]) / "System32"),
                   HTTPS_PROXY="http://127.0.0.1:1", HTTP_PROXY="http://127.0.0.1:1")
        cwd = Path.cwd()
        try:
            os.chdir(profiles)
            with (patch.dict(os.environ, env, clear=True),
                  patch.dict(native_scope, {"subprocess": controlled_child, "login_attempt": bounded_attempt}),
                  patch.dict(sys.modules, {"msvcrt": crt}),
                  patch.object(sys.stdin, "isatty", return_value=True),
                  patch.object(sys, "stdout", console)):
                rc = native_main(str(executable))
            check(rc == 130 and len(console.attempts) == 2 and console.attempts[0] != console.attempts[1]
                  and console.retries == console.canceled == 1 and list(console.pending) == []
                  and console.served == [key for phase in phases for key in phase],
                  "native auth attempt and expected keys mismatch")
            check(len(children) == 2 and all(p.poll() is not None for p in children) and
                  not list(profiles.rglob("auth.json")), "cancellation left a native child or created credentials")
        finally:
            os.chdir(cwd)
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)
    print(f"PASS {mode}: controlled Windows CRT keys; two distinct local original Codex authorization challenges, "
          "returned 130 and released both original children without credentials", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="codex-native-manual-ime-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, archive = base / "便携登录", base / "original.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: identity(template),
                                              CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        path = root / PRODUCT
        check(owner() == OLD_OWNER and blob(path.read_bytes()) == OLD_BLOB, "wrong baseline")
        qualify(root, mode="original")
        data = candidate(path.read_bytes())
        path.write_bytes(data)
        files[PRODUCT] = identity(data)
        qualify(root, mode="candidate-upper")
        qualify(root, mode="candidate-lower")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={identity(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={identity(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; authentic Windows local authorization, controlled CRT input, no account or artifact",
              flush=True)


if __name__ == "__main__":
    main()
