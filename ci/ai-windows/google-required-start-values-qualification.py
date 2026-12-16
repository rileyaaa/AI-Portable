"""Check Google CLI option diagnostics before asking for an account on Windows."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "ea106042288077ca63daca20167019094d32dfeaea144918406ee4ab8fcd590a"
OLD = "83c2cacfb7444fa20fcf373775dec5a566df7b42"
NEW = "c58552422bdf94aebbe81c0d11a629b4f7ebd001"
NEW_SHA = "58c2d22349810a1a2bc5278640c445ce31c3d0add69d4def166ff8fa4ede1a60"
EDITS = json.loads(r'''[["MANAGED_FLAGS = {\"--project\", \"--log-file\", \"--settings\", \"--add-dir\", \"--json-schema\"}","MANAGED_FLAGS = {\"--project\", \"--log-file\", \"--settings\", \"--add-dir\", \"--json-schema\"}\n# These documented launch selections have mandatory values. Diagnose a\n# trailing bare option before offering Google sign-in, not after it.\nREQUIRED_START_VALUES = {\"--conversation\", \"--model\", \"--effort\", \"--mode\"}"],["            if i == len(args):\n                if name not in MANAGED_FLAGS:\n                    break\n                raise PortableError(f\"{name} 缺少参数。\")","            if i == len(args):\n                if name in REQUIRED_START_VALUES:\n                    raise PortableError(f\"{name} 缺少参数。请先补齐再启动 Google CLI。[AGY-OPTION-VALUE]\")\n                if name not in MANAGED_FLAGS:\n                    break\n                raise PortableError(f\"{name} 缺少参数。\")"]]''')
FLAGS = ("--conversation", "--model", "--effort", "--mode")
MISSING = b"[AGY-OPTION-VALUE]"
SIGNED_OUT = "尚未登录，请在 Antigravity 菜单中登录 Google。".encode()


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected Google adapter")
    s = raw.decode("utf-8")
    for a, b in EDITS:
        check(s.count(a) == 1, "start value anchor changed")
        s = s.replace(a, b, 1)
    data = s.encode()
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "candidate value validation differs")
    return data


def call(argv, *, cwd, env):
    result = subprocess.run(list(map(str, argv)), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return result.returncode, result.stdout + result.stderr


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-start-values-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, native, archive = base / "便携", base / "unrelated", base / "offline-native", base / "existing-public.zip"
        host.mkdir()
        native.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = root / PRODUCT
        old = product.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "original portable package differs")
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        pref = root / "antigravity/home/menu.json"
        pref.parent.mkdir(parents=True, exist_ok=True)
        prefs = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
        pref.write_bytes(prefs)
        direct = [helpers["CMD"], "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"]
        agy = root / "cores/antigravity/agy.exe"
        native_env = helpers["fixture_environment"](native)
        native_env.pop("OPENAI_API_KEY", None)
        native_env.update(PATH=os.environ["SystemRoot"] + r"\System32", GEMINI_HOME=str(native / ".gemini"),
                          AGY_CLI_DISABLE_AUTO_UPDATE="true", AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1",
                          NO_COLOR="1", TERM="dumb", HTTPS_PROXY="http://127.0.0.1:1",
                          ALL_PROXY="http://127.0.0.1:1")
        for flag in FLAGS:
            native_exit, official = call([agy, flag], cwd=native, env=native_env)
            body = official.lower()
            check(native_exit != 0 and flag.encode() in body and re.search(
                rb"missing|required|expects?|requires?|needs?|argument|no value", body),
                f"pinned official parser has different semantics: flag={flag} rc={native_exit}; "
                f"flag_named={flag.encode() in body}")
            rc, output = call([*direct, flag], cwd=root, env=env)
            check(rc == 1 and SIGNED_OUT in output and MISSING not in output,
                  f"original did not misdiagnose missing value as signed-out: flag={flag} rc={rc}")
            print(f"GOOGLE_START_VALUE baseline flag={flag} native=missing_value wrapper=sign_in_requested", flush=True)

        data = candidate(old)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        for flag in FLAGS:
            rc, output = call([*direct, flag], cwd=root, env=env)
            check(rc == 2 and MISSING in output and flag.encode() in output and SIGNED_OUT not in output,
                  f"candidate did not explain missing value before sign-in: flag={flag} rc={rc}")
            print(f"GOOGLE_START_VALUE candidate flag={flag} rc=2 missing_value_before_auth", flush=True)
        rc, output = call([*direct, "--mode", "plan"], cwd=root, env=env)
        check(rc == 1 and SIGNED_OUT in output and MISSING not in output,
              "valid explicit setting did not reach existing Google sign-in rules")
        rc, output = call([*direct, "--version"], cwd=root, env=env)
        check(rc == 0 and b"1.5.29" in output and MISSING not in output,
              "candidate no longer prints genuine native version")
        check(pref.read_bytes() == prefs and not list(pref.parent.rglob("*oauth-token*"))
              and not list(native.rglob("*oauth-token*")) and not list(host.iterdir()),
              "test altered preferences or produced account/host state")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; real Google parser and Windows BAT, redirected input with no login", flush=True)


if __name__ == "__main__":
    main()
