"""Native Windows control: an omitted resume ID must not start authorization."""
import ctypes as c
from ctypes import wintypes as wt
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
PRODUCT = "tool/antigravity/menu.py"
TEST = "tests/test_antigravity_menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD = "1a0c46f799ed84e4b84225caa5d14dc8e7e58144"
EDITS = [["            value = args[i]\n            i += 1\n        if name not in MANAGED_FLAGS:\n","            value = args[i]\n            i += 1\n        if name == \"--conversation\":\n            identifier = value.strip()\n            if not identifier or identifier.startswith(\"-\"):\n                # An empty ID or the next flag is not a request to start/sign in.\n                raise PortableError(\"--conversation 缺少会话 ID。请从本机历史列表复制完整 ID。[AGY-OPTION-VALUE]\")\n            normalized[option_index if sep else option_index + 1] = name + \"=\" + identifier if sep else identifier\n        if name not in MANAGED_FLAGS:\n"],["        self.require_workspace()\n        if self.stop_empty_resume(args):\n            return None\n        self.prepare_menu_skills()\n","        self.require_workspace()\n        args = check_file_options(args, self.work, check_workspace=self.require_workspace)\n        if self.stop_empty_resume(args):\n            return None\n        self.prepare_menu_skills()\n"]]
UNIT = ["    def test_google_project_is_a_name_not_the_local_working_directory(self):\n","    def test_explicit_resume_requires_an_id_without_misattributing_prompt_text(self):\n        invalid = ([\"--conversation=\"], [\"--conversation= \\t\"], [\"--conversation\", \"\"],\n                   [\"--conversation\", \"-c\"], [\"--conversation\", \"--continue\"])\n        for argv in invalid:\n            with (self.subTest(argv=argv),\n                  patch.object(menu, \"interactive_console\", return_value=True),\n                  patch.object(self.session, \"authorized\") as auth,\n                  patch.object(self.session, \"native\") as native):\n                with self.assertRaisesRegex(menu.PortableError, r\"\\[AGY-OPTION-VALUE\\]\"):\n                    self.session.dispatch(argv)\n                auth.assert_not_called()\n                native.assert_not_called()\n        for forms, expected in (([\"--conversation= opaque-id \"], [\"--conversation=opaque-id\"]),\n                                ([\"--conversation\", \" opaque-id \"], [\"--conversation\", \"opaque-id\"]),\n                                ([\"--print\", \"--conversation=\"], [\"--print\", \"--conversation=\"])):\n            self.assertEqual(menu.check_file_options(forms, self.work), expected)\n\n    def test_history_menu_cannot_authorize_after_a_flag_is_entered_as_an_id(self):\n        self.session.save(menu.Preferences())\n        with (patch.object(self.session, \"authorized\") as auth,\n              patch.object(self.session, \"native\") as native,\n              self.assertRaisesRegex(menu.PortableError, r\"\\[AGY-OPTION-VALUE\\]\")):\n            self.session.start([\"--conversation\", \"-c\"])\n        auth.assert_not_called()\n        native.assert_not_called()\n\n    def test_google_project_is_a_name_not_the_local_working_directory(self):\n"]
READY = b"https://accounts.google.com/"
DIAG = b"[AGY-OPTION-VALUE]"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def source_replace(raw, edits):
    for a,b in edits:
        a,b = a.encode(),b.encode()
        check(raw.count(a) == 1, "candidate edit anchor shifted")
        raw = raw.replace(a,b,1)
    return raw


def console_eof(k, keyboard):
    class Key(c.Structure):
        _fields_ = [("down", wt.BOOL), ("repeat", wt.WORD), ("virtual", wt.WORD), ("scan", wt.WORD),
                    ("unicode", c.c_uint16), ("control", wt.DWORD)]

    class Record(c.Structure):
        _fields_ = [("kind", wt.WORD), ("key", Key)]

    rows = (Record*4)(Record(1, Key(True,1,0x5a,0x2c,0x1a,0x0008)),
                      Record(1, Key(False,1,0x5a,0x2c,0x1a,0x0008)),
                      Record(1, Key(True,1,0x0d,0x1c,13,0)),
                      Record(1, Key(False,1,0x0d,0x1c,13,0)))
    k.WriteConsoleInputW.argtypes = (wt.HANDLE, c.POINTER(Record), wt.DWORD, c.POINTER(wt.DWORD))
    k.WriteConsoleInputW.restype = wt.BOOL
    n = wt.DWORD()
    check(c.sizeof(Record)==20 and k.WriteConsoleInputW(keyboard, rows, len(rows), c.byref(n))
          and n.value==len(rows), "owned console rejected its EOF key sequence")


