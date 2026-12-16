"""Readable, non-replaceable Google preferences: explain and retry without restart."""
from contextlib import contextmanager
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "345ea13b791cf8d2d0dd42d462d0b11907d39e94524ddc3c22c0b379744dd2e6"
OLD = "12a0d33ea5476da02fd8c75556223990943aba84"
NEW = "2f812ad727dd725a1414ac660a5124a2758a4519"
EDIT = json.loads(r'''["            os.replace(name, path)\n        finally:\n            Path(name).unlink(missing_ok=True)","            try:\n                os.replace(name, path)\n            except OSError as exc:\n                if isinstance(exc, PermissionError) or getattr(exc, \"winerror\", None) in (5, 32, 33):\n                    raise PortableError(\"Google 设置暂时无法保存：menu.json 可能正被占用或没有写入权限。\"\n                                        \"原设置未替换；释放文件或检查权限后可在此菜单重试。[AGY-PREFS-SAVE]\") from None\n                raise\n        finally:\n            Path(name).unlink(missing_ok=True)"]''')
PREFS = {"model": "inert-saved-model", "effort": "", "mode": "plan",
         "proxy": "http://127.0.0.1:1", "workspace": ".", "screen": "default"}


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(code):
    check(blob(code) == OLD, "original preference adapter differs")
    a, b = (x.encode() for x in EDIT)
    check(code.count(a) == 1, "save error anchor differs")
    fixed = code.replace(a, b, 1)
    check(blob(fixed) == NEW, "preference adapter candidate differs")
    return fixed


@contextmanager
def read_handle_without_delete_share(tools, path):
    from ctypes import wintypes as w
    k = tools["k"]
    create = k.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    file = create(str(path), 0x80000000, 3, None, 3, 0, None)
    check(file != w.HANDLE(-1).value, "Windows refused the fixture read handle")
    try:
        yield
    finally:
        k.CloseHandle(file)


def choose_proxy(t):
    t.send("1")
    t.need("本地代理（仅 Google CLI")
    t.send("2")
    t.need("端口或完整代理地址")
    t.send("11993")


def trial(root, host, tools, *, changed, witness):
    env = tools["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    pref = root / "antigravity/home/menu.json"
    pref.parent.mkdir(parents=True, exist_ok=True)
    initial = json.dumps(PREFS).encode()
    pref.write_bytes(initial)
    with tools["Console"](root, env, columns=330, codepage=950 if changed else 936) as t:
        t.need("AI Portable")
        t.send("G")
        t.need("本地代理：" + PREFS["proxy"])
        t.need("回车=开始会话")
        with read_handle_without_delete_share(tools, pref):
            check(pref.read_bytes() == initial, "test file is not readable under the held handle")
            choose_proxy(t)
            markers = ("无法启动 Google CLI 或保存设置", "[AGY-PREFS-SAVE]", "本地代理：http://127.0.0.1:11993")
            got, _ = t.need_one(markers, timeout=35)
            check(got == markers[int(changed)], "unexpected real Windows preference write result")
            t.need("回车=开始会话")
            check(pref.read_bytes() == initial and not list(pref.parent.glob(".menu-*.tmp")),
                  "failed replacement changed the original or left a staged temp file")
            check(tools["held"](root / ".antigravity.instance.lock"), "Google settings menu closed after save error")
        choose_proxy(t)
        t.need("本地代理：http://127.0.0.1:11993")
        t.need("回车=开始会话")
        modified = pref.read_bytes()
        check(json.loads(modified) == {**PREFS, "proxy": "http://127.0.0.1:11993"},
              "same-window retry changed unrelated preferences")
        check(b"https://accounts.google.com/" not in t.text and b"[AGY-AUTH-" not in t.text,
              "local settings path entered Google authentication")
        t.send("0")
        t.need("AI Portable")
        t.send("0")
        t.finish()
    check(not tools["held"](root / ".antigravity.instance.lock") and pref.read_bytes() == modified
          and not list(pref.parent.glob(".menu-*.tmp")) and witness.is_file()
          and witness.read_bytes() == b"test-only inert local sentinel" and not list(host.iterdir()),
          "recoverable save error or retry touched unrelated files, lock or inert auth slot")
    print(f"GOOGLE_LOCKED_PREFS candidate={changed} held_write_error="
          f"{'specific' if changed else 'generic'} original_retained=True temp_left=False "
          f"same_window_retry=ok no_login=True", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-google-save-lock-", dir=os.environ["RUNNER_TEMP"]) as t:
        base = Path(t).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        product = root / PRODUCT
        before = product.read_bytes()
        check(blob(before) == OLD and owner() == OWNER, "original portable package changed")
        witness = root / "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token"
        witness.parent.mkdir(parents=True, exist_ok=True)
        check(not witness.exists(), "test fixture credential slot collision")
        witness.write_bytes(b"test-only inert local sentinel")
        trial(root, host, tools, changed=False, witness=witness)
        fixed = candidate(before)
        product.write_bytes(fixed)
        files[PRODUCT] = item(fixed)
        trial(root, host, tools, changed=True, witness=witness)
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(fixed)} sha256={item(fixed)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=WINDOWS_PREFS_RECOVERY_FIX; genuine BAT and NTFS; no user account", flush=True)


if __name__ == "__main__":
    main()
