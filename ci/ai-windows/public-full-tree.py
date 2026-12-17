"""Windows smoke of a disposable byte-equivalent tree using only public inputs.

No candidate archive is uploaded, downloaded or created by this test. The only
archive input is the already published, hash-pinned original public RC.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile


SOURCE = Path(__file__).resolve().parents[2]
PUBLIC_RC = ("https://github.com/rileyaaa/AI-Portable/releases/download/"
             "v0.177.3-portable.1-rc.1/AI-Portable-v0.177.3-portable.1-rc.1-windows-x64.zip")
BASE_SHA256 = "4a452059ce5b5c0c78a7b1d9faab20a9d9b7ff5571b638c10a168e703eea5b82"
BASE_BYTES = 619033067
TREE_SHA256 = "e07750e7425ca57b6ebcadb2cae4373a897f66d2a0704350dae8c3fc405ee7f4"
CLEANER_SHA256 = "3f3e5d5ba5af9e86152c43a2296581479820cdc8d0cfd3a8fafc301447f427b4"
TEMPLATE_BLOB = "c6e48ce2066c69f163ae0024167cb9eef4ce7da9"
PREFIX = "AI-Portable/"
CLEANER = "清理缓存.ps1"
CHUNK = 1 << 20
OVERLAY = {
    "Version_History/AI_API_Get_Models_Cherry_Rules.bat": ("Version_History/AI_API_Get_Models_Cherry_Rules.bat", "391684bd3da2ba364185204480a36df2697063c0"),
    "启动AI.bat": ("启动AI.bat", "74a2115046f343d30487d6b7e16c56e78b523964"),
    "检查隔离.ps1": ("检查隔离.ps1", "39acce72ec60003308aef71d55a9196e2d1fc662"),
    "README.md": ("ci/ai-release/README.md", "d3eaf3a6847bc3c52048889e9c953e610e1b9054"),
    "login-json.ps1": ("login-json.ps1", "3ea5ce6fa6af1041ad0bf4afa070d6749f433608"),
    "run-ai.ps1": ("run-ai.ps1", "41e2d7653f283b7083e815f541bad254b0e68ba0"),
    "run-antigravity.ps1": ("run-antigravity.ps1", "321c3c143ffef180181c4a37a17c9db94edbec70"),
    "run-codex.ps1": ("run-codex.ps1", "b963bae75f34b2da0e38b27853619b581d4e4c1f"),
    "tool/codex-manual-login.py": ("tool/codex-manual-login.py", "5dcdccd87d1cf1cc3f5c565f278d16075aef76f6"),
    "tool/antigravity-skills.py": ("tool/antigravity-skills.py", "914e67372a6eb9c9f34db48cb6c9e3649139658b"),
    "tool/antigravity/menu.py": ("tool/antigravity/menu.py", "76cfbf5483c590c52515147b2fcbd2085e789fea"),
    "tool/antigravity-core.ps1": ("tool/antigravity-core.ps1", "9f03202d031a4f9e21d295711da5ef4915e3c547"),
    "tool/portable-reset.py": ("tool/portable-reset.py", "09768905f5efddf7a547b24ef83cd761cdde8587"),
    "tool/automation/start-browser.ps1": ("tool/automation/start-browser.ps1", "a84097b3a64e35867bb0b30a92ed8aa7336b4fdc"),
    "home/skills/browser-debug/SKILL.md": ("home/skills/browser-debug/SKILL.md", "32f234f1c5a38f529c8339ad54f19bbc265a2ea0"),
}
# Source-authored members added after the original, older public RC.
NEW_OVERLAY = {
    "tool/codex-repair-resume.py": ("tool/codex-repair-resume.py", "1ab861d21f1fab1889a6e72401f837189f6bd0d6"),
    "tool/codex-resolve-resume-title.py": ("tool/codex-resolve-resume-title.py", "b5c667c6787e76838ec1c06d0ce8375d2c5764af"),
}


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def public_source(name, blob):
    # Git checkout may change line endings on Windows. The candidate identity
    # is defined by the exact public committed bytes, not checkout formatting.
    read = subprocess.run(["git", "cat-file", "blob", "HEAD:" + name], cwd=SOURCE,
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    check(read.returncode == 0 and len(read.stdout) <= 1 << 20, f"public source object unavailable: {name}")
    data = read.stdout
    observed = hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
    check(observed == blob, f"changed public source: {name}")
    return data


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        from urllib.parse import urlsplit
        end = urlsplit(newurl)
        check(end.scheme == "https" and end.netloc in
              {"release-assets.githubusercontent.com", "objects.githubusercontent.com"},
              "unexpected public GitHub asset redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_baseline(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), ReleaseRedirect())
    count, end = 0, time.monotonic() + 200
    with opener.open(PUBLIC_RC, timeout=25) as source, path.open("xb") as dst:
        check(source.status == 200, "original public RC HTTP status")
        while chunk := source.read(CHUNK):
            count += len(chunk)
            check(count <= BASE_BYTES and time.monotonic() <= end, "public RC transfer budget")
            dst.write(chunk)


def relative(name):
    parts = name.split("/")
    unsafe = re.compile(r'^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\..*)?$', re.I)
    check(all(part and part not in (".", "..") and not part.endswith((" ", ".")) and
              not re.search(r'[<>:"\\|?*\x00-\x1f]', part) and not unsafe.fullmatch(part) for part in parts),
          "invalid member name in pinned public RC")
    return Path(*parts)


def stage_tree(baseline, root):
    with baseline.open("rb") as stream:
        check(baseline.stat().st_size == BASE_BYTES and hashlib.file_digest(stream, "sha256").hexdigest() == BASE_SHA256,
              "original public RC size or SHA-256 mismatch")
    root.mkdir()
    with zipfile.ZipFile(baseline) as source:
        original = source.infolist()
        names = [i.filename.removeprefix(PREFIX) for i in original]
        check(len(names) == 8723 and len(set(n.casefold() for n in names)) == len(names) and names[-1] == CLEANER,
              "public RC archive tree changed")
        marker = b"# AI_FACTORY_BASE64:"
        clean_old = source.read(PREFIX + CLEANER)
        check(clean_old.count(marker) == 1, "public RC embedded factory inventory missing")
        manifest = json.loads(base64.b64decode(clean_old.split(marker, 1)[1].strip(), validate=True))
        check(set(manifest) == set(names[:-1]) and set(OVERLAY) <= manifest.keys()
              and not set(NEW_OVERLAY) & manifest.keys(), "public factory inventory coverage")
        for info, name in zip(original, names):
            check(info.filename.startswith(PREFIX) and stat.S_ISREG(info.external_attr >> 16), "non-file in pinned public RC")
            target = root / relative(name)
            if name == CLEANER:
                continue
            length, sha = manifest[name][:2]
            check(info.file_size == length, "public RC member size drift")
            target.parent.mkdir(parents=True, exist_ok=True)
            hashed = hashlib.sha256()
            with source.open(info) as member, target.open("xb") as dst:
                while chunk := member.read(CHUNK):
                    hashed.update(chunk)
                    dst.write(chunk)
            check(hashed.hexdigest() == sha, "public RC member digest drift")

    for name, (source_name, blob) in (OVERLAY | NEW_OVERLAY).items():
        data = public_source(source_name, blob)
        record = [len(data), hashlib.sha256(data).hexdigest()]
        if name in manifest and len(manifest[name]) == 3:
            record.append(base64.b64encode(data).decode("ascii"))
        manifest[name] = record
        (root / relative(name)).write_bytes(data)

    payload = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    bootstrap = "\n".join(f"    '{name}' = '{item[1]}'" for name, item in sorted(manifest.items())
                          if name.casefold() in {"tool/portable-reset.py", "tool/python/lib/site-packages/distutils-precedence.pth"}
                          or name.casefold().startswith("tool/python/") and name.count("/") == 2)
    text = public_source(CLEANER, TEMPLATE_BLOB).decode("utf-8-sig")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(payload).hexdigest()),
                          ("# @@BOOTSTRAP@@", bootstrap),
                          ("@@FACTORY_DATA@@", base64.b64encode(payload).decode("ascii"))):
        check(text.count(marker) == 1, "public cleaner template changed")
        text = text.replace(marker, value)
    data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    check(hashlib.sha256(data).hexdigest() == CLEANER_SHA256, "cleaner differs from locally verified offline candidate")
    (root / CLEANER).write_bytes(data)

    files = {name: {"size": item[0], "sha256": item[1]} for name, item in manifest.items()}
    files[CLEANER] = {"size": len(data), "sha256": CLEANER_SHA256}
    seal = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    check(seal == TREE_SHA256, "runner-local tree differs from previously verified offline candidate")
    print(f"PASS all {len(files)} runner-local members match the offline candidate identity; original public RC and exact public source only",
          flush=True)
    return files


def assert_unchanged(root, files):
    for name, value in files.items():
        path = root / relative(name)
        with path.open("rb") as body:
            check(path.stat().st_size == value["size"] and hashlib.file_digest(body, "sha256").hexdigest() == value["sha256"],
                  "an originally shipped file changed after offline smoke")


def windows_test(root, host, files):
    system = Path(os.environ["SystemRoot"]) / "System32"
    cmd = system / "cmd.exe"
    safe_names = {
        "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "COMMONPROGRAMFILES",
        "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "COMPUTERNAME", "USERNAME",
        "OS", "PATH", "PATHEXT",
    }
    env = {key: value for key, value in os.environ.items() if key.upper() in safe_names}
    env.update({key: str(host) for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA",
                "ALLUSERSPROFILE","TEMP","TMP","TMPDIR","CODEX_HOME","CODEX_SQLITE_HOME","GEMINI_HOME",
                "XDG_CACHE_HOME","XDG_CONFIG_HOME","XDG_DATA_HOME","XDG_STATE_HOME","ANTIGRAVITY_PORTABLE_HOME")})
    env.update(HOMEDRIVE=host.drive,HOMEPATH=str(host)[len(host.drive):])

    def run(label, entry, arguments, *markers):
        with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", entry, *arguments], cwd=root, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            try:
                data = child.communicate(timeout=110)[0]
            except subprocess.TimeoutExpired:
                subprocess.run([str(system/"taskkill.exe"), "/pid", str(child.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,timeout=12,check=False)
                raise AssertionError(label + ": Windows timeout") from None
        seen = [marker for marker in markers if marker.encode("utf-8") in data]
        codes = re.findall(rb"\[AGY-[A-Z0-9-]+\]|CLEANUP_STOPPED stage=[A-Z_]+ code=[A-Za-z0-9]+",
                           data)
        check(child.returncode == 0 and len(seen) == len(markers),
              f"{label}: rc={child.returncode}; fixed markers={seen!r}; safe codes={codes[:6]!r}")
        print("PASS " + label, flush=True)

    run("factory preview through shipped BAT", "清理缓存.bat", ("-WhatIf",),
        "CLEANUP_PREVIEW", "共 0 项变更")
    run("full package isolation check through shipped BAT", "检查隔离.bat", ("-PackageOnly",),
        "CODEX_CORE=VERIFIED", "ANTIGRAVITY_CORE=VERIFIED", "SHARED_RUNTIME=OK", "PACKAGE_CHECK=OK",
        "HOST_RESIDUE_SCOPE=NOT_SCANNED")
    run("Antigravity Python/Node/core/shared tools offline check through shipped BAT", "启动AI.bat",
        ("--antigravity", "--antigravity-check"), "ANTIGRAVITY_OFFLINE_CHECK=OK", "ADB_GUARD=", "native=NOT_RUN",
        "PDF_CPP_RUNTIME=MSVCP140_NOT_PINNED")

    assert_unchanged(root, files)
    state = ("home/auth.json","home/auth-browser.json","home/auth-account-json.json",
             "antigravity/home/.gemini/antigravity-cli/antigravity-oauth-token",
             "antigravity/home/.gemini/jetski-standalone-oauth-token")
    check(not any((root / (path + suffix)).exists() for path in state for suffix in ("","-unified","-unified-session")),
          "offline commands created a credential slot")
    check(not list(host.iterdir()), "offline commands wrote to inherited synthetic host paths")
    print("PASS after Windows smoke: all 8723 shipped bytes unchanged, fake host untouched, no login",
          flush=True)


def windows_handoff(root, host, files):
    # Current, complete package with both actual pinned cores. These are
    # authorization-before-credentials tests only: never open a browser, retain
    # raw URLs, feed a code, submit a prompt or simulate signed-in credentials.
    import runpy
    import tomllib

    helpers = runpy.run_path(str(SOURCE / "ci/ai-windows/public-launchers.py"))
    probes = runpy.run_path(str(SOURCE / "ci/ai-windows/login-probe.py"))
    codex_helper = runpy.run_path(str(root / "tool/codex-manual-login.py"))
    Console, held = helpers["Console"], helpers["held"]
    env = helpers["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    env.update(HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")
    gd = root / "antigravity/home"
    gd.mkdir(parents=True, exist_ok=True)
    settings = gd / "menu.json"
    initial = b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"default"}'
    settings.write_bytes(initial)
    opaque = gd / ".gemini/antigravity-cli/antigravity-oauth-token"
    opaque.parent.mkdir(parents=True)
    malformed_fixture = b"[broken local state placeholder; no credential"
    opaque.write_bytes(malformed_fixture)
    codex_lock = root / ".codex-portable.instance.lock"
    google_lock = root / ".antigravity.instance.lock"
    with Console(root, env, columns=256, codepage=65001) as codex:
        codex.need("AI Portable")
        codex.send("1")
        codex.need("请选择登录方式", timeout=90)
        codex.send("3")
        codex.need("是否使用設定檔模型")
        codex.send("2")
        codex.need("請選擇模型 (")
        codex.send("0")  # True upstream default, not the old configured slug or effort.
        codex.need("请选择联网")
        codex.send("1")
        codex.need("请选择是否走本地代理")
        codex.send("1")
        _, sign_in = codex.need_one(["等待官方本机回调"], timeout=90)
        check(probes["has_codex_signin_url"](sign_in, codex_helper), "actual Codex manual URL missing")
        log_config = tomllib.loads((root / "home/config.toml").read_text(encoding="utf-8"))
        check("model" not in log_config and "model_reasoning_effort" not in log_config,
              "official default was overwritten by the generated config")
        check(held(codex_lock), "actual Codex lock not held")
        with Console(root, env, columns=256, codepage=950) as google:
            google.need("AI Portable")
            google.send("2")
            google.need("[AGY-AUTH-STATUS]")
            google.need("Google 设置")
            check(held(google_lock) and held(codex_lock), "different providers must not share an exclusive lock")
            check(b"https://accounts.google.com/" not in google.text and opaque.read_bytes() == malformed_fixture and
                  settings.read_bytes() == initial, "protected unknown Google state was changed or re-authorized")
            google.send("0")
            google.need("AI Portable")
            google.send("0")
            google.finish()
        check(not held(google_lock) and held(codex_lock), "leaving Google settings affected Codex")
        opaque.unlink()  # This test owns the inert placeholder; never touch a user's state.
        print("PASS full Windows package: unknown Google state stays intact and does not block Codex; Codex official default omits model and effort", flush=True)

        with Console(root, env, columns=512, codepage=950) as google:
            google.need("AI Portable")
            google.send("2")
            google.need("复制下方完整网址")
            google.need_google_link(probes["has_google_signin_url"])
            check(held(google_lock) and held(codex_lock), "original programs not concurrently in pre-auth")
            with codex.cv:
                codex.mark = len(codex.text)
            os.write(codex.keys, b"q")
            codex.need("已取消官方账号登录")
            codex.need("AI Portable")
            check(not held(codex_lock) and held(google_lock), "cancelling Codex affected the waiting Google program")
            codex.send("0")
            codex.finish()
            cancelled = google.interrupt_manual_login()
            check(cancelled == "adapter cancel receipt", "Google did not report cancellation")
        print("PASS full Windows package: original healthy Google and Codex reach manual authorization in independent windows; cancellation remains isolated", flush=True)

    # The waiting Google process has been closed via its own disposable console.
    until = time.monotonic() + 10
    while held(google_lock) and time.monotonic() < until:
        time.sleep(.1)
    check(not held(google_lock) and not held(codex_lock) and settings.read_bytes() == initial,
          "provider cleanup changed settings or retained a lock")
    check(not list(gd.rglob("*oauth-token*")) and
          not any((root / name).exists() for name in ("home/auth.json", "home/auth-browser.json", "home/auth-account-json.json")),
          "pre-auth test produced actual credential files")
    check(not list(host.iterdir()), "full package wrote outside to inherited synthetic host paths")
    assert_unchanged(root, files)
    print("PASS full Windows handoff: all 8723 shipped contents unchanged; no account state, no private input or model response", flush=True)


def main():
    hosted = os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
    if hosted:
        check(sys.argv[1:] in ([], ["--handoff"]), "hosted lane must use the pinned original public release")
    else:
        check(os.name != "nt" and len(sys.argv) == 2, "local staging-only proof requires an existing public archive")
    with tempfile.TemporaryDirectory(prefix="portable-public-tree-", dir=os.environ.get("RUNNER_TEMP")) as owned:
        scratch = Path(owned).resolve()
        root, host = scratch / "AI Portable 全包驗收", scratch / "inherited-host"
        host.mkdir()
        if hosted:
            baseline = scratch / "published-base.zip"
            download_baseline(baseline)
        else:
            baseline = Path(sys.argv[1]).resolve()
        files = stage_tree(baseline, root)
        if hosted:
            (windows_handoff if sys.argv[1:] == ["--handoff"] else windows_test)(root, host, files)
        else:
            assert_unchanged(root, files)
            print("PASS local staging tests only; no Windows programs invoked", flush=True)
    check(not scratch.exists(), "owned temporary files not reclaimed")
    print("PASS runner-local full-tree working files reclaimed; no artifact or release", flush=True)


if __name__ == "__main__":
    main()