def classic(root, phase):
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    k = win["k"]
    inp = os.open("CONIN$",os.O_RDWR|os.O_BINARY)
    out = os.open("CONOUT$",os.O_RDWR|os.O_BINARY)
    keyboard = wt.HANDLE(msvcrt.get_osfhandle(inp))
    check(k.SetConsoleCP(950) and k.SetConsoleOutputCP(950), "owned Windows CP950 unavailable")
    cmd = win["CMD"]
    app = subprocess.Popen([str(cmd),"/d","/v:off","/c","启动AI.bat","--antigravity","--conversation="],
                           cwd=root,stdin=inp,stdout=out,stderr=out)
    cutoff = time.monotonic()+85
    prompted = False
    try:
        while time.monotonic()<cutoff and app.poll() is None:
            view = win["visible_console"]()
            if not prompted and READY in view:
                check(phase=="baseline", "invalid conversation launched native Google authorization")
                prompted=True
                console_eof(k,keyboard)
            time.sleep(.18)
        if app.poll() is None and prompted:
            # Raw Go may need the local retry question answered after EOF.
            app.wait(timeout=8)
        view = win["visible_console"]()
        check(app.poll() is not None, "owned console did not resolve")
        if phase=="baseline":
            check(prompted and app.returncode==130 and DIAG not in view, "baseline did not reach and cancel real sign in")
        else:
            check(not prompted and READY not in view and DIAG in view and app.returncode==2,
                  "candidate did not give a local diagnostic before sign-in")
        print(f"AGY_EMPTY_CONVERSATION_CLASSIC phase={phase} cp=950 pending_google_login={prompted} "
              f"exit={app.returncode} no_auth_code_sent=True",flush=True)
    finally:
        if app.poll() is None:
            subprocess.run([str(cmd.with_name("taskkill.exe")),"/pid",str(app.pid),"/t","/f"],
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=7)
            app.wait(timeout=8)
        os.close(inp)
        os.close(out)


def run_classic(root, env, phase):
    result = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(HERE),"--owned",str(root),phase],cwd=root,
                            env=env,stdin=subprocess.DEVNULL,capture_output=True,
                            creationflags=subprocess.CREATE_NEW_CONSOLE,timeout=112)
    for line in result.stdout.decode("utf-8","replace").splitlines():
        if line.startswith("AGY_EMPTY_CONVERSATION_CLASSIC ") and "http" not in line:
            print(line,flush=True)
    safe = [x for x in result.stderr.decode("utf-8","replace").splitlines()
            if x.startswith("AssertionError: ") or x.startswith("subprocess.TimeoutExpired: ")]
    check(result.returncode==0,"real Windows classic check failed: "+"; ".join(safe))


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","test-owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack=runpy.run_path(str(REPO/"tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-agy-missing-resume-id-",dir=os.environ["RUNNER_TEMP"]) as d:
        base=Path(d).resolve()
        root,host,archive=base/"owned",base/"unrelated",base/"public-rc.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        env=win["fixture_environment"](host)
        for name in ("OPENAI_API_KEY","GOOGLE_API_KEY","GEMINI_API_KEY"):
            env.pop(name,None)
        product=root/PRODUCT
        original=product.read_bytes()
        check(blob(original)==OLD,"different product baseline")
        revised=source_replace(original,EDITS)
        if os.environ.get("AI_PORTABLE_PACK_ONLY") == "1":
            product.write_bytes(revised)
            print(f"AGY_RESUME_PACK_ONLY source={OLD} candidate={blob(revised)} behavior_run_not_repeated=True",flush=True)
        else:
            cmd=win["CMD"]
            def invoke(*args):
                r=subprocess.run([str(cmd),"/d","/v:off","/c","启动AI.bat","--antigravity",*args],
                                 cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=65)
                return r.returncode,r.stdout+b"\n"+r.stderr
            good,data=invoke("--version")
            check(good==0 and b"1.5.29" in data,"pinned native CLI/actual BAT control failed")
            run_classic(root,env,"baseline")
            product.write_bytes(revised)
            run_classic(root,env,"candidate")
            for args in (("--conversation= ",),("--conversation","-c"),("--conversation","--continue")):
                rc,data=invoke(*args)
                check(rc==2 and DIAG in data and READY not in data,"headless path fell into account handling")
            print("AGY_EMPTY_CONVERSATION_HEADLESS invalid_forms=3/3 stopped_before_auth=True",flush=True)
            suite=source_replace((REPO/TEST).read_bytes().replace(b"\r\n",b"\n"),[UNIT])
            (root/TEST).parent.mkdir(exist_ok=True)
            (root/TEST).write_bytes(suite)
            tmp=root/"antigravity/tmp"
            tests=subprocess.run([str(root/"tool/python/python.exe"),"-I","-B","-X","utf8",str(root/TEST),
                 "GoogleMenuTest.test_explicit_resume_requires_an_id_without_misattributing_prompt_text",
                 "GoogleMenuTest.test_history_menu_cannot_authorize_after_a_flag_is_entered_as_an_id",
                 "GoogleMenuTest.test_missing_start_value_stops_before_any_sign_in"],
                 cwd=root,env={**env,"TEMP":str(tmp),"TMP":str(tmp)},stdin=subprocess.DEVNULL,capture_output=True,timeout=45)
            check(tests.returncode==0 and b"Ran 3 tests" in tests.stderr,
                  "Windows packaged unit checks failed: "+tests.stderr.decode("utf-8","replace")[-1200:])
            print(f"AGY_EMPTY_CONVERSATION_UNIT tests=3/3 blob={blob(suite)}",flush=True)
            check(not list(host.iterdir()) and not list((root/"antigravity/home").rglob("*oauth-token*")),
                  "test changed unrelated Windows profiles or recorded login")
        files[PRODUCT]=item(revised)
        template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
        owner=pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                        lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        stage["assert_unchanged"](root,files)
        print(f"AGY_EMPTY_CONVERSATION_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)


if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--owned":
        check(os.environ.get("GITHUB_ACTIONS")=="true" and sys.argv[3] in ("baseline","candidate"),
              "owned standalone console only")
        classic(Path(sys.argv[2]),sys.argv[3])
    else:
        main()
