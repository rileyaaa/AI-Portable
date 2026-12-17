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
NEW="4637a380c4b9ad18510681cada05c781301f31f5"
OWNER="99ef5f546aca2b80141682dfcfee7378e854cb9d4c2a92f8208b3138ed961ded"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
EDITS=json.loads(r'''[["    finally:\n        if not kernel.SetConsoleMode(handle, mode.value):\n            raise PortableError(\"无法恢复输入模式，请重新打开启动器。[AGY-RESTORE]\")\n\n\ndef relay_manual_console","    finally:\n        # These buffered events belong to the private authorization step.\n        # Drop them before returning to a menu with input echo enabled.\n        flush = kernel.FlushConsoleInputBuffer\n        flush.argtypes = (wintypes.HANDLE,)\n        flush.restype = wintypes.BOOL\n        cleared = flush(handle)\n        if not cleared:\n            # Some launchers inherit a read-only handle to the console input.\n            # Reopen that same console device, never a disk file or a pipe.\n            with contextlib.suppress(OSError):\n                with open(\"CONIN$\", \"r+b\", buffering=0) as console_input:\n                    reopened = wintypes.HANDLE(msvcrt.get_osfhandle(console_input.fileno()))\n                    cleared = flush(reopened)\n        if not kernel.SetConsoleMode(handle, mode.value):\n            raise PortableError(\"无法恢复输入模式，请重新打开启动器。[AGY-RESTORE]\")\n        if not cleared:\n            # Do not let the provider menu read pending authorization input.\n            say(\"无法确认清除待处理的 Google 授权输入，请关闭此终端窗口后重试。[AGY-AUTH-INPUT]\")\n            raise SystemExit(2)\n\n\ndef relay_manual_console"]]''')
# This fixed marker is not an authorization code, token, credential, or endpoint.
INERT="OWNEDDUMMYPRIVATEINPUT"


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}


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
        check(not seen, "private test input was echoed after the handoff")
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
    probes=runpy.run_path(str(HERE.with_name("login-probe.py")))
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-private-handoff-owned-",dir=os.environ["RUNNER_TEMP"]) as t:
        base=Path(t).resolve()
        root,host,archive=base/"便携",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        def owner():
            return pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        product=root/PRODUCT
        data=product.read_bytes()
        check(owner()==OWNER and blob(data)==BASE,"unexpected exact launcher")
        for a,b in EDITS:
            a,b=a.encode(),b.encode()
            check(data.count(a)==1,"private handoff patch anchor differs")
            data=data.replace(a,b,1)
        check(blob(data)==NEW,"expected candidate bytes differ")
        product.write_bytes(data)
        files[PRODUCT]=item(data)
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
            check(trial.returncode==0 and b"sentinel_echoed_after_eof=False" in trial.stdout and not hit.is_set(),
                  f"classic Windows observation incomplete: rc={trial.returncode}; "
                  f"controlled_diagnostic={trial.stderr.decode('utf-8','replace')[-1600:]}")
            # Verify the real signed-out CLI still handles an ordinary
            # explicit retry in ConPTY, with no browser open or submission.
            with win["Console"](root,env,codepage=936,columns=512) as ui:
                ui.need("AI Portable")
                ui.send("2")
                ui.need("复制下方完整网址")
                ui.need_google_link(probes["has_google_signin_url"])
                ui.send("\x1a")
                ui.need("[AGY-AUTH-CANCEL]")
                ui.need("S=重新开始会话")
                ui.send("S")
                ui.need("复制下方完整网址")
                ui.need_google_link(probes["has_google_signin_url"])
                ui.send("\x1a")
                ui.need("[AGY-AUTH-CANCEL]")
                ui.need("S=重新开始会话")
                ui.send("0")
                ui.need("AI Portable")
                ui.send("0")
                ui.finish()
                check(b"[AGY-AUTH-INPUT]" not in ui.text and not hit.is_set(),
                      "known interactive private input or expected explicit retry was blocked")
            print("AGY_INPUT_HANDOFF real_ConPTY_CP936_explicit_retry_and_return_remain_available",flush=True)
            check(prefs.read_bytes()==saved and not list(prefs.parent.rglob("*oauth-token*"))
                  and not list(host.iterdir()) and not win["held"](root/".antigravity.instance.lock"),
                  "fixture mutated preserved state or retained lock")
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                       lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        stage["assert_unchanged"](root,files)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        print(f"AGY_PRIVATE_HANDOFF_PRODUCT git={blob(data)} sha={item(data)['sha256']} "
              f"owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=PRIVATE_INPUT_HANDOFF_FIXED; Windows console; no authorization exchange or artifacts",flush=True)


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--classic":
        classic(Path(sys.argv[2]))
    else:
        main()
