"""Exercise the shipped BATs in the relocated CI package, without an account."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import base64
import hashlib
import json
import os
import re
import stat
import struct
import subprocess
import tempfile
import uuid
import zipfile

root = Path(os.environ["AI_ROOT"])
cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"


def run(entry, option, *markers, success=True):
    p = subprocess.run([str(cmd), "/d", "/v:off", "/c", entry, option], cwd=root,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=90)
    for marker in markers:
        if marker.encode() not in p.stdout:
            raise AssertionError(f"{option} missing {marker}, exit={p.returncode}")
    if (p.returncode == 0) != success:
        raise AssertionError(f"{option} unexpected exit={p.returncode}")
    return p.stdout


if (root / "启动Codex-维护模式.bat").exists():
    raise AssertionError("retired launcher shipped")
os.environ["CODEX_PORTABLE_MAINTENANCE_LAUNCHER"] = "1"
run("启动AI.bat", "--portable-maintenance", success=False)
del os.environ["CODEX_PORTABLE_MAINTENANCE_LAUNCHER"]
for option, scope in (("-PackageOnly", "NOT_SCANNED"), ("-ScanHostResidue", "KNOWN_PATHS_ONLY")):
    report = run("检查隔离.bat", option, "HOST_RESIDUE_SCOPE=" + scope, "HOST_WRITE_MONITOR=NOT_RUN",
                 "CODEX_CORE=VERIFIED", "ANTIGRAVITY_CORE=VERIFIED", "SHARED_RUNTIME=OK",
                 "PDF_CPP_RUNTIME=MSVCP140_NOT_PINNED", "PACKAGE_CHECK=OK")
    if option == "-ScanHostResidue" and not all(key in report for key in (b".gemini", b".antigravity", b"ms-playwright")):
        raise AssertionError("incomplete host snapshot")
print("PASS both core manifests, retired launcher rejected, opt-in host snapshot")

# Match actual launcher refusals, not just a synthetic inspection result.
# These paths must be absent in this relocated package. Never reuse, read,
# overwrite or remove a pre-existing file. Both placeholders stay empty.
for blocked in ("home/.env", "tool/node/install_tools.bat"):
    placeholder = root / blocked
    with placeholder.open("xb"):
        pass
    try:
        run("检查隔离.bat", "-PackageOnly", "PACKAGE_STATE_INVALID=" + blocked,
            "PACKAGE_CHECK=WARN", "HOST_RESIDUE_SCOPE=NOT_SCANNED")
        run("启动AI.bat", "--version", blocked.replace("/", "\\"), success=False)
        if not placeholder.is_file() or placeholder.stat().st_size:
            raise AssertionError("launcher or inspection changed an empty marker")
    finally:
        placeholder.unlink()
print("PASS isolation warnings match Codex startup refusals without reading settings")

# A normal file at this path prevents run-codex from preparing PSModulePath.
# Work only on the disposable extraction, after all launcher processes exit.
modules = root / "cache/powershell/modules"
modules.parent.mkdir(exist_ok=True)
parked = modules.with_name(uuid.uuid4().hex)
had_modules = modules.is_dir()
if had_modules:
    modules.rename(parked)
try:
    with modules.open("xb") as f:
        f.write(b"ordinary fixture")
    try:
        run("检查隔离.bat", "-PackageOnly", "SHARED_RUNTIME=OK",
            "PACKAGE_STATE_INVALID=cache/powershell/modules", "PACKAGE_CHECK=WARN")
        if modules.read_bytes() != b"ordinary fixture":
            raise AssertionError("inspection mutated blocked Codex state")
    finally:
        modules.unlink()
finally:
    if had_modules:
        parked.rename(modules)
print("PASS ordinary file blocking the Codex module path is reported without replacement")

# Test a wrong state file type without reading or replacing preferences.
settings = root / "antigravity/home/menu.json"
settings.parent.mkdir(parents=True, exist_ok=True)
parked = settings.with_name(uuid.uuid4().hex)
had_settings = settings.is_file()
if had_settings:
    settings.rename(parked)
try:
    settings.mkdir()
    try:
        run("检查隔离.bat", "-PackageOnly", "SHARED_RUNTIME=OK",
            "PACKAGE_STATE_INVALID=antigravity/home/menu.json", "PACKAGE_CHECK=WARN")
    finally:
        settings.rmdir()
finally:
    if had_settings:
        parked.rename(settings)
print("PASS Google menu settings blocked by a directory are reported without replacement")

# Keep the PE header and size intact. A shape check alone must not pass
# a changed shared tool even though both provider cores are still valid.
shared = [root / "tool/bin" / (name + ".exe") for name in ("fd", "rg", "jq")]
pins = json.loads((root / "tool/cli-versions.json").read_bytes())
for path in shared:
    version = next(row["version"] for row in pins["tools"] if row["name"] == path.stem)
    probe = subprocess.run([str(path), "--version"], cwd=root / "work", stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, check=True)
    if not re.search(rb"(?<![0-9.])" + re.escape(version.encode("ascii")) + rb"(?![0-9.])", probe.stdout):
        raise AssertionError("unexpected CLI version: " + path.name)
print("PASS shared fd, rg and jq native versions")

# 7z can fall back to an installed copy of the DLL. Check the library path
# it actually reports and complete a Unicode round trip in our own workspace.
archiver = root / "tool/bin/7z.exe"
library = archiver.with_suffix(".dll")
with tempfile.TemporaryDirectory(dir=root / "work") as scratch:
    def seven(*args):
        return subprocess.run([str(archiver), *args], cwd=scratch, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True).stdout

    info = seven("i", "-sccUTF-8").decode("utf-8")
    version = pins["runtime_versions"]["7zip"]
    libs = re.findall(r"(?m)^[ \t]*[0-9]+ : ([0-9]+[.][0-9]+) : ([^\r\n]+)", info)
    if (not re.search(r"7-Zip(?: \(.*?\))? " + re.escape(version) + r"\b", info)
            or [(v, Path(p).resolve(strict=True)) for v, p in libs] != [(version, library.resolve(strict=True))]):
        raise AssertionError("unexpected bundled 7-Zip version or library path")
    sample = Path(scratch) / "压缩 归档.txt"
    sample.write_bytes("AI Portable 中文".encode())
    seven("a", "-t7z", "test.7z", sample.name)
    if seven("x", "-so", "test.7z", sample.name) != sample.read_bytes():
        raise AssertionError("bundled 7-Zip round trip failed")
shared.extend((archiver, library, root / "tool/licenses/7zip/LICENSE.txt"))
print("PASS bundled 7-Zip EXE, loaded DLL version and path, Unicode archive round trip")
subprocess.run([str(root / "tool/python/python.exe"), "-I", "-B", "-X", "utf8",
                str(Path(__file__).with_name("shared_runtime.py").resolve())],
               cwd=root / "work", check=True, timeout=90, stdin=subprocess.DEVNULL)


def browser_launch_guard(expected, *, driver=False):
    """Exercise only the bundled Node preflight; never create a Chromium process here."""
    probe = """
    const path = require('node:path');
    const root = process.argv[1];
    const bridge = require(path.join(root, 'tool/automation/browser-bridge.js'));
    try {
        if (process.argv[3] === 'driver') bridge.checkPlaywright(root);
        else bridge.checkBrowserTrees(root, path.join(root, 'b01/chrome.exe'));
        process.exitCode = 2;
    } catch (error) {
        if (!error.message.startsWith(process.argv[2])) process.exitCode = 3;
    }
    """
    subprocess.run([str(root / "tool/node/node.exe"), "-e", probe, str(root.resolve()), expected,
                    "driver" if driver else "browser"],
                   cwd=root / "work", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, timeout=60, check=True)


# Damage same-size imports on the disposable copy after embedded Python exits.
shared.extend(root / "tool/python" / name for name in ("_ctypes.pyd", "_socket.pyd", "_ssl.pyd", "sqlite3.dll"))
shared.extend(root / "tool/python/Lib/site-packages" / name
              for name in ("yaml/scanner.py", "pymupdf/extra.py", "pymupdf4llm/__init__.py", "pymupdf4llm/helpers/pymupdf_rag.py"))
driver_registry = "tool/automation/playwright/node_modules/playwright-core/browsers.json"
shared.extend((root / driver_registry, root / "tool/automation/playwright/node_modules/playwright/index.js"))
shared.extend(root / "b01" / name for name in ("icudtl.dat", "resources.pak", "v8_context_snapshot.bin"))
original = {path: path.read_bytes() for path in shared}
try:
    for path, payload in original.items():
        path.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))
    browser_launch_guard("Pinned Chromium icudtl.dat ")
    browser_launch_guard("Pinned Playwright index.js ", driver=True)
    run("检查隔离.bat", "-PackageOnly", "CODEX_CORE=VERIFIED", "ANTIGRAVITY_CORE=VERIFIED",
        "SHARED_RUNTIME=UNVERIFIABLE", "PACKAGE_CHECK=WARN",
        *(f"SHARED_RUNTIME_MISSING_OR_INVALID={p.relative_to(root).as_posix()}" for p in shared))
finally:
    for path, payload in original.items():
        path.write_bytes(payload)
print("PASS shared tools, Playwright pre-import guard, Chromium data and eight embedded import digest checks")

# A stale browser revision can coexist with intact payload hashes.
browser_inventory = root / "tool/automation/browser-manifest.json"
original_browser = browser_inventory.read_bytes()
try:
    changed = json.loads(original_browser)
    changed["revision"] = "0"
    browser_inventory.write_text(json.dumps(changed), encoding="utf-8")
    browser_launch_guard("Unexpected Chromium payload revision")
    run("检查隔离.bat", "-PackageOnly", "SHARED_RUNTIME=UNVERIFIABLE", "PACKAGE_CHECK=WARN",
        "SHARED_RUNTIME_MISSING_OR_INVALID=b01/chrome.exe")
finally:
    browser_inventory.write_bytes(original_browser)
print("PASS browser launch guard and diagnostics reject data or revision mismatch without starting Chromium")

# Negative checks on the disposable extraction only. The other core must
# still verify, and a missing Google CLI must never be replaced.
for member, broken, intact in (("cores/antigravity/agy.exe", "ANTIGRAVITY", "CODEX"),
                                ("cores/codex/codex-path/rg.exe", "CODEX", "ANTIGRAVITY")):
    core = root / member
    moved = core.with_name(uuid.uuid4().hex)
    core.rename(moved)
    try:
        run("检查隔离.bat", "-PackageOnly", f"{broken}_CORE=UNVERIFIABLE",
            f"{intact}_CORE=VERIFIED", "PACKAGE_CHECK=WARN")
        if broken == "ANTIGRAVITY":
            # With the CLI parked, an attempted logout would fail verification.
            # Redirected input must instead refuse the switch before touching it.
            switch = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity"],
                                    cwd=root, input=b"6\r\ny\r\nq\r\n", stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=90)
            if (switch.returncode or switch.stdout.count(b"[AGY-TTY]") != 1
                    or b"[AGY-VERIFY]" in switch.stdout or switch.stdout.count(b"Google Antigravity CLI") < 2):
                raise AssertionError("Redirected account switch did not return safely to the Google menu")
            print("PASS redirected Google account switch refused before logout, back to menu")
        if core.exists():
            raise AssertionError("inspection replaced " + member)
    finally:
        moved.rename(core)
print("PASS each missing core reported independently without downloads")

for member in ("检查login_json.bat", "清理缓存.bat", "清理缓存.ps1", "tool/bin/pip.cmd",
               "tool/android/platform-tools/AdbWinApi.dll", "tool/android/platform-tools/AdbWinUsbApi.dll",
               "b01/chrome.exe", "b01/chrome_elf.dll", "b01/icudtl.dat", "tool/python/python.exe", "tool/python/python314.zip",
               "tool/python/Lib/site-packages/yaml/__init__.py", "tool/python/Lib/site-packages/yaml/reader.py",
               "tool/portable-extension-toml.py",
               "tool/node/node_modules/npm/bin/npm-cli.js", "tool/cli-versions.json", "tool/bin/rg.exe",
               "tool/automation/playwright/node_modules/playwright/index.js", driver_registry):
    path = root / member
    moved = path.with_name(uuid.uuid4().hex)
    path.rename(moved)
    try:
        # Legacy Windows PowerShell may substitute ? for Chinese characters
        # when stdout is redirected. Remove just one file per clean baseline.
        marker = "SHARED_RUNTIME_MISSING_OR_INVALID="
        data = run("检查隔离.bat", "-PackageOnly", "SHARED_RUNTIME=UNVERIFIABLE",
                   marker + (member if member.isascii() else ""), "PACKAGE_CHECK=WARN")
        reported = [line for line in data.splitlines() if line.startswith(marker.encode())]
        if not member.isascii() and (len(reported) != 1 or not reported[0].endswith(Path(member).suffix.encode())):
            raise AssertionError("expected one missing entry: " + member)
        if member in (driver_registry, "tool/bin/pip.cmd", "tool/node/node_modules/npm/bin/npm-cli.js", "b01/chrome_elf.dll",
                      "tool/python/Lib/site-packages/yaml/reader.py",
                      "b01/icudtl.dat", "tool/android/platform-tools/AdbWinApi.dll", "tool/android/platform-tools/AdbWinUsbApi.dll"):
            google = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat",
                                     "--antigravity", "--antigravity-check"], cwd=root,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=90)
            if (not google.returncode or member.encode() not in google.stdout or
                    b"ANTIGRAVITY_OFFLINE_CHECK=OK" in google.stdout.splitlines()):
                raise AssertionError("Google missed unavailable shared component: " + member)
        if path.exists():
            raise AssertionError("inspection replaced " + member)
    finally:
        moved.rename(path)
print("PASS missing shared entry points detected without starting or repairing them")

# A standalone diagnostic is not a Google launch. Missing shared skills
# must not be recreated or interpreted as deletion of every managed guide.
skills = root / "home/skills"
parked = skills.with_name(uuid.uuid4().hex)
state = root / "antigravity/home/.portable-skills.json"
before_check = state.read_bytes() if state.is_file() else None
skills.rename(parked)
try:
    google = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat",
                             "--antigravity", "--antigravity-check"], cwd=root,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    if (not google.returncode or b"SKILLS" not in google.stdout or skills.exists()
            or (state.read_bytes() if state.is_file() else None) != before_check):
        raise AssertionError("Google inspection missed or repaired absent shared skills")
finally:
    parked.rename(skills)
print("PASS missing shared skill directory reported without synchronization")

# Exercise the extracted CMD shims and actual pip parser with two synthetic
# launcher cache locations. No installation, network or real user profile.
def verify_pip(entry, cache):
    with tempfile.TemporaryDirectory(dir=root / "tmp") as tmp:
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "SystemDrive", "ComSpec", "PATHEXT")}
        env.update(PATH=str(cmd.parent), HOME=tmp, USERPROFILE=tmp, APPDATA=tmp, LOCALAPPDATA=tmp,
                   TEMP=tmp, TMP=tmp, TMPDIR=tmp, PIP_CACHE_DIR=str(cache), PIP_NO_INDEX="1",
                   PIP_DISABLE_PIP_VERSION_CHECK="1")
        if entry == "pip3.cmd":
            # Reproduce the Google launcher rather than treating a bare
            # PIP_CACHE_DIR from the other profile as authoritative.
            profile = root / "antigravity"
            env.update(ANTIGRAVITY_PORTABLE_ROOT=str(root),
                       ANTIGRAVITY_PORTABLE_HOME=str(profile / "home"),
                       HOME=str(profile / "home"), USERPROFILE=str(profile / "home"),
                       XDG_CACHE_HOME=str(profile / "cache/xdg"),
                       PIP_CACHE_DIR=str(root / "cache/pip"))
        # Use the shipped interpreter and real helper to check path values
        # not shown by pip cache dir. The host markers are disposable.
        env.update(PROGRAMDATA=tmp, ALLUSERSPROFILE=tmp, XDG_DATA_HOME=tmp, XDG_CONFIG_HOME=tmp,
                   XDG_STATE_HOME=tmp, HOMEDRIVE=Path(tmp).drive, HOMEPATH=tmp[len(Path(tmp).drive):])
        probe = r"""
