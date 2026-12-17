"""Check the stock Windows CLI's stream input never triggers portable interactive login."""

import hashlib
import json
import msvcrt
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
OWNER = "61d89dfdcc7aa140b4926f5b8fc9c57069d3f3380c412b841ac043c88c1a174d"
OLD = "41e2d7653f283b7083e815f541bad254b0e68ba0"
OLD_MENU = "c572962b7540ed8972b5bd0ce7b9fba15e716c49"
NEW = "76cfbf5483c590c52515147b2fcbd2085e789fea"
EDITS = json.loads(r'''[["def requests_quick_resume(args):","def requests_headless(args):\n    options, _ = option_tokens_and_command(args)\n    input_format = \"\"\n    # The scanner recognizes real option boundaries, but keeps separate values\n    # opaque. Read the value from argv only for the official stream input flag.\n    index = 0\n    for token in options:\n        name, separator, value = token.partition(\"=\")\n        if name in PRINT_FLAGS:\n            return True\n        end = index + 1\n        if not separator and name in VALUE_FLAGS:\n            value = args[end] if end < len(args) else \"\"\n            end += 1\n        if name == \"--input-format\":\n            input_format = value\n        index = end\n    return input_format == \"stream-json\"\n\n\ndef requests_quick_resume(args):"],["if interactive_display and \"--settings\" not in flags and not flags & PRINT_FLAGS:","if interactive_display and \"--settings\" not in flags and not requests_headless(args):"],["interactive = not quiet and position is None and not flags & (HELP_FLAGS | PRINT_FLAGS) and interactive_console()","interactive = (not quiet and position is None and not flags & HELP_FLAGS\n                       and not requests_headless(args) and interactive_console())"],["interactive = position is None and not flags & (HELP_FLAGS | PRINT_FLAGS) and interactive_console()","interactive = (position is None and not flags & HELP_FLAGS\n                       and not requests_headless(args) and interactive_console())"]]''')
SIGNED_OUT = "尚未登录，请在 Antigravity 菜单中登录 Google。".encode()
WRAPPER_LOGIN = "复制下方完整网址".encode()
STREAM = ("--input-format", "stream-json", "--output-format", "stream-json")
ALIAS = ("--input-format=stream-json", "--output-format=stream-json")


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD_MENU, "original Google menu bytes differ")
    s = raw.decode("utf-8")
    for before, after in EDITS:
        check(s.count(before) == 1, "stream input source anchor differs")
        s = s.replace(before, after, 1)
    data = s.encode()
    check(blob(data) == NEW, "candidate Google menu bytes differ")
    return data


