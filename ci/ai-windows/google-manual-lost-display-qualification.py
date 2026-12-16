"""Native Windows Google sign-in: a failed prompt output must not wait for input."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "716a9c65dbf02bd47914ea3e9de7c68bf3fcbf0b419d8f513853e11776c1ec0f"
OLD = "965ca3fe881079b31d42eca1f71e7d9310cc1f52"
NEW = "b87311793665cd0805e1d8a2776b419a51c3a7c6"
NEW_SHA = "048005cb12da25c1a9067109a99522d7076ae6f0bdf5b8bfd34e36127b213ca2"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def digest(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(data):
    before = b"                broken.append(True)\n\n        pump = threading.Thread"
    after = (
        b"                broken.append(True)\n"
        b"                # Authorization cannot finish safely when its prompt is not\n"
        b"                # visible. Stop only this login child rather than holding the\n"
        b"                # Google instance until its full input deadline.\n"
        b"                with contextlib.suppress(OSError):\n"
        b"                    proc.kill()\n\n"
        b"        pump = threading.Thread"
    )
    check(blob(data) == OLD and data.count(before) == 1, "original relay bytes changed")
    result = data.replace(before, after, 1)
    check(blob(result) == NEW and digest(result)["sha256"] == NEW_SHA, "exact candidate relay bytes changed")
    return result


def observe_at_child(root, profile, mode):
    original_settings = runpy.run_path(str(root / PRODUCT))
    google_link = runpy.run_path(str(HERE.with_name("login-probe.py")))["has_google_signin_url"]
    env = dict(os.environ)

    class UnwritableDisplay:
        buffer = bytearray()
        attempted = 0.0

        def write(self, text):
            self.buffer.extend(text.encode("utf-8"))
            check(len(self.buffer) < 32768, "bounded native challenge sample")
            if google_link(bytes(self.buffer), streaming=True):
                self.attempted = time.monotonic()
                self.buffer.clear()
                # Reproduce a console output sink losing its handle exactly
                # when the original official CLI reaches the waiting phase.
                raise BrokenPipeError("fixed fixture output failure")

        def flush(self):
            pass

    sink = UnwritableDisplay()
    launch = original_settings["relay_manual_console"]
    clocks = 5.0 if mode == "old" else 12.0
    try:
        launch([str(root / "cores/antigravity/agy.exe"), "login", "--no-browser"],
               cwd=profile, env=env, timeout=clocks, stream=sink)
    except subprocess.TimeoutExpired:
        cause = "deadline"
    except original_settings["PortableError"] as exc:
        check("[AGY-AUTH-DISPLAY]" in str(exc), "unrelated launch guard fired")
        cause = "display"
    else:
        cause = "ordinary-exit"

    check(sink.attempted, "original signed-out CLI never rendered a full visible authorization challenge")
    delay = time.monotonic() - sink.attempted
    print(json.dumps({"case": mode, "challenge": True, "cause": cause, "delay": round(delay, 3)}), flush=True)


def trial(root, profile, mode):
    profile.mkdir()
    paths = {key: profile / name for key, name in {"HOME": "home", "USERPROFILE": "home", "APPDATA": "roaming",
                                                  "LOCALAPPDATA": "local", "PROGRAMDATA": "data",
                                                  "TEMP": "tmp", "TMP": "tmp"}.items()}
    for dst in set(paths.values()):
        dst.mkdir()
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PROCESSOR_ARCHITECTURE", "GITHUB_ACTIONS"}}
    env.update({k: str(v) for k, v in paths.items()})
    env.update(AGY_CLI_DISABLE_AUTO_UPDATE="true", AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1",
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               PATH=str(Path(os.environ["SystemRoot"]) / "System32"),
               HOMEDRIVE=paths["HOME"].drive, HOMEPATH=str(paths["HOME"])[2:])
    with subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(HERE),
                           "--native-child", str(root), str(profile), mode],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=profile, env=env) as child:
        # Keep the private input open without typing anything. In particular
        # communicate() would close input and let the CLI exit prematurely.
        try:
            rc = child.wait(timeout=24)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)
            raise AssertionError("bounded native test parent would not return") from None
        output = child.stdout.read(512)
        err = child.stderr.read(4096)
    fixed_details = b"[AGY-AUTH-DISPLAY]" in err
    check(rc == 0, f"native {mode} child exited rc={rc}, display-marker={fixed_details}; no raw auth output")
    result = json.loads(output)
    check(set(result) == {"case", "challenge", "cause", "delay"} and result["case"] == mode and result["challenge"],
          "unexpected sanitized native receipt")
    check(not list(profile.rglob("*oauth-token*")), "native test unexpectedly created credentials")
    print(f"NATIVE_PROMPT_SINK case={mode} cause={result['cause']} wait_s={result['delay']}", flush=True)
    return result


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-native-auth-display-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        tmp = Path(tmp).resolve()
        root, archive = tmp / "便携", tmp / "public-existing.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: digest(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        check(owner() == OWNER and blob(product.read_bytes()) == OLD, "old package identity changed")
        before = trial(root, tmp / "original", "old")
        check(before["cause"] == "deadline" and 2.0 < before["delay"] <= 9.0,
              "old wrapper did not continue waiting past the broken output")
        after = candidate(product.read_bytes())
        product.write_bytes(after)
        files[PRODUCT] = digest(after)
        changed = trial(root, tmp / "candidate", "new")
        check(changed["cause"] == "display" and 0 <= changed["delay"] < 2.5
              and changed["delay"] < before["delay"],
              "candidate did not terminate with the display error before the deadline")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = digest(rendered)
        packed = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(after)} sha256={digest(after)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={packed} cleaner={digest(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX: authentic Windows agy manual-login process, controlled display failure, "
              "no actual code/callback, credential, or artifact", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--native-child":
        check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows child only")
        observe_at_child(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        main()