import os, runpy, sys
from pathlib import Path
root = Path.cwd()
google = sys.argv[1] == 'pip3.cmd'
profile = root / 'antigravity' if google else root
runpy.run_path(str(root / 'tool/bin/portable-python-cli.py'))['_configure_portable_environment'](root, os.environ)
home = profile / ('home' if google else 'home-runtime')
if os.name == 'nt':
    if Path(os.environ['HOMEDRIVE'] + os.environ['HOMEPATH']) != home:
        raise AssertionError('home drive/path')
elif 'HOMEDRIVE' in os.environ or 'HOMEPATH' in os.environ:
    raise AssertionError('host drive/path retained')
for name, rel in {
    'PROGRAMDATA': 'appdata/program' if google else 'programdata',
    'ALLUSERSPROFILE': 'appdata/program' if google else 'programdata',
    'XDG_CONFIG_HOME': 'appdata/config' if google else 'appdata',
    'XDG_DATA_HOME': 'appdata/data' if google else 'localappdata',
    'XDG_CACHE_HOME': 'cache/xdg',
    'XDG_STATE_HOME': 'appdata/state' if google else 'localappdata/state',
}.items():
    if Path(os.environ[name]) != profile / rel:
        raise AssertionError(name)
"""
        subprocess.run([str(root / "tool/python/python.exe"), "-IB", "-c", probe, entry],
                       cwd=root, env=env, stdin=subprocess.DEVNULL, timeout=30, check=True)

        check = subprocess.run([str(cmd), "/d", "/v:off", "/c", "tool\\bin\\" + entry, "cache", "dir"],
                               cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=60, check=True)
        if Path(check.stdout.decode("utf-8").strip()) != cache:
            raise AssertionError("unexpected pip cache for " + entry)


# Use an actual Codex session directory name, not an arbitrary tempfile suffix.
temp = root / "tmp" / ("session-state-" + uuid.uuid4().hex)
temp.mkdir()
try:
    with ThreadPoolExecutor(max_workers=2) as pool:
        left = pool.submit(verify_pip, "pip.cmd", temp / "pip")
        right = pool.submit(verify_pip, "pip3.cmd", root / "antigravity/cache/pip")
        left.result()
        right.result()
finally:
    if (temp / "pip").is_dir():
        (temp / "pip").rmdir()
    temp.rmdir()
print("PASS bundled Python profiles, pip and pip3 used distinct synthetic package caches")

# Use exclusively created synthetic files in the disposable Windows checkout.
key = uuid.uuid4().hex
session = f"tmp/session-state-{key}"
# Structural fixtures, not actual page data. The Windows browser's real cache
# backend is observed separately in check_ai_parallel without forcing a format.
http = "cache/browser/cache/Cache/Cache_Data/"


def simple_header(version, length):
    return struct.pack("<QIIII", 0xfcfb6d1ba7725c30, version, length, 0, 0) + key.encode()


footer = struct.pack("<QIIII", 0xf4fa6f45970d41d8, 0, 0, 0, 0)
normal = simple_header(5, len(key))
sparse = simple_header(9, len(key)) + struct.pack("<QQQII", 0xeb97bf016553676b, 0, 1, 0, 0) + b"x"
known = {http + key[:16] + "_0": normal + footer * 2,
         http + key[:16] + "_1": normal + footer,
         http + key[:16] + "_s": sparse,
         http + key[2:18] + "_0": normal + b"body" + footer + b"head" + hashlib.sha256(key.encode()).digest()
         + struct.pack("<QIIII", 0xf4fa6f45970d41d8, 2, 0, 4, 0),
         http + key[2:18] + "_s": sparse + struct.pack("<QQQII", 0xeb97bf016553676b, 8, 2, 0, 0) + b"ab"}
unrelated = {http + key[16:] + "_0": b"personal notes" * 12,
             http + key[16:] + "_1": normal + bytes(24),
             http + key[16:] + "_s": sparse[:-1],
             http + key[1:17] + "_0": simple_header(99, len(key)) + footer * 2,
             http + key[1:17] + "_1": simple_header(5, 0xffffffff) + footer,
             http + key[1:17] + "_s": b"notes",
             # Valid first and last markers, but an incomplete internal record.
             http + key[3:19] + "_0": normal + bytes(24) + footer,
             http + key[4:20] + "_0": normal + footer + struct.pack("<QIIII", 0xf4fa6f45970d41d8, 2, 0, 0, 0),
             http + key[5:21] + "_0": normal + footer + struct.pack("<QIIII", 0xf4fa6f45970d41d8, 0, 0, 1, 0),
             http + key[3:19] + "_1": normal + struct.pack("<QIIII", 0xf4fa6f45970d41d8, 0, 0, 3, 0),
             http + key[3:19] + "_s": sparse + b"not another complete range",
             http + key[4:20] + "_s": known[http + key[2:18] + "_s"][:-1],
             http + key[5:21] + "_s": sparse + struct.pack("<QQQII", 0xeb97bf016553676b, 2**64-1, 1, 0, 0) + b"x"}
# Exercise recognition independently of the filename. Use actual bundled
# Python bytecode, plus offline cacache and pip CacheControl format fixtures.
with zipfile.ZipFile(root / "tool/python/python314.zip") as runtime:
    pyc = runtime.read("abc.pyc")
payload = key.encode()
npm_root = "cache/browser/runtime/npm-cache/_cacache"
index_key = hashlib.sha256(payload).hexdigest()
digest = hashlib.sha512(payload).digest()
bucket = f"index-v5/{index_key[:2]}/{index_key[2:4]}/{index_key[4:]}"
address = digest.hex()
entry = json.dumps({"key": key, "integrity": "sha512-" + base64.b64encode(digest).decode(),
                    "time": 1700000000000, "size": len(payload)}, separators=(",", ":")).encode()
line = b"\n" + hashlib.sha1(entry, usedforsecurity=False).hexdigest().encode() + b"\t" + entry
pip_key = hashlib.sha224(payload).hexdigest()
pip_path = "antigravity/cache/pip/http-v2/" + "/".join([*pip_key[:5], pip_key])
pip_header = (b"cc=4,\x82\xa8response\x86\xa4body\xc4\x00\xa7headers\x81\xaeContent-Length\xa232"
              b"\xa6status\xcc\xc8\xa7version\x00\xa6reason\xa4None\xaedecode_content\xc3\xa4vary\x80")
cache_records = {
    f"{session}/pycache/{key}.cpython-314.pyc": pyc,
    f"{session}/npm/_cacache/{bucket}": line + line,
    f"{npm_root}/{bucket}": line,
    f"{npm_root}/content-v2/sha512/{address[:2]}/{address[2:4]}/{address[4:]}": payload,
    pip_path: pip_header, pip_path + ".body": payload,
}
cache_controls = {
    f"{session}/pycache/note-{key}.cpython-314.pyc": b"personal notes" * 7,
    f"{session}/pycache/cut-{key}.cpython-314.pyc": pyc[:64],
    f"cache/npm/_cacache/{bucket}": line + b"\nnotes",
    f"antigravity/cache/npm/_cacache/{bucket}": b"\n" + b"0" * 40 + line[41:],
    f"{npm_root}/index-v5/ab/cd/" + key + "a"*28: line,
    f"{npm_root}/content-v2/sha512/ab/cd/" + key + "a"*92: payload,
    "cache/pip/http-v2/a/b/c/d/e/abcde" + key + "a"*19 + ".body": payload,
    "cache/pip/http-v2/a/b/c/d/e/abcde" + key + "c"*19: pip_header,
    "cache/pip/http-v2/a/b/c/d/e/abcde" + key + "c"*19 + ".body": b"replaced",
    f"{session}/pip/http-v2/a/b/c/d/e/abcde" + key + "b"*19: pip_header[:-1],
    f"{session}/pip/http-v2/a/b/c/d/e/abcde" + key + "b"*19 + ".body": payload,
}
# A valid prefix, length and footer do not prove the inner pip map is
# complete. Keep both files if any intervening field is truncated or invalid.
for suffix, changed in enumerate((
        pip_header.replace(b"\xcc\xc8\xa7version\x00\xa6reason\xa4None", b""),
        pip_header.replace(b"\xcc\xc8", b"\xc0\xc1"),
        pip_header.replace(b"\xa4None", b"\xa5None"),
        pip_header.replace(b"\xa7version\x00", b"\xa7version\xc0"),
)):
    if changed == pip_header:
        raise AssertionError("pip control did not change its intended field")
    base = "cache/pip/http-v2/a/b/c/d/e/abcde" + key + "d"*18 + str(suffix)
    cache_controls[base] = changed
    cache_controls[base + ".body"] = payload
contents = {**known, **unrelated, **cache_records, **cache_controls}
discard = [*cache_records, *known]
keep = [*cache_controls, *unrelated, f"{session}/pycache/notes.txt", f"{session}/work.txt",
        f"tmp/session-state-local/pycache/{key}.cpython-314.pyc",
        f"cache/browser/profile/{key[:16]}_0", f"cache/browser/downloads/{key}.txt",
        f"cache/browser/cache/Cache/Cache_Data/{key[:16]}_0.bak",
        "cache/browser/runtime/npm-cache/_cacache/index-v5/ab/cd/" + key + "a"*27,
        f"cache/browser/runtime/npm-cache/{key}.npmrc",
        f"home/skills/{key}/SKILL.md", f"antigravity/home/.gemini/config/skills/{key}/SKILL.md",
        f"home/sessions/{key}.jsonl", f"antigravity/home/.gemini/antigravity-cli/{key}.db",
        f"antigravity/cache/node/v24.0.0-x64-{key[:8]}/{key[8:16]}",
        f"antigravity/cache/node/{key[:8]}", f"work/{key}.txt"]
owned = []
try:
    for item in discard + keep:
        path = root / item
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            owned.append(path)
            f.write(contents.get(item, key.encode()))
    # Also exercise the actual bundled Node format in a fresh temp package tree.
    node_dir = root / "antigravity/cache/node"
    before = set(node_dir.rglob("*"))
    source = root / "work" / (key + ".cjs")
    with source.open("x", encoding="ascii") as f:
        owned.append(source)
        f.write("module.exports = '" + key + "';")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR")}
    env.update(NODE_COMPILE_CACHE=str(node_dir), TEMP=str(root / "tmp"), TMP=str(root / "tmp"),
               HOME=str(root / "antigravity/home"), USERPROFILE=str(root / "antigravity/home"))
    # Probe the wrapper shipped in this extraction, not the source checkout.
    cache_probe = """
