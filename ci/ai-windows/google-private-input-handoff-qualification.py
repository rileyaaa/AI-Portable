"""Observe a private-to-menu keyboard handoff with nonsecret dummy input."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve()
PRODUCT="tool/antigravity/menu.py"
BASE="0c0dc06a21cd3d97f89cce4e95a7a1918d375455"
# This fixed marker is not an authorization code, token, credential, or endpoint.
INERT="OWNED_DUMMY_PRIVATE_INPUT"


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def classic(root):
    eof=runpy.run_path(str(HERE.with_name("google-manual-eof-classified.py")))
    win,physical,hostutil=eof["modules"]()
    dll=physical["K"]
    read=os.open("CONIN$",os.O_RDWR|os.O_BINARY)
    display=os.open("CONOUT$",os.O_RDWR|os.O_BINARY)
    cmd=Path(os.environ["SystemRoot"])/"System32/cmd.exe"
    app=None
    enter=(0x0D,0x1C,13,0)

    def keys(*seq):
        eof["send_ordinary_keys"](physical,read,seq)

    def text(value):
        return [(ord(ch.upper()) if ch.isalnum() else 0,0,ord(ch),0) for ch in value]

    def wait(label,predicate,timeout=45):
        until=time.monotonic()+timeout
        while app.poll() is None and time.monotonic()<until:
            view=win["visible_console"]().decode("utf-8","replace")
            if predicate(view):
                return view
            time.sleep(.20)
        raise AssertionError("owned console missing fixed state: "+label)

    try:
        check(dll.SetConsoleCP(950) and dll.SetConsoleOutputCP(950),"cannot set owned CP950")
        app=subprocess.Popen([str(cmd),"/d","/v:off","/c","启动AI.bat"],cwd=root,
                             stdin=read,stdout=display,stderr=display)
        wait("main picker",lambda v:"AI Portable" in v)
        keys(*text("2"),enter)
        wait("manual Google prompt",lambda v:"https://accounts.google.com/" in v and len(hostutil["current_core"]())==1)
        # EOF, then queued dummy keyboard records. The isolated proxy refuses
        # every connection. No actual auth code is written or supplied.
        keys((0x5A,0x2C,0x1A,0x0008),enter,*text(INERT),enter)
        wait("cancelled to settings",lambda v:"[AGY-AUTH-CANCEL]" in v and "Google 设置" in v
             and not hostutil["current_core"](),timeout=35)
        time.sleep(1)
        view=win["visible_console"]().decode("utf-8","replace")
        seen=INERT in view
        print(f"AGY_INPUT_HANDOFF native_cp950 sentinel_echoed_after_eof={seen} cancelled=True",flush=True)
        # A key supplied after the normal menu becomes visible is not private
        # prompt input and remains a legitimate command.
        keys(*text("0"),enter)
        wait("normal menu back releases provider lock",lambda v:"AI Portable" in v
             and not win["held"](root/".antigravity.instance.lock"))
        keys(*text("0"),enter)
        check(app.wait(timeout=15)==0,"owned BAT did not close normally")
    finally:
        if app is not None and app.poll() is None:
            subprocess.run([str(cmd.with_name("taskkill.exe")),"/pid",str(app.pid),"/t","/f"],
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
            app.wait(timeout=8)
        os.close(read)
        os.close(display)


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","owned runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    proxy_fixture=runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    with tempfile.TemporaryDirectory(prefix="agy-private-handoff-owned-",dir=os.environ["RUNNER_TEMP"]) as t:
        base=Path(t).resolve()
        root,host,archive=base/"便携",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        check(blob((root/PRODUCT).read_bytes())==BASE,"unexpected exact launcher")
        env=win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        with proxy_fixture["rejecting_proxy"]() as (proxy,allowed,hit):
            allowed.set()
            prefs=root/"antigravity/home/menu.json"
            prefs.parent.mkdir(parents=True,exist_ok=True)
            saved=json.dumps({"model":"","effort":"","mode":"","workspace":".","proxy":proxy,"screen":"default"}).encode()
            prefs.write_bytes(saved)
            trial=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(HERE),"--classic",str(root)],
                                 cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE,timeout=115,creationflags=subprocess.CREATE_NEW_CONSOLE)
            for line in trial.stdout.decode("utf-8","replace").splitlines():
                if line.startswith("AGY_INPUT_HANDOFF "):
                    print(line,flush=True)
            check(trial.returncode==0 and b"sentinel_echoed_after_eof=" in trial.stdout and not hit.is_set(),
                  f"classic Windows observation incomplete: rc={trial.returncode}; "
                  f"controlled_diagnostic={trial.stderr.decode('utf-8','replace')[-1600:]}")
            check(prefs.read_bytes()==saved and not list(prefs.parent.rglob("*oauth-token*"))
                  and not list(host.iterdir()) and not win["held"](root/".antigravity.instance.lock"),
                  "fixture mutated preserved state or retained lock")
        stage["assert_unchanged"](root,files)
    print("RESULT=PRIVATE_INPUT_HANDOFF_OBSERVED; fake keystrokes only, no authorization exchange or artifacts",flush=True)


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--classic":
        classic(Path(sys.argv[2]))
    else:
        main()
