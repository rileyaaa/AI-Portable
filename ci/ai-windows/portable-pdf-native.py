"""Exact public-input Windows PDF workflow without a private document or install."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()
DOCUMENT = "繁體資料庫指南.pdf"
BINDING_PROBE = r'''
from pathlib import Path
from ctypes import WinDLL, c_void_p, c_wchar_p, c_uint, create_unicode_buffer, get_last_error
import json
import os
import sqlite3
import sys

import pymupdf
import pymupdf4llm

root = Path(sys.argv[1]).resolve()
target = Path(sys.argv[2])
assert Path(sys.executable).resolve() == root / "tool/python/python.exe"
assert all(Path(module.__file__).resolve().is_relative_to(root / "tool/python") for module in (pymupdf, pymupdf4llm))
with pymupdf.open() as doc:
    for title, font, code in (
        ("繁體資料庫使用指南", "china-t", "connection_timeout = 30"),
        ("简体数据库备用说明", "china-s", "retry_interval = 12"),
    ):
        page = doc.new_page()
        page.insert_text((55, 55), title, fontname=font, fontsize=15)
        page.insert_text((55, 90), code, fontname="cour", fontsize=11)
        page.insert_text((55, 120), "Synthetic local user manual; no external documents.", fontsize=11)
    doc.save(target)
with pymupdf.open(target) as doc:
    assert len(doc) == 2
    assert "繁體資料庫" in doc[0].get_text() and "简体数据库" in doc[1].get_text()
    rendered = doc[0].get_pixmap()
    assert rendered.width > 100 and rendered.height > 100 and len(set(rendered.samples)) > 1
with sqlite3.connect(":memory:") as db:
    assert db.execute("select sqlite_version()").fetchone()[0]

kernel = WinDLL("kernel32", use_last_error=True)
handle = kernel.GetModuleHandleW
handle.argtypes = [c_wchar_p]
handle.restype = c_void_p
name = kernel.GetModuleFileNameW
name.argtypes = (c_void_p, c_wchar_p, c_uint)
name.restype = c_uint
windows = Path(os.environ["SystemRoot"]).resolve()

def origin(leaf):
    ptr = handle(leaf)
    if not ptr:
        return "not-loaded"
    buf = create_unicode_buffer(32768)
    count = name(ptr, buf, len(buf))
    if not 0 < count < len(buf):
        raise OSError(get_last_error())
    path = Path(buf.value).resolve()
    if path.is_relative_to(root):
        return "package"
    if path.is_relative_to(windows):
        return "windows"
    return "other"

print(json.dumps({leaf: origin(leaf) for leaf in
                  ("python314.dll","mupdfcpp64.dll","sqlite3.dll","MSVCP140.dll")}))
'''


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def exercise(root, host, receipts, helpers, scratch):
    exe = root / "tool/python/python.exe"
    driver = root / "home/skills/pdf-library/scripts/pdf_library.py"
    data = driver.read_bytes()
    check(hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == "518de6f7be632d939c4b2eabc6572f099bd2ef57",
          "shipped PDF-library helper differs from the reviewed main source")
    work = root / "work/紙本手冊驗收"
    manuals, library = work / "輸入手冊", work / "本機索引"
    manuals.mkdir(parents=True)
    pdf = manuals / DOCUMENT
    host.mkdir()
    temp = root / "tmp/pdf-proof"
    temp.mkdir(parents=True)
    system = Path(os.environ["SystemRoot"]).resolve()
    system_env = {"SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "PATHEXT",
                  "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS"}
    env = {key: val for key, val in os.environ.items() if key.upper() in system_env}
    env.update({name: str(host) for name in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","XDG_CACHE_HOME",
                                            "XDG_CONFIG_HOME","XDG_DATA_HOME","PROGRAMDATA")})
    env.update(PATH=str(exe.parent) + os.pathsep + str(system / "System32"), TEMP=str(temp), TMP=str(temp),
               TMPDIR=str(temp), PYTHONIOENCODING="cp950", PYTHONPYCACHEPREFIX=str(temp / "pycache"))

    def execute(args, label):
        outcome = subprocess.run([str(exe), "-I", "-B", *args], cwd=work, env=env,
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=110)
        safe_flags = {
            "dependency_error": b"DLL load failed" in outcome.stderr or b"MSVCP140" in outcome.stderr,
            "pdf_error": b"PDF library:" in outcome.stderr,
            "traceback": b"Traceback" in outcome.stderr,
            "stdout": bool(outcome.stdout),
        }
        check(outcome.returncode == 0, f"{label}: rc={outcome.returncode}, classified output={safe_flags}")
        return outcome.stdout.decode("utf-8", errors="strict")

    probe = scratch / "pdf-binding-probe.py"
    probe.write_text(BINDING_PROBE, encoding="utf-8")
    raw = execute([str(probe), str(root), str(pdf)], "Windows native PDF rendering and SQLite load")
    dlls = json.loads(raw.splitlines()[-1])
    check(all(dlls.get(key) == "package" for key in ("python314.dll", "mupdfcpp64.dll", "sqlite3.dll")),
          f"native declared package runtimes resolved elsewhere: {dlls}")
    check(dlls.get("MSVCP140.dll") in ("windows","not-loaded","package"), "unexpected Visual C++ runtime path")
    print(f"PASS Windows native Python/PDF/SQLite are package-local for current tree; "
          f"rendered synthetic Chinese page; MSVCP140 origin={dlls['MSVCP140.dll']}", flush=True)

    def command(*args):
        return execute([str(driver), *map(str, args)], args[0])

    initial = json.loads(command("build", "--input", manuals, "--library", library, "--strict"))
    check(initial["documents"] == 1 and initial["pages"] == 2 and initial["strict_ok"] and initial["reused"] == 0,
          "exact portable PDF helper did not create the expected fully covered text index")
    for term,index in (("繁體資料庫",1),("connection_timeout",1),("简体数据库",2),("retry_interval",2)):
        hits = json.loads(command("search", "--library", library, "--query", term))
        check(len(hits) == 1 and hits[0]["document"] == DOCUMENT and hits[0]["page"] == index and
              term in hits[0]["text"], "exact index search did not isolate the intended Unicode/parameter page")
    page = command("read", "--library", library, "--document", DOCUMENT, "--pages", "1")
    check("## PDF 第 1 页" in page and "繁體資料庫" in page and "connection_timeout = 30" in page and
          "retry_interval" not in page, "UTF-8 redirected read is not limited to the selected PDF page")
    second = json.loads(command("build", "--input", manuals, "--library", library, "--strict"))
    check(second["documents"] == 1 and second["pages"] == 2 and second["strict_ok"] and second["reused"] == 1,
          "unchanged manual was not reused")
    print("PASS shipped PDF-library command built one bilingual manual / 2 pages, found 4 exact page hits, "
          "read only the requested UTF-8 page, and reused the unchanged manual", flush=True)

    check(not list(host.iterdir()), "portable document workflow wrote to the inherited host fixture")
    helpers["assert_unchanged"](root, receipts)
    print("PASS full exact candidate: inherited host untouched, all originally shipped file bytes unchanged", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner required")
    pipeline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-pdf-native-", dir=os.environ["RUNNER_TEMP"]) as owned:
        scratch = Path(owned).resolve()
        baseline, root, host = scratch / "original-public-release.zip", scratch / "AI Portable PDF 驗收", scratch / "host"
        pipeline["download_baseline"](baseline)
        receipts = pipeline["stage_tree"](baseline, root)
        exercise(root, host, receipts, pipeline, scratch)
    check(not scratch.exists(), "owned PDF test files not removed")
    print("PASS native PDF test reclaimed; no private PDF, candidate archive or artifact distributed", flush=True)


if __name__ == "__main__":
    main()
