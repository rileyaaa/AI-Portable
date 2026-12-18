"""Observe bundled Node/Tesseract consuming ordinary paths without credentials/network."""
from pathlib import Path
import os
import subprocess
import tempfile

if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("Disposable Windows Actions only")
root = Path(os.environ["AI_ROOT"]).resolve(strict=True)
temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
if temp not in root.parents:
    raise SystemExit("Expected only a verified extraction in Runner.Temp")

node = root / "tool/node/node.exe"
ocr = root / "tool/automation/course/ocr-native"
tesseract = ocr / "bin/tesseract.exe"
# All mutable files are synthetic and inside the unpacked private candidate.
(root / "tmp").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=root / "tmp", prefix="audit-native-") as fixture:
    here = Path(fixture)
    for key in ("profile", "node-cache", "empty-tessdata"):
        (here / key).mkdir()
    system = os.environ["SystemRoot"]
    env = {
        "SystemRoot": system, "WINDIR": system, "SYSTEMDRIVE": str(Path(system).drive),
        "COMSPEC": str(Path(system, "System32", "cmd.exe")),
        "PATH": str(Path(system, "System32")), "PATHEXT": ".COM;.EXE;.BAT;.CMD",
        "TEMP": fixture, "TMP": fixture, "HOME": str(here / "profile"),
        "USERPROFILE": str(here / "profile"), "APPDATA": str(here / "profile"),
        "LOCALAPPDATA": str(here / "profile"),
    }

    module = here / "owner-local.cjs"
    module.write_text("module.exports = 42;\n", encoding="ascii")
    probe = ["-e", "const m = require('node:module'); const fs = require('node:fs');"
             "if (require('./owner-local.cjs') !== 42) process.exit(2);"
             "m.flushCompileCache();"
             "const a = m.getCompileCacheDir();"
             "console.log(a ? (fs.readdirSync(a).length > 0 ? 'ACTIVE' : 'EMPTY') : 'OFF');"]
    for enabled, expected in ((False, "OFF"), (True, "ACTIVE")):
        config = {**env, "NODE_COMPILE_CACHE": str(here / "node-cache")} if enabled else env
        p = subprocess.run([node, *probe], cwd=here, env=config, capture_output=True, timeout=15)
        if p.returncode or p.stdout.decode("ascii").strip() != expected:
            raise SystemExit(f"Bundled Node compile cache mismatch control={expected}")
    print("ENV_EFFECT_PASS bundled-node NODE_COMPILE_CACHE files written only in enabled control", flush=True)

    # The native wrapper also supplies explicit --tessdata-dir; normal wrapper
    # behavior is pinned, not an invitation for callers to override the model.
    selected = os.path.relpath(ocr / "tessdata", here)
    ocr_env = {**env, "PATH": str(ocr / "bin") + os.pathsep + env["PATH"]}
    for location, expected in (("empty-tessdata", False), (selected, True)):
        p = subprocess.run([tesseract, "--list-langs"], cwd=here, env={**ocr_env, "TESSDATA_PREFIX": location},
                           capture_output=True, timeout=15)
        has_language = "chi_sim" in p.stdout.decode("ascii", errors="replace").splitlines()
        if has_language != expected or (expected and p.returncode):
            raise SystemExit(f"Bundled Tesseract tessdata mismatch expected_chi_sim={expected}")
    print("ENV_EFFECT_PASS bundled-tesseract TESSDATA_PREFIX selects packaged chi_sim in isolation", flush=True)