def owned(root, host, scenario):
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    k = win["k"]
    env = win["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    cp = int(scenario.split("-")[-1])
    check(k.SetConsoleCP(cp) and k.SetConsoleOutputCP(cp), "set owned console codepages")
    display = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    keyboard = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    proc = None
    is_control = scenario.startswith("before-") or scenario.startswith("text-")
    expected = WRAPPER_LOGIN if is_control else SIGNED_OUT
    try:
        win["standalone_console_width"](win["Handle"](msvcrt.get_osfhandle(display)), 92)
        args = STREAM if scenario.startswith(("before-", "separate-")) else ALIAS
        if scenario.startswith("text-"):
            args = ("--input-format", "text")
        proc = subprocess.Popen([str(win["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", *args],
                                cwd=root, env=env, stdin=keyboard, stdout=display, stderr=display)
        deadline = time.monotonic() + 40
        observed = False
        while time.monotonic() < deadline:
            page = win["visible_console"]()
            if not is_control:
                check(WRAPPER_LOGIN not in page and b"accounts.google.com/" not in page,
                      f"unexpected interactive authorization: {scenario}")
            if expected in page:
                observed = True
                if is_control:
                    break
            if proc.poll() is not None:
                break
            time.sleep(.16)
        check(observed, f"owned console did not show the expected fixed route: {scenario}; rc={proc.poll()}")
        if not is_control:
            check(proc.wait(timeout=8) == 1, "signed-out headless launch should return predictable status")
        print(f"GOOGLE_STREAM_INPUT {scenario} action={'interactive_link_prompt' if is_control else 'signed_out_rc_1_no_prompt'}", flush=True)
    finally:
        os.close(keyboard)
        os.close(display)
        if proc is not None and proc.poll() is None:
            stopped = subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"),
                                      "/pid", str(proc.pid), "/t", "/f"], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            check(stopped.returncode == 0, "stop disposable console tree")
            proc.wait(timeout=10)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="google-stream-input-", dir=os.environ["RUNNER_TEMP"]) as temp:
        base = Path(temp).resolve()
        root, host, native, archive = base / "便携", base / "host-sentinel", base / "native", base / "existing-public.zip"
        host.mkdir()
        native.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OWNER and blob((root / "run-ai.ps1").read_bytes()) == OLD, "wrong real input package")
        core = root / "cores/antigravity/agy.exe"
        native_env = win["fixture_environment"](native)
        native_env.pop("OPENAI_API_KEY", None)
        native_env.update(PATH=str(Path(os.environ["SystemRoot"]) / "System32"), GEMINI_HOME=str(native / ".gemini"),
                          NO_COLOR="1", TERM="dumb", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
                          AGY_CLI_DISABLE_AUTO_UPDATE="true", AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1")
        help_result = subprocess.run([str(core), "--help"], cwd=native, env=native_env,
                                     stdin=subprocess.DEVNULL, capture_output=True, timeout=25)
        help_output = help_result.stdout + help_result.stderr
        check(help_result.returncode == 0 and b"--input-format" in help_output and b"stream-json" in help_output,
              "pinned native help does not advertise stream-json input")
        native_run = subprocess.run([str(core), *STREAM], cwd=native, env=native_env,
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=25)
        native_output = native_run.stdout + native_run.stderr
        check(b"unknown flag" not in native_output.lower() and b"accounts.google.com/" not in native_output,
              "pinned core does not accept offline stream startup without an interactive prompt")
        print(f"GOOGLE_STREAM_INPUT native_help=advertised native_eof_rc={native_run.returncode} no_url", flush=True)

        prefs = root / "antigravity/home/menu.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs_raw = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"always"}'
        prefs.write_bytes(prefs_raw)
        product = root / PRODUCT
        data = candidate(product.read_bytes())

        def launch(scenario):
            trial = subprocess.run([sys.executable, "-I", "-B", str(HERE), str(root), str(host), scenario],
                                   stdin=subprocess.DEVNULL, capture_output=True, creationflags=subprocess.CREATE_NEW_CONSOLE,
                                   timeout=65)
            check(trial.returncode == 0,
                  f"owned console {scenario} failed: {trial.stderr.decode('utf-8', 'replace')[-1200:]}")
            print(trial.stdout.decode("utf-8", "replace").strip(), flush=True)
            check(not win["held"](root / ".antigravity.instance.lock"), "portable provider lock remained held")

        launch("before-950")
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        launch("separate-950")
        launch("equals-936")
        launch("text-936")
        m = runpy.run_path(str(product), run_name="portable_under_test")
        headless = m["requests_headless"]
        check(not headless(["-i", "--input-format=stream-json"]) and not headless(["--", "--input-format=stream-json"])
              and not headless(["--input-format=stream-json", "--input-format", "text"])
              and headless(["--print", "fixture"]) and headless(list(STREAM)),
              "explicit stream detection treated opaque input or later flags incorrectly")
        cfg = m["Preferences"](screen="always")
        check("--settings" not in m["session_args"](list(STREAM), cfg, interactive_display=True)
              and "--settings" in m["session_args"](["--input-format", "text"], cfg, interactive_display=True),
              "headless session picked up interactive display switches")
        check(prefs.read_bytes() == prefs_raw and not list(prefs.parent.rglob("*oauth-token*"))
              and not list(native.rglob("*oauth-token*")) and not list(host.iterdir()),
              "test changed preference, created account state, or wrote into host sentinel")
        rendered = pack["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                        lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; real Windows native help and launcher, no account or artifact", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 4:
        owned(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    else:
        main()
