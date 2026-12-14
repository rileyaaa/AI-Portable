"""Verify the built CLI, then use the actual BAT and manual-login helper.

The workspace never receives a new client. Only a fresh runner-temp fixture
pins this build. No provider URL is fetched, printed or passed to a browser.
"""
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import queue
import re
import runpy
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit


REPO = Path(__file__).resolve().parents[2]
EXE = "cores/codex/codex.exe"
MANIFEST = "cores/codex/runtime-manifest.json"
STOCK = "93964f27dbf1e66e88abb933a8dc31e8e8985228ed3a12d001edff8753d082c2"
MANIFEST_HASH = "6e75e2c41a09d81eae6f4c693fd94aebdce57ee0c73127a884766e8791da278a"
FLAG = "CODEX_PORTABLE_MANUAL_LOGIN"
VERSION = b"0.177.3"


class FixtureError(RuntimeError):
    pass


def check(value, note):
    if not value:
        raise FixtureError(note)


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fixture(root, built):
    # Do not change the pinned executable, launcher, LFS files or manifest
    # in the checkout. First run with unchanged pins and require rejection.
    root.mkdir()
    check(digest(REPO / MANIFEST) == MANIFEST_HASH, "release manifest changed")
    manifest = json.loads((REPO / MANIFEST).read_bytes())
    check(manifest["files"][EXE]["sha256"].lower() == STOCK, "unexpected original pin")
    with built.open("rb") as stream:
        check(stream.read(2) == b"MZ", "missing DOS header")
        stream.seek(60)
        stream.seek(int.from_bytes(stream.read(4), "little"))
        check(stream.read(6) == b"PE\x00\x00\x64\x86", "not Windows x64")
    candidate = digest(built)
    check(candidate != STOCK, "expected distinct CLI build")
    for name, info in manifest["files"].items():
        out = root / name
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(built if name == EXE else REPO / name, out)
        check(digest(out) == (candidate if name == EXE else info["sha256"].lower()), "runtime file mismatch")
    (root / "cores/codex/codex-resources").mkdir(exist_ok=True)
    for name in ("启动AI.bat", "run-ai.ps1", "env.ps1", "run-codex.ps1", MANIFEST,
                 "tool/portable-process.ps1", "tool/portable-extension-toml.py", "tool/codex-manual-login.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, root / name)
    # The login helper uses the package's embedded Python standard library.
    runtime = root / "tool/python"
    runtime.mkdir()
    for path in (REPO / "tool/python").iterdir():
        if path.is_file():
            shutil.copyfile(path, runtime / path.name)
    check(all((runtime / f).is_file() for f in ("python.exe", "python314.dll", "python314.zip")), "Python missing")
    print(f"Test-only CLI PE x64 SHA256={candidate}", flush=True)
    return candidate


def pin_fixture(root, candidate):
    manifest = json.loads((root / MANIFEST).read_bytes())
    manifest["files"][EXE] = {"sha256": candidate, "upstream_path": "test-only-source-build"}
    manifest["release"] = "test-only; not a release"
    manifest["archive"] = manifest["archive_sha256"] = None
    (root / MANIFEST).write_bytes(json.dumps(manifest, sort_keys=True).encode())
    launch = root / "run-codex.ps1"
    code = launch.read_bytes()
    for old, new in ((STOCK, candidate), (MANIFEST_HASH, digest(root / MANIFEST))):
        pin = old.upper().encode()
        check(code.count(pin) == 1, "unexpected launcher pin")
        code = code.replace(pin, new.upper().encode())
    launch.write_bytes(code)
    # An explicit setting inside the fixture, not a host-inherited override.
    with (root / "env.ps1").open("ab") as out:
        out.write(f'\r\n$env:{FLAG} = "1"\r\n'.encode())


def invoke(args, expected, *markers, cwd, env):
    proc = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    check(proc.returncode == expected and all(marker in proc.stdout for marker in markers),
          f"unexpected {args[0].name} {args[-1]} result: exit {proc.returncode}; output withheld")


def manual_attempt(exe, home, env, validate, seen):
    # Never allow the default opener here. Only read the local link; never
    # visit it or send credentials. Cancel through the server's own route.
    check(env.get(FLAG) == "1" and not (home / "auth.json").exists(), "not a fresh manual test")
    with subprocess.Popen([exe, "login"], cwd=home, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as child:
        lines = queue.Queue()

        def sink():
            for line in child.stderr:
                lines.put(line.rstrip(b"\r\n"))
            lines.put(None)

        reader = threading.Thread(target=sink, daemon=True)
        reader.start()
        try:
            end = time.monotonic() + 40
            manual = False
            while True:
                line = lines.get(timeout=max(0, end - time.monotonic()))
                check(line is not None, "native link missing")
                if line == b"Open this URL in your browser to authenticate:":
                    manual = True
                if line.startswith(b"https://"):
                    break
            check(manual, "manual prompt missing")
            url = validate(line.decode("ascii"))
            params = parse_qs(urlsplit(url).query, strict_parsing=True)
            for key in ("state", "code_challenge"):
                value = params[key][0]
                check(re.fullmatch(r"[a-zA-Z0-9_-]{43}", value) and value not in seen, "reused or incomplete link")
                seen.add(value)
            redirect = urlsplit(params["redirect_uri"][0])
            check(redirect.hostname == "127.0.0.1" and redirect.port in (1455, 1457), "unexpected callback")
            conn = HTTPConnection("127.0.0.1", redirect.port, timeout=5)
            try:
                conn.request("GET", "/cancel", headers={"Connection": "close"})
                response = conn.getresponse()
                check(response.status == 200 and response.read() == b"Login cancelled", "cancellation refused")
            finally:
                conn.close()
            check(child.wait(timeout=15) == 1, "unexpected cancellation result")
            check(not (home / "auth.json").exists(), "unexpected sign-in")
        finally:
            if child.poll() is None:
                child.terminate()
            reader.join(timeout=5)


def run_case(work, env, target, name):
    # Test binaries and terminal output never leave the runner. Capture even
    # failures in memory: Rust assertions may otherwise echo fixture values.
    candidates = list((work / "ct/debug/deps").glob(f"{target}-*.exe"))
    check(len(candidates) == 1, f"ambiguous {target} test target")
    proc = subprocess.run([candidates[0], "--exact", name, "--test-threads=1", "--nocapture"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          cwd=work / "empty", env=env, timeout=100)
    output = proc.stdout
    line = re.search(rb"([a-z_]+\.rs):(\d+):\d+", output)
    where = " at " + b":".join(line.groups()).decode("ascii") if line else ""
    check(proc.returncode == 0 and b"1 passed; 0 failed; 0 ignored" in output
          and b"skipping test" not in output.lower(), f"failed or skipped: {name}{where}")
    print(f"PASS {name}", flush=True)


def lifecycle(work, root, bat, isolated, original):
    # Device authorization is the only native CLI path with an upstream
    # loopback issuer option. Test the browser callback at the library seam,
    # never rewrite or intercept the production issuer.
    isolated.update(RUNNER_TEMP=str(work.parent), GITHUB_ACTIONS="true", NO_PROXY="127.0.0.1,localhost")
    for test in (
        "login_server_e2e::end_to_end_login_flow_persists_auth_json",
        "login_server_e2e::oauth_access_denied_unknown_reason_uses_generic_error_page",
        "auth_refresh::refreshes_token_when_access_token_is_expired",
        "auth_refresh::auth_reloads_disk_auth_without_calling_expired_refresh_token",
        "auth_refresh::refresh_token_preserves_credentials_on_refresh_failure",
    ):
        run_case(work, isolated, "all", "suite::" + test)
    run_case(work, isolated, "portable_lifecycle", "local_expiry_cycle")
    print("PASS CLI: synthetic device approval, forced expiry, replacement and consumer reload", flush=True)

    # Simulate an upgrade: an unclassified old account and a distinct,
    # previously committed browser snapshot. No credential is sent to Google.
    home = root / "home"
    home.mkdir()
    active = home / "auth.json"
    browser = home / "auth-browser.json"
    legacy = home / "auth-account-json.json"
    marker = home / "auth-transition.block"
    provider = work / "provider-home"
    shutil.copyfile(provider / "first.json", active)
    shutil.copyfile(provider / "auth.json", browser)
    old, new = digest(active), digest(browser)
    check(old != new, "same login twice")
    google = root / "antigravity/home"
    sentinels = [google / "menu.json", google / ".gemini/antigravity-cli/settings.json"]
    for path in sentinels:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(b'{"synthetic":"unchanged"}\n')
    baseline = [digest(path) for path in sentinels]

    def committed():
        check(digest(legacy) == old and digest(browser) == new and not (home / "mode").exists(),
              "account migration or browser snapshot changed")
        check([digest(path) for path in sentinels] == baseline, "independent Google marker changed")

    driver = runpy.run_path(str(REPO / "ci/ai-windows/google-proxy.py"))
    with driver["console"](root, "codex-login") as client:
        try:
            check(marker.is_file() and not active.exists(), "expected pending interactive transition")
            committed()
            invoke([*bat, "--codex", "login", "status"], 2, **original)
            check(marker.is_file() and not active.exists(), "second invocation touched pending login")
            committed()
        finally:
            driver["cancel_codex"](client)

    check(not marker.exists() and digest(active) == old and not list(home.glob("auth.json.invalid-transition-*")),
          "cancellation rollback did not restore the previous record")
    committed()
    invoke([*bat, "--codex", "--version"], 0, VERSION, **original)
    check(digest(active) == old, "re-entry changed active account")
    committed()
    for area in (provider, work / "empty", home, root / "logs"):
        for path in area.rglob("*.log*"):
            if path.is_file():
                content = path.read_bytes()
                check(not any(tag in content for tag in (b"/oauth/authorize?", b"/auth/callback?",
                          b"/codex/device", b"fixture-approval", b"fixture-verifier", b"TEST-ONLY")),
                      "unexpected authorization detail in a disposable log")
    print("PASS BAT: legacy migration, competing invocation blocked, cancellation 130, "
          "lock release and independent profile markers preserved", flush=True)


def main():
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    work = Path(os.environ["PROBE_WORK"]).resolve(strict=True)
    root = work / "test package"
    built = (work / "ct/debug/codex.exe").resolve(strict=True)
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true" and work == temp / "p"
          and built.is_relative_to(work) and not REPO.is_relative_to(work), "disposable Windows runner required")
    check(not any(key.startswith(("OPENAI_", "CODEX_")) for key in os.environ), "expected a clean runner")
    candidate = fixture(root, built)
    home = work / "empty"
    home.mkdir()
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR",
                "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        os.environ[key] = str(home)
    os.environ["AI_ROOT"] = str(root)
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    bat = [cmd, "/d", "/c", "启动AI.bat"]
    original = dict(cwd=root, env=os.environ.copy())
    isolated = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "USERPROFILE", "HOME", "LOCALAPPDATA",
        "APPDATA", "TEMP", "TMP", "TMPDIR", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
    }}
    isolated.update(CODEX_HOME=str(home), PATH=str(cmd.parent), CODEX_PORTABLE_MANUAL_LOGIN="1")
    if os.environ.get("PROBE_TARGET") == "lifecycle":
        pin_fixture(root, candidate)
        lifecycle(work, root, bat, isolated, original)
        check(digest(root / EXE) == candidate and digest(REPO / MANIFEST) == MANIFEST_HASH, "inputs changed")
        return

    invoke([*bat, "--codex", "--version"], 3, STOCK.upper().encode(), candidate.upper().encode(), **original)
    print("PASS stock launcher rejected the test-only CLI", flush=True)
    pin_fixture(root, candidate)
    for args in (["--version"], ["--codex", "--version"]):
        invoke([*bat, *args], 0, VERSION, **original)
    print("PASS candidate pins, original BAT, explicit + legacy arguments", flush=True)

    exe = root / EXE
    direct = dict(cwd=home, env=isolated)
    invoke([exe, "--version"], 0, VERSION, **direct)
    invoke([exe, "login", "--help"], 0, b"--device-auth", b"--with-api-key", **direct)
    validate = runpy.run_path(str(root / "tool/codex-manual-login.py"))["authorization_url"]
    print("PASS native version, device and API login options", flush=True)
    seen = set()
    for attempt in (1, 2):
        invoke([exe, "login", "status"], 1, b"Not logged in", **direct)
        manual_attempt(exe, home, isolated, validate, seen)
        print(f"PASS native manual link {attempt}: full URL, fresh state + PKCE, loopback cancellation", flush=True)
    invoke([exe, "login", "status"], 1, b"Not logged in", **direct)
    # Use only the existing Codex ConPTY path, not the Google proxy fixture.
    driver = runpy.run_path(str(REPO / "ci/ai-windows/google-proxy.py"))
    mode = root / "home/mode"
    before = mode.read_bytes() if mode.is_file() else None
    with driver["console"](root, "codex-login") as client:
        driver["cancel_codex"](client)
    check((mode.read_bytes() if mode.is_file() else None) == before, "cancellation changed mode")
    for name in ("auth.json", "auth-browser.json", "auth-account-json.json", "auth-transition.block"):
        check(not (root / "home" / name).exists(), "cancel changed account state")
    check(digest(exe) == candidate and digest(REPO / MANIFEST) == MANIFEST_HASH, "inputs changed")
    print("PASS interactive package login cancelled (130); still signed out, no account state", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print untrusted provider output, auth URLs, codes or query fields.
        if isinstance(exc, FixtureError):
            print(str(exc), file=sys.stderr)
        trace = exc.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        location = Path(trace.tb_frame.f_code.co_filename).name
        print(f"FAIL CLI fixture: {type(exc).__name__} at {location}:{trace.tb_lineno}", file=sys.stderr)
        sys.exit(1)
