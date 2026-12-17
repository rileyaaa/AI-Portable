"""Cancel the actual Google offline check in a dedicated disposable Windows console."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE=Path(__file__).resolve()
REPO=HERE.parents[2]
PRODUCT="run-ai.ps1"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD="3da3c56fc922e3b195f9036a672ee9907c1be92d"
EDITS=[["$googleManualLogin = $provider -eq 'antigravity' -and $forward.Count -in @(1,2) -and","$googleOfflineCheck = $provider -eq 'antigravity' -and $forward.Count -eq 1 -and $forward[0] -ceq '--antigravity-check'\n$googleManualLogin = $provider -eq 'antigravity' -and $forward.Count -in @(1,2) -and"],["($codexNonInteractiveTask -or $googleManualLogin -or $codexAccountLogin)","($codexNonInteractiveTask -or $googleManualLogin -or $googleOfflineCheck -or $codexAccountLogin)"]]
BEGIN=b"PDF_CPP_RUNTIME=MSVCP140_NOT_PINNED"
OK=b"ANTIGRAVITY_OFFLINE_CHECK=OK"


def check(ok,note):
    if not ok:
        raise AssertionError(note)


def item(data):
    return dict(size=len(data),sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def cmdline(win):
    return [str(win["CMD"]),"/d","/v:off","/c","启动AI.bat","--antigravity","--antigravity-check"]


def interrupt(root,env,win,phase,wanted):
    started=threading.Event()
    collected=[]
    cmd=win["CMD"]
    guard=root/".antigravity.instance.lock"
    with subprocess.Popen(cmdline(win),cwd=root,env=env,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          creationflags=subprocess.CREATE_NEW_CONSOLE) as child:
        def pump():
            while line:=child.stdout.readline():
                collected.append(line)
                if BEGIN in line:
                    started.set()
        reader=threading.Thread(target=pump,daemon=True)
        reader.start()
        try:
            deadline=time.monotonic()+95
            while not started.wait(.2) and child.poll() is None and time.monotonic()<deadline:
                pass
            check(started.is_set() and child.poll() is None and win["held"](guard),
                  "owned native package check did not reach a live diagnostic before Ctrl+C")
            binding=root/".test-owned-console.json"
            nonce=uuid.uuid4().hex
            binding.write_text(json.dumps({"target_pid":child.pid,"nonce":nonce}),encoding="utf-8")
            try:
                sent=subprocess.run([sys.executable,"-I","-B",str(HERE.with_name("codex-console-ctrl-c.py")),
                                     "--send-owned-ctrl-c",str(child.pid)],cwd=root,
                      env=dict(env,AI_PORTABLE_FIXTURE_CONSOLE_NONCE=nonce,GITHUB_ACTIONS="true"),
                      stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                      creationflags=subprocess.CREATE_NO_WINDOW,timeout=12)
                check(sent.returncode==0,"test-owned Windows Console Ctrl+C dispatch failed")
            finally:
                binding.unlink(missing_ok=True)
            child.wait(timeout=25)
            reader.join(5)
            raw=b"".join(collected)
            check(child.returncode==wanted and OK not in raw and b"https://accounts.google.com/" not in raw,
                  f"interrupted offline check gave rc={child.returncode}, wanted={wanted}, success_marker={OK in raw}")
            print(f"AGY_OFFLINE_CANCEL phase={phase} rc={child.returncode} actual_check_started=True "
                  "full_success_marker=False no_signin=True",flush=True)
        finally:
            if child.poll() is None:
                subprocess.run([str(cmd.with_name("taskkill.exe")),"/pid",str(child.pid),"/t","/f"],
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False,timeout=9)
                child.wait(timeout=8)
            reader.join(6)
    check(not win["held"](guard),"interrupted check kept the portable Google lock")


def check_normal(root,env,win,phase,expected,receipt):
    r=subprocess.run(cmdline(win),cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT,timeout=98)
    check(r.returncode==expected and receipt in r.stdout and b"https://accounts.google.com/" not in r.stdout,
          f"ordinary offline diagnostic rc={r.returncode} did not match {phase}")
    print(f"AGY_OFFLINE_CANCEL phase={phase} rc={expected} actual_check_started=True no_signin=True",flush=True)


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack=runpy.run_path(str(REPO/"tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-agy-offline-cancel-",dir=os.environ["RUNNER_TEMP"]) as d:
        scope=Path(d).resolve()
        root,host,archive=scope/"owned",scope/"unrelated",scope/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        env=win["fixture_environment"](host)
        for key in ("GOOGLE_API_KEY","GEMINI_API_KEY","OPENAI_API_KEY"):
            env.pop(key,None)
        product=root/PRODUCT
        original=product.read_bytes()
        check(blob(original)==OLD,"not the exact currently shipped entry point")
        revised=original
        for a,b in EDITS:
            a,b=a.encode(),b.encode()
            check(revised.count(a)==1,"candidate source anchor shifted")
            revised=revised.replace(a,b,1)
        interrupt(root,env,win,"baseline",0)
        product.write_bytes(revised)
        interrupt(root,env,win,"candidate",130)
        check_normal(root,env,win,"uninterrupted-success",0,OK)
        prefs=root/"antigravity/home/menu.json"
        bad=b'{"model":'
        prefs.write_bytes(bad)
        check_normal(root,env,win,"ordinary-preferences-unavailable",2,b"ANTIGRAVITY_OFFLINE_CHECK=PREFERENCES_UNAVAILABLE")
        check(prefs.read_bytes()==bad and not list(host.iterdir())
              and not list(prefs.parent.rglob("*oauth-token*")),"changed caller profile, login or settings")
        files[PRODUCT]=item(revised)
        template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
        own=pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                        lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        stage["assert_unchanged"](root,files)
        print(f"AGY_OFFLINE_CANCEL_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={own} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)


if __name__=="__main__":
    main()