const path = require("node:path");
const root = process.cwd();
const wrapper = require("./tool/node/portable-npm.js");
const env = wrapper.corepackEnvironment(root, process.env);
for (const [field, suffix] of Object.entries({
  NPM_CONFIG_CACHE: "cache/npm", NPM_CONFIG_PREFIX: "cache/npm-prefix",
  NPM_CONFIG_USERCONFIG: "home/.npmrc", NPM_CONFIG_GLOBALCONFIG: "cache/npm/global.npmrc",
})) {
  if (env[field] !== path.join(root, "antigravity", suffix)) throw new Error(field);
}
for (const field of ["COREPACK_HOME", "NPM_CONFIG_STORE_DIR", "PNPM_CONFIG_STORE_DIR", "PNPM_STORE_DIR"]) {
  const leaf = field === "COREPACK_HOME" ? "corepack" : "pnpm-store";
  if (env[field] !== path.join(root, "antigravity", "cache", leaf)) throw new Error(field);
}
"""
    probe_env = dict(env, ANTIGRAVITY_PORTABLE_ROOT=str(root), ANTIGRAVITY_PORTABLE_HOME=env["HOME"],
                     XDG_CACHE_HOME=str(root / "antigravity/cache/xdg"), COREPACK_HOME=str(root / "cache"),
                     NPM_CONFIG_CACHE=str(root / "cache/npm"), NPM_CONFIG_USERCONFIG=str(root / "home-runtime/.npmrc"))
    probe_env.pop("NODE_COMPILE_CACHE")
    subprocess.run([str(root / "tool/node/node.exe"), "-e", cache_probe], cwd=root, env=probe_env,
                   timeout=30, check=True, stdin=subprocess.DEVNULL)
    subprocess.run([str(root / "tool/node/node.exe"), str(source)], cwd=root, env=env,
                   timeout=30, check=True, stdin=subprocess.DEVNULL)
    records = [p for p in node_dir.rglob("*") if p.is_file() and p not in before]
    if not records:
        raise AssertionError("packaged Node emitted no compile cache")
    # A filename-shaped user note and broken records belong in neither
    # the preview nor the actual deletion. Only mutate disposable copies.
    sample = records[0].read_bytes()
    node_controls = {}
    for offset in (0, 8, 22, 40):
        changed = bytearray(sample)
        changed[offset] ^= 1
        path = records[0].with_name(uuid.uuid4().hex[:8])
        with path.open("xb") as f:
            owned.append(path)
            f.write(changed)
        node_controls[path] = bytes(changed)
    preview = run("清理缓存.bat", "-WhatIf", "CLEANUP_PREVIEW")
    if any(Path(name).name.encode() in preview for name in cache_controls if "/pip/http-v2/" in name):
        raise AssertionError("invalid or incomplete pip pair appeared in cleanup preview")
    if any(p.name.encode() in preview for p in node_controls):
        raise AssertionError("unrecognized Node record appeared in cleanup preview")

    def planned(output):
        return {name for name in (*known, *unrelated) if Path(name).name.encode() in output}

    if planned(preview):
        raise AssertionError("Orphaned Simple records selected without an index")
    marker = root / http / "index"
    identity = struct.pack("<QIIII", 0xfcfb6d1ba7725c30, 9, 0, 0, 0)
    with marker.open("xb") as f:
        owned.append(marker)
        f.write(identity[:-1])
    if planned(run("清理缓存.bat", "-WhatIf", "CLEANUP_PREVIEW")):
        raise AssertionError("Incomplete Simple index was accepted")
    with marker.open("ab") as f:
        f.write(identity[-1:])
    segment = root / http / ("f_" + key[:6])
    with segment.open("xb"):
        pass
    try:
        if planned(run("清理缓存.bat", "-WhatIf", "CLEANUP_PREVIEW")):
            raise AssertionError("Mixed cache folder was not skipped")
    finally:
        segment.unlink()
    if planned(run("清理缓存.bat", "-WhatIf", "CLEANUP_PREVIEW")) != set(known):
        raise AssertionError("Chromium cache preview selected the wrong files")
    # Adding a junction anywhere in this cache must exclude the entire tree,
    # including otherwise eligible records. Detach only the test-owned link.
    junction = root / "cache/browser/cache" / ("test-" + key)
    subprocess.run([str(cmd.parent / "WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile",
                    "-NonInteractive", "-Command",
                    "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:AI_TEST_LINK "
                    "-Target $env:AI_TEST_TARGET | Out-Null"],
                   env=dict(os.environ, AI_TEST_LINK=str(junction), AI_TEST_TARGET=str(root / "work")),
                   cwd=root, check=True, timeout=30)
    try:
        if (junction.lstat().st_reparse_tag != stat.IO_REPARSE_TAG_MOUNT_POINT or
                planned(run("清理缓存.bat", "-WhatIf", "CLEANUP_PREVIEW"))):
            raise AssertionError("Linked cache was not skipped")
    finally:
        if junction.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
            junction.rmdir()
    if not all((root / name).read_bytes() == contents.get(name, key.encode()) for name in discard + keep) or not all(
            p.exists() for p in records):
        raise AssertionError("preview changed data")
    run("清理缓存.bat", "-Yes")
    for item in discard:
        if (root / item).exists():
            raise AssertionError("missed synthetic cache " + item)
    if not all((root / item).read_bytes() == contents.get(item, key.encode()) for item in keep):
        raise AssertionError("preservation failure")
    if marker.read_bytes() != identity:
        raise AssertionError("Simple cache marker was modified")
    if any(p.read_bytes() != expected for p, expected in node_controls.items()):
        raise AssertionError("unrecognized Node record not preserved")
    if any(p.exists() for p in records):
        raise AssertionError("unrecognized Node cache format " + str(records[0].relative_to(node_dir)))
    print(f"PASS Chromium cache: selected={len(known)}, lookalikes preserved={len(unrelated)}, orphan, truncated, mixed and junction skipped")
    print(f"PASS Node cache: packaged records removed={len(records)}, altered headers retained={len(node_controls)}")
    print(f"PASS Python/pip/npm cache: selected={len(cache_records)}, lookalikes retained={len(cache_controls)}")
    print(f"PASS BAT preview, bundled Node compile cache, {len(discard)} cache records, {len(keep)} protected fixtures")
finally:
    for p in owned:
        p.unlink(missing_ok=True)
