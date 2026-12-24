"""Windows read-only qualification of pinned official stable tool candidates.

Nothing is installed or promoted. Only a disposable, extracted development
package is overlaid; the released package and checkout are not modified.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

NODE = "26.15.1"
PYTHON = "3.14.11"
ADB = "37.0.3"
CHROME = "159.0.8154.112"
CHROME_REV = "1739869"
PLAYWRIGHT = "1.66.1"
CHROME_URL = f"https://storage.googleapis.com/chrome-for-testing-public/{CHROME}/win64/chrome-win64.zip"
UPSTREAM = {
    "node-zip": (f"https://nodejs.org/dist/v{NODE}/node-v{NODE}-win-x64.zip", 41382715,
                 "d2547f11d5f9b9d227c73ae32ce7c47ea9acfdf1fe77421268909c5e0c37de1e"),
    "python-patch-zip": (f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip", 12663205,
                         "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"),
    "adb-stable-src": (f"https://dl.google.com/android/repository/platform-tools_r{ADB}-win.zip", 8188601,
                       "89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d"),
    "chrome-stable-src": (CHROME_URL, 218390088,
                          "15213afbf51b58d415731ad42d53fac7e2151b534c4325c2b14c5899e9ca9f31"),
    "playwright-stable-tar": (f"https://registry.npmjs.org/playwright-core/-/playwright-core-{PLAYWRIGHT}.tgz",
                              3275857, "278b23535e0c0047aba3e773dc6733320afcc029d045664ee56b6e0d272ec743"),
    "playwright-wrapper-stable-tar": (f"https://registry.npmjs.org/playwright/-/playwright-{PLAYWRIGHT}.tgz",
                                      922881, "572dae9215ae554dcb8356ca57ca636766ca7968bf0acee666156c06dc2af1c2"),
}
DIST = {
    "playwright-stable-tar": "sha512-lP5efAl+gYWinAxY57w9Nmrx84KG5xTxwNkMp+wygEFVXHLLjSIoVqRqW0DgJlLcTdr4qOKjyiyMb3tLHxJBAg==",
    "playwright-wrapper-stable-tar": "sha512-dc9JMi1mUPTn0lNKkxLZQBFbFV3pU2xJjjCKx6mNi20ipII36WjWGsf+Yh/J7HrL5dxl4QtR3G892K/FLabMPw==",
}
CHUNK = 1024 * 1024


def digest(path, algo="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algo).digest()


def verify(name, path):
    _, size, sha = UPSTREAM[name]
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            getattr(info, "st_file_attributes", 0) & 0x400 or info.st_size != size or
            digest(path).hex() != sha):
        raise ValueError(f"Unexpected official archive: {name}")
    if name in DIST and base64.b64encode(digest(path, "sha512")).decode() != DIST[name][7:]:
        raise ValueError(f"Registry integrity mismatch: {name}")
    if name == "adb-stable-src" and digest(path, "sha1").hex() != "7fea85bc18d0480bc81d3603952d666f49496e5a":
        raise ValueError("Android SDK repository checksum mismatch")
    if name == "chrome-stable-src" and base64.b64encode(digest(path, "md5")).decode() != "n805TS5BR6/HGvExUs03qQ==":
        raise ValueError("Chrome for Testing storage-object checksum mismatch")


def download(name, folder):
    url, size, _ = UPSTREAM[name]
    target = folder / (name + ".raw")
    # All URLs are literal reviewed upstream sources. A network error fails
    # the lane instead of silently substituting a mirror or a moving release.
    with urllib.request.urlopen(url, timeout=50) as src, target.open("xb") as out:
        if src.geturl() != url:
            raise ValueError("Upstream redirected a fixed asset")
        left = size
        while left:
            block = src.read(min(left, CHUNK))
            if not block:
                raise ValueError("Incomplete official download")
            out.write(block)
            left -= len(block)
        if src.read(1):
            raise ValueError("Oversized official download")
    return target


def member(name, prefix):
    stem = name.removesuffix("/")
    parts = stem.split("/")
    if any(not re.fullmatch(r"[A-Za-z0-9._ @+-]+", p) or p in (".", "..") or p[-1] in ". " or
           re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", p.split(".")[0]) for p in parts):
        raise ValueError("Unexpected upstream archive path")
    if prefix and parts[0] != prefix:
        raise ValueError("Missing upstream root")
    return parts[bool(prefix):]


def unpack(path, dest, prefix, *, is_tar=False):
    dest.mkdir()
    seen = set()
    total = 0
    opener = tarfile.open if is_tar else zipfile.ZipFile
    with opener(path) as archive:
        entries = archive.getmembers() if is_tar else archive.infolist()
        if len(entries) > 3500:
            raise ValueError("Too many archive members")
        for entry in entries:
            if is_tar:
                name, regular, directory, size = entry.name, entry.isfile(), entry.isdir(), entry.size
            else:
                mode = stat.S_IFMT(entry.external_attr >> 16)
                name, directory, size = entry.filename, entry.is_dir(), entry.file_size
                regular = not directory and mode in (0, stat.S_IFREG)
                if directory and mode not in (0, stat.S_IFDIR):
                    raise ValueError("Invalid ZIP directory")
            parts = member(name, prefix)
            if directory:
                continue
            if not regular or not parts:
                raise ValueError("Unexpected upstream archive member type")
            key = "/".join(parts).casefold()
            if key in seen:
                raise ValueError("Case-folded archive member collision")
            seen.add(key)
            total += size
            if total > 550 * 1024**2:
                raise ValueError("Upstream expanded beyond the review limit")
            target = dest.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with (archive.extractfile(entry) if is_tar else archive.open(entry)) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out, CHUNK)
            if target.stat().st_size != size:
                raise ValueError("Archive member length mismatch")
    if not seen:
        raise ValueError("Empty upstream archive")


def pe_arch(path, expected):
    with path.open("rb") as f:
        h = f.read(64)
        if h[:2] != b"MZ" or len(h) != 64:
            raise ValueError("Unexpected Windows executable architecture")
        f.seek(struct.unpack_from("<I", h, 60)[0])
        if f.read(6) != b"PE\0\0" + struct.pack("<H", expected):
            raise ValueError("Unexpected Windows executable architecture")


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def manifest(root, directory, *, sha_only=False):
    return {p.relative_to(root).as_posix(): (digest(p).hex() if sha_only else
            {"size": p.stat().st_size, "sha256": digest(p).hex()})
            for p in sorted(directory.rglob("*")) if p.is_file()}


def stage_adb(root, source):
    """Qualify the new ADB with its exact pin; never loosen the original guard."""
    if f"Pkg.Revision={ADB}" not in (source / "source.properties").read_text(encoding="ascii").splitlines():
        raise ValueError("Android package revision mismatch")
    pe_arch(source / "adb.exe", 0x014c)
    destination = root / "tool/android/platform-tools"
    guard = root / "tool/portable-adb.py"
    runpy.run_path(str(guard))["checked_binary"](root)
    text = guard.read_bytes()
    binary = source / "adb.exe"
    size = binary.stat().st_size
    oid = hashlib.sha1(f"blob {size}".encode() + b"\0", usedforsecurity=False)
    with binary.open("rb") as stream:
        for part in iter(lambda: stream.read(CHUNK), b""):
            oid.update(part)
    text, a = re.subn(rb'(?m)^FIXED_ADB_BLOB = "[a-f0-9]{40}"$',
                     f'FIXED_ADB_BLOB = "{oid.hexdigest()}"'.encode(), text)
    text, b = re.subn(rb"(?m)^FIXED_ADB_SIZE = [1-9][0-9]*$",
                     f"FIXED_ADB_SIZE = {size}".encode(), text)
    if (a, b) != (1, 1):
        raise ValueError("ADB candidate needs the original unique hard pins")
    for member in source.iterdir():
        shutil.copyfile(member, destination / member.name)
    runtime_path = root / "tool/cli-versions.json"
    runtime = read(runtime_path)
    runtime["runtime_versions"]["platform_tools"] = ADB
    for name in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"):
        relative = "tool/android/platform-tools/" + name
        if relative not in runtime["runtime_sha256"]:
            raise ValueError("Original ADB runtime pin is missing")
        runtime["runtime_sha256"][relative] = digest(root / relative).hex()
    write(runtime_path, runtime)
    guard.write_bytes(text)
    runpy.run_path(str(guard))["checked_binary"](root)
    print("R3_ADB_CANDIDATE_GUARD_PIN=PASS", ADB, size, oid.hexdigest(), flush=True)


COMPONENT_INPUTS = {
    "runtime": ("node-zip","python-patch-zip"),
    "adb": ("adb-stable-src",),
    "browser": ("chrome-stable-src","playwright-stable-tar","playwright-wrapper-stable-tar"),
}
PREFIXES = {"node-zip":f"node-v{NODE}-win-x64","python-patch-zip":"",
            "adb-stable-src":"platform-tools","chrome-stable-src":"chrome-win64",
            "playwright-stable-tar":"package","playwright-wrapper-stable-tar":"package"}


def stage(root, laboratory, input_dir=None, *, components=None):
    selected=tuple(components) if components is not None else tuple(COMPONENT_INPUTS)
    if not selected or len(set(selected))!=len(selected) or not set(selected)<=set(COMPONENT_INPUTS):
        raise ValueError("Unknown or repeated tool component")
    needed={name for group in selected for name in COMPONENT_INPUTS[group]}
    archives={}
    dl=laboratory/"official"
    dl.mkdir()
    for name in UPSTREAM:
        if name not in needed:
            continue
        path=input_dir/(name+".raw") if input_dir else download(name,dl)
        verify(name,path)
        archives[name]=path
    srcs={}
    for name,path in archives.items():
        srcs[name]=source=dl/name
        unpack(path,source,PREFIXES[name],is_tar=name in DIST)
    for name,executable in (("node-zip","node.exe"),("python-patch-zip","python.exe"),
                            ("chrome-stable-src","chrome.exe"),("adb-stable-src","adb.exe")):
        if name in srcs:
            pe_arch(srcs[name]/executable,0x014c if name=="adb-stable-src" else 0x8664)
    tool = root / "tool"
    runtime_path = tool / "cli-versions.json"
    runtime = read(runtime_path)
    for name, sha in runtime["runtime_sha256"].items():
        if digest(root / name).hex() != sha:
            raise ValueError("Original runtime does not match the package pin: " + name)
    if "runtime" in selected:
        # Keep project's npm wrappers, bundled Corepack, Python _pth, shims and
        # existing third-party wheels; test the same CPython ABI deliberately.
        node = srcs["node-zip"]
        npm = Path("node_modules/npm/package.json")
        if read(node / npm)["version"] != read(tool / "node" / npm)["version"]:
            raise ValueError("New Node changes its npm pairing")
        for name in ("node.exe", "CHANGELOG.md", "LICENSE", "README.md"):
            shutil.copyfile(node / name, tool / "node" / name)
        python = srcs["python-patch-zip"]
        prior_python = set(p.name for p in (tool / "python").iterdir() if p.is_file())
        if (not set(p.name for p in python.iterdir()) <= prior_python or
                not all(p.is_file() for p in python.iterdir())):
            raise ValueError("Python changed its embeddable layout")
        for p in python.iterdir():
            if p.name != "python314._pth":
                shutil.copyfile(p, tool / "python" / p.name)
        runtime["runtime_versions"].update(node=NODE, python=PYTHON)
        for name in runtime["runtime_sha256"]:
            if name == "tool/node/node.exe" or name.startswith("tool/python/") and name.count("/") == 2:
                runtime["runtime_sha256"][name] = digest(root / name).hex()
        write(runtime_path, runtime)
    if "adb" in selected:
        stage_adb(root,srcs["adb-stable-src"])
    if "browser" in selected:
        autom = tool / "automation"
        vendored = autom / "playwright"
        metadata, npm_lock, dependency = (read(vendored / "package.json"), read(vendored / "package-lock.json"),
                                          read(autom / "dependency-manifest.json"))
        metadata["dependencies"]["playwright"] = npm_lock["packages"][""]["dependencies"]["playwright"] = PLAYWRIGHT
        for package, key in (("playwright", "playwright-wrapper-stable-tar"),
                             ("playwright-core", "playwright-stable-tar")):
            folder = vendored / "node_modules" / package
            src = srcs[key]
            pkg = read(src / "package.json")
            if pkg["version"] != PLAYWRIGHT or pkg["name"] != package or pkg["license"] != "Apache-2.0":
                raise ValueError("Unexpected Playwright package")
            shutil.rmtree(folder)
            shutil.copytree(src, folder)
            npm_row = npm_lock["packages"]["node_modules/" + package]
            npm_row.update(version=PLAYWRIGHT, resolved=UPSTREAM[key][0], integrity=DIST[key])
            if package == "playwright":
                npm_row["dependencies"]["playwright-core"] = PLAYWRIGHT
            dependency["officialPackages"][package] = {"version": PLAYWRIGHT, "url": UPSTREAM[key][0],
                "integrity": DIST[key], "sha256": UPSTREAM[key][2]}
        dependency["files"] = manifest(root, vendored / "node_modules", sha_only=True)
        write(vendored / "package.json", metadata)
        write(vendored / "package-lock.json", npm_lock)
        write(autom / "dependency-manifest.json", dependency)
        chromium = next(x for x in read(vendored / "node_modules/playwright-core/browsers.json")["browsers"]
                        if x["name"] == "chromium")
        version_path = autom / "versions.json"
        versions = read(version_path)
        versions.update(playwright=PLAYWRIGHT, playwrightMcp=PLAYWRIGHT)
        versions["browser"].update(version=CHROME, revision=CHROME_REV, downloadUrl=CHROME_URL,
                                   driverDefaultVersion=chromium["browserVersion"], driverDefaultRevision=chromium["revision"])
        write(version_path, versions)
        shutil.rmtree(root / "b01")
        shutil.copytree(srcs["chrome-stable-src"], root / "b01")
        browser_path = autom / "browser-manifest.json"
        listing = manifest(root, root / "b01")
        browser = read(browser_path)
        browser.update(browserVersion=CHROME, revision=CHROME_REV, files=listing, fileCount=len(listing),
                       uncompressedBytes=sum(v["size"] for v in listing.values()))
        browser["archive"] = {"sourceUrl": CHROME_URL, "resolvedUrl": CHROME_URL,
                              "size": UPSTREAM["chrome-stable-src"][1], "sha256": UPSTREAM["chrome-stable-src"][2],
                              "googleHashes": {"md5": "n805TS5BR6/HGvExUs03qQ==", "crc32c": "aYNsVg=="},
                              "googleGeneration": "1797462935127114"}
        write(browser_path, browser)
    print("R3_TOOL_CANDIDATE_PINS=PASS", ",".join(selected), flush=True)


def stage_adb_only(root, laboratory, input_dir):
    name = "adb-stable-src"
    path = input_dir / (name + ".raw") if input_dir else download(name, laboratory)
    verify(name, path)
    source = laboratory / "adb-official"
    unpack(path, source, "platform-tools")
    stage_adb(root, source)


def native(root, source, adb_only=False, runtime_only=False, *, components=None):
    # The candidate uses the existing test fixture's private HOME, PATH and
    # loopback sinks. No host settings, real logins or Android pairing.
    fixtures = runpy.run_path(str(source / "ci/ai-windows/public-launchers.py"))
    scratch = root / "tmp" / "tool-candidate"
    scratch.mkdir(parents=True, exist_ok=True)
    env = fixtures["fixture_environment"](scratch)
    # os.environ honors Windows key casing; the fixture is a plain dict.
    win = Path(os.environ["SystemRoot"]) / "System32"
    env.update(AI_ROOT=str(root), PATH=str(win), PSModuleAnalysisCachePath="NUL")

    def run(args, expected=None, timeout=100, cwd=root):
        p = subprocess.run([str(x) for x in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        if p.returncode or (expected and expected not in p.stdout + p.stderr):
            print((p.stdout + p.stderr).decode("utf-8", "replace")[-1400:], flush=True)
            raise RuntimeError(f"Candidate Windows check failed: {Path(args[0]).name}")
        return p.stdout

    cmd = win / "cmd.exe"

    def adb_version_and_guard():
        run([root / "tool/android/platform-tools/adb.exe", "version"], ADB.encode())
        run([root / "tool/android/platform-tools/fastboot.exe", "--version"], ADB.encode())
        out = run([cmd, "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", "--antigravity-check"],
                  b"ANTIGRAVITY_OFFLINE_CHECK=OK")
        if not re.search(rb"ADB_GUARD=BLOCKED_(PROFILE|NATIVE_UNVALIDATED) config=PASS temp=PASS native=NOT_RUN", out):
            raise ValueError("ADB preflight did not keep the native device safeguard")
        print("R3_ADB_CANDIDATE_NATIVE=PASS adb_fastboot_versions,official_Google_guard,no_device_launch", flush=True)

    selected=set(components) if components is not None else ({"adb"} if adb_only else
              {"runtime"} if runtime_only else set(COMPONENT_INPUTS))
    if not selected or not selected<=set(COMPONENT_INPUTS):
        raise ValueError("Unknown native tool component")
    (root/"work").mkdir(exist_ok=True)
    if "adb" in selected:
        adb_version_and_guard()
        if adb_only:
            return
    python=root/"tool/python/python.exe"
    node=root/"tool/node/node.exe"
    if "runtime" in selected:
        run([python, "--version"], PYTHON.encode())
        run([python, "-I", "-B", "-X", "utf8", "-c",
             "import io,sys,ssl,sqlite3,requests,numpy,openpyxl,pymupdf,docx,pptx,yaml;"
             "assert sys.flags.isolated and sqlite3.connect(':memory:').execute('select 42').fetchone()==(42,);"
             "assert yaml.safe_load('a: 6')['a']==6 and numpy.arange(4).sum()==6;"
             "w=openpyxl.Workbook();w.active['A1']=42;b=io.BytesIO();w.save(b);"
             "assert openpyxl.load_workbook(b).active['A1'].value==42;"
             "d=pymupdf.open();d.new_page();assert pymupdf.open(stream=d.tobytes()).page_count==1;"
             "print('PORTABLE_PYTHON_NATIVE_IMPORT_CONSUMPTION=PASS')"],
            b"PORTABLE_PYTHON_NATIVE_IMPORT_CONSUMPTION=PASS")
        run([node, "--version"], ("v" + NODE).encode())
        npm = json.loads((root / "tool/node/node_modules/npm/package.json").read_text(encoding="utf8"))["version"]
        run([node, root / "tool/node/node_modules/npm/bin/npm-cli.js", "--version"], npm.encode())
        corepack = json.loads((root / "tool/node/node_modules/corepack/package.json").read_text(encoding="utf8"))["version"]
        run([node, root / "tool/node/node_modules/corepack/dist/corepack.js", "--version"], corepack.encode())
        print("R3_INTEGRATED_RUNTIME_NATIVE=PASS Python_SQLite_XLSX_PDF_YAML_NumPy,Node,npm,Corepack",flush=True)
        if runtime_only:
            return
    if "browser" in selected:
        run([python, "-I", "-B", "-X", "utf8", root / "tool/automation/install-browser.py", "--check"], CHROME.encode())
        run([node, "-e", "require(process.argv[1]).checkPlaywright(process.cwd()); console.log('PLAYWRIGHT_PIN_OK')",
             root / "tool/automation/browser-bridge.js"], b"PLAYWRIGHT_PIN_OK")
        work = root / "work" / "浏览器 验收"
        work.mkdir(parents=True)
        task = work / "version.cjs"
        task.write_text(
            "module.exports = async ({context}) => {"
            "const page = await context.newPage();"
            "await page.setContent('<title>portable-r3</title>');"
            "if(await page.title()!=='portable-r3') throw Error('page');"
            "console.log('R3_CHROME_REAL_VERSION=' + context.browser().version());"
            "};\n", encoding="utf8")
        ps = win / "WindowsPowerShell/v1.0/powershell.exe"
        run([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             root / "tool/automation/start-browser.ps1", "-TaskAuthorized", "-Workspace", work,
             "-TaskScript", task], ("R3_CHROME_REAL_VERSION=" + CHROME).encode(), timeout=150)
        mcp = runpy.run_path(str(source / "tests/check_browser_mcp_stdio.py"))
        with mcp["serving"](mcp["Page"]) as port, mcp["Client"](root, work) as client:
            client.initialize()
            client.call("browser_navigate", url=f"http://127.0.0.1:{port}/")
            snap = client.call("browser_snapshot")
            if "Portable MCP smoke" not in json.dumps(snap):
                raise RuntimeError("Browser MCP did not return rendered content")
            client.call("browser_close")
    run([cmd, "/d", "/v:off", "/c", "启动AI.bat", "--codex", "--version"])
    print("R3_TOOL_CANDIDATE_NATIVE=PASS",",".join(sorted(selected)),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--archives", type=Path, help="pre-downloaded official inputs; same pins apply")
    parser.add_argument("--inspect-only", action="store_true")
    parser.add_argument("--adb-only", action="store_true", help="recheck only the official ADB and its fail-closed launcher")
    parser.add_argument("--component",choices=tuple(COMPONENT_INPUTS),action="append",
                        help="Qualify each selected official component independently; no installed package change")
    args = parser.parse_args()
    if args.adb_only and args.component:
        parser.error("Use either --adb-only or --component")
    components=args.component or (["adb"] if args.adb_only else list(COMPONENT_INPUTS))
    if len(set(components))!=len(components):
        parser.error("Repeated component")
    source = Path(__file__).resolve().parents[2]
    if not re.fullmatch("[a-f0-9]{64}", args.sha256) or digest(args.archive).hex() != args.sha256:
        raise ValueError("Only the verified development archive may be staged")
    if not args.inspect_only and os.name != "nt":
        raise ValueError("Native qualification requires Windows")
    # Each candidate uses the same clean package, not the result of a
    # previous upgrade. Native qualification is followed by real rollback
    # of the disposable candidate to every original member hash.
    transaction=runpy.run_path(str(source/"ci/ai-upgrade/noncore-transaction.py"))
    extract=transaction["trusted_extract"]
    temp=os.environ.get("RUNNER_TEMP")
    for component in components:
        with tempfile.TemporaryDirectory(prefix="工具 候選-",dir=temp) as d:
            lab=Path(d)
            location=lab/"解包"
            root=extract(args.archive,location,args.sha256)
            before=transaction["snapshot"](root)
            stage(root,lab,args.archives,components=[component])
            after=transaction["snapshot"](root)
            changes=transaction["compare"](before,after,component)
            print("R3_COMPONENT_DIFF",component,json.dumps({k:len(v) for k,v in changes.items()}),flush=True)
            if args.inspect_only:
                print("R3_TOOL_CANDIDATE_NATIVE=NOT_RUN",component)
            else:
                native(root,source,components=[component])
            transaction["rollback"](lab,location,args.archive,args.sha256,before,extract)
            print("R3_COMPONENT_ROLLBACK=PASS",component,transaction["hash_map"](before),flush=True)


if __name__ == "__main__":
    main()
