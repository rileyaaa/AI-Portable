"""Observe the real Google BAT-to-bundled-Python environment in a disposable tree."""
import os
from pathlib import Path
import subprocess
import sys

FIXTURE = r'''
from dataclasses import replace
import os
from pathlib import Path
import runpy
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
private = root / "antigravity"
profile = private / "home"
session = Path(os.environ["TEMP"])
win = Path(os.environ["SystemRoot"])
if not (session.is_relative_to(private / "tmp") and sys.executable.casefold() ==
        str(root / "tool/python/python.exe").casefold()):
    raise SystemExit("Environment audit did not run in the actual bundled child.")

def prove(env, expected, lane):
    broken = []
    for name, value in sorted(expected.items()):
        got = env.get(name)
        same = os.path.normcase(got or "") == os.path.normcase(value or "") if name in {"COMSPEC","WINDIR","SYSTEMDRIVE"} else got == value
        if not same:
            broken.append(name)
            print("ENV_CHILD_DIFF", lane, name)
        else:
            print("ENV_CHILD_RECEIPT", lane, name)
    if broken:
        raise SystemExit("Unexpected environment values: " + ",".join(broken))

paths = {
    "APPDATA":"appdata/roaming","LOCALAPPDATA":"appdata/local","PROGRAMDATA":"appdata/program",
    "ALLUSERSPROFILE":"appdata/program",
    "XDG_CONFIG_HOME":"appdata/config","XDG_DATA_HOME":"appdata/data","XDG_STATE_HOME":"appdata/state",
    "XDG_CACHE_HOME":"cache/xdg","NPM_CONFIG_CACHE":"cache/npm","NPM_CONFIG_PREFIX":"cache/npm-prefix",
    "PNPM_STORE_DIR":"cache/pnpm-store","NPM_CONFIG_STORE_DIR":"cache/pnpm-store","PNPM_CONFIG_STORE_DIR":"cache/pnpm-store",
    "PYTHONUSERBASE":"cache/python-userbase", "PYTHONPYCACHEPREFIX":"cache/pycache","PIP_CACHE_DIR":"cache/pip",
    "NODE_COMPILE_CACHE":"cache/node","COREPACK_HOME":"cache/corepack","PLAYWRIGHT_BROWSERS_PATH":"cache/playwright",
    "PYINSTALLER_CONFIG_DIR":"cache/pyinstaller","MPLCONFIGDIR":"cache/matplotlib",
    "DOTNET_CLI_HOME":"appdata/dotnet","NUGET_PACKAGES":"cache/nuget","NUGET_HTTP_CACHE_PATH":"cache/nuget-http",
    "NUGET_PLUGINS_CACHE_PATH":"cache/nuget-plugins","GEMINI_HOME":"home/.gemini",
    "ANDROID_USER_HOME":"home/.android","GRADLE_USER_HOME":"cache/gradle",
    "NPM_CONFIG_GLOBALCONFIG":"cache/npm/global.npmrc",
}
want = {n:str(private / p) for n,p in paths.items()}
want.update(
    WINDIR=str(win), SYSTEMDRIVE=win.drive, COMSPEC=str(win / "System32/cmd.exe"),
    PATHEXT=".COM;.EXE;.BAT;.CMD", NODEFAULTCURRENTDIRECTORYINEXEPATH="1",
    PSMODULEANALYSISCACHEPATH="NUL", POWERSHELL_TELEMETRY_OPTOUT="1",
    HOME=str(profile), USERPROFILE=str(profile), HOMEDRIVE=profile.drive, HOMEPATH=str(profile)[2:],
    TEMP=str(session), TMP=str(session), TMPDIR=str(session),
    AGY_CLI_DISABLE_AUTO_UPDATE="true", AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1",
    ANTIGRAVITY_PORTABLE_ROOT=str(root), ANTIGRAVITY_PORTABLE_WORK=str(root / "work"),
    ANTIGRAVITY_PORTABLE_HOME=str(profile), ANTIGRAVITY_PORTABLE_SKILLS=str(root / "home/skills"),
    ANTIGRAVITY_PORTABLE_CHROME=str(root / "b01/chrome.exe"),
    ANTIGRAVITY_PORTABLE_PLAYWRIGHT=str(root / "tool/automation/playwright/node_modules/playwright"),
    ANTIGRAVITY_PORTABLE_ANDROID_TOOLS=str(root / "tool/android/platform-tools"),
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1", ANDROID_SDK_HOME=str(profile),
    ADB_VENDOR_KEYS=str(profile / ".android/adbkey"), ANDROID_ADB_LOG_PATH=str(session / "adb.log"),
    PIP_CONFIG_FILE="nul", PIP_DISABLE_PIP_VERSION_CHECK="1", COREPACK_ENV_FILE="0",
    DOTNET_CLI_TELEMETRY_OPTOUT="1", GIT_TERMINAL_PROMPT="0",
    PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
    NPM_CONFIG_USERCONFIG=str(profile / ".npmrc"), NPM_CONFIG_UPDATE_NOTIFIER="false",
    NODE_REPL_HISTORY=str(profile / ".node_repl_history"), GIT_CONFIG_NOSYSTEM="1",
    GIT_CONFIG_GLOBAL=str(profile / ".gitconfig"), GIT_CEILING_DIRECTORIES=str(root),
    QA_INHERITED_SENTINEL=None, OPENAI_API_KEY=None, GOOGLE_API_KEY=None, GEMINI_API_KEY=None,
    CODEX_HOME=None, PSEXECUTIONPOLICYPREFERENCE=None,
    TERM="xterm-256color", NO_COLOR="fixture", LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8",
)
prove(os.environ, want, "antigravity-bat-python")
system_at = os.environ["PATH"].upper().split(";").index(str(win / "System32").upper())
if not str(root / "tool/python").upper() in os.environ["PATH"].upper().split(";")[:system_at]:
    raise SystemExit("Portable PATH order differs")
if "AUDIT_HOST_PATH_SENTINEL" in os.environ["PATH"]:
    raise SystemExit("Host path unexpectedly propagated")
print("ENV_EFFECT_PASS antigravity PATH resolves package Python before the Windows system")
flag_code = "import json,sys; print(json.dumps([sys.flags.no_user_site,sys.flags.dont_write_bytecode,sys.flags.utf8_mode]))"
import json
keys = ("PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8")
for index, name in enumerate(keys):
    # The Windows embeddable build can ignore environment startup flags via ._pth.
    # Only claim the variable changed behavior if the actual native interpreter differed.
    off = dict(os.environ)
    off.pop(name, None)
    on = dict(off, **{name:"1"})
    values = [json.loads(subprocess.check_output([sys.executable, "-c", flag_code], cwd=root, env=e))[index]
              for e in (off,on)]
    label = "ENV_EFFECT_PASS" if values[0] != values[1] and values[1] == 1 else "ENV_NO_INDEPENDENT_EFFECT"
    print(label, "bundled-python-startup", name, "without=" + str(values[0]), "with=" + str(values[1]))
strong = json.loads(subprocess.check_output([sys.executable,"-I","-B","-X","utf8","-c",flag_code],cwd=root))
if strong != [1,1,1]:
    raise SystemExit("The product's explicit Python isolation/encoding switches failed")
print("ENV_NATIVE_FLAG_GUARD_PASS Python -I -B -X utf8")

# Now run the actual package's Google environment builder in the same child.
# It feeds a benign bundled-Python observer, not agy or any remote service.
module = runpy.run_path(str(root / "tmp/env-audit-native-menu.py"))
s = module["Session"](root, profile, root / "work")
for enabled in (False, True):
    route = "http://127.0.0.1:1" if enabled else ""
    from dataclasses import replace
    s.prefs = replace(s.prefs, proxy=route)
    forwarded = s.environment()
    probe = {
        "AGY_CLI_DISABLE_AUTO_UPDATE":"true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE":"1",
        "GEMINI_HOME":str(profile / ".gemini"),"ANTIGRAVITY_PORTABLE_WORK":str(root / "work"),
        "HOME":str(profile),"USERPROFILE":str(profile),
        "HTTP_PROXY":route or None,"HTTPS_PROXY":route or None, "ALL_PROXY":route or None,
        "NO_PROXY":"localhost,127.0.0.1,::1" if route else None,
        "ANTIGRAVITY_PORTABLE_PROXY_ENABLED":"1" if route else None,
    }
    command = "import os; a="+repr(probe)+"; assert all(os.environ.get(k)==v for k,v in a.items())"
    subprocess.run([sys.executable,"-I","-B","-c",command],cwd=root,env=forwarded,check=True)
    prove(forwarded, probe, "agy-configured-proxy" if enabled else "agy-no-proxy")
'''
if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("Disposable Windows only")
root = Path(os.environ["AI_ROOT"]).resolve()
temp = Path(os.environ["RUNNER_TEMP"]).resolve()
if not root.is_relative_to(temp) or (root / ".git").exists():
    raise SystemExit("Never instrument a developer or user package")
menu = root / "tool/antigravity/menu.py"
backup = root / "tmp/env-audit-native-menu.py"
if backup.exists():
    raise SystemExit("Unexpected prior receipt")
backup.parent.mkdir(exist_ok=True)
raw = menu.read_bytes()
keys = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "OS", "TEMP", "TMP", "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS", "PATHEXT", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "GITHUB_ACTIONS"}
env = {k:v for k,v in os.environ.items() if k.upper() in keys}
env.update(QA_INHERITED_SENTINEL="fixture", OPENAI_API_KEY="synthetic",
           GOOGLE_API_KEY="synthetic", GEMINI_API_KEY="synthetic", CODEX_HOME="synthetic",
           HTTP_PROXY="http://127.0.0.1:1", AGY_CLI_DISABLE_AUTO_UPDATE="false",
           TERM="xterm-256color", NO_COLOR="fixture", LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8",
           PATH=str(temp / "AUDIT_HOST_PATH_SENTINEL"))
try:
    backup.write_bytes(raw)
    menu.write_text(FIXTURE, encoding="utf-8", newline="\n")
    cmd = str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe")
    result = subprocess.run([cmd, "/d", "/c", "启动AI.bat --antigravity --antigravity-check"],
                            cwd=root, env=env, stdin=subprocess.DEVNULL, timeout=90)
    if result.returncode:
        raise SystemExit(result.returncode)
finally:
    menu.write_bytes(raw)
    backup.unlink(missing_ok=True)
print("Restored the original menu bytes after the ephemeral Python receipt")
