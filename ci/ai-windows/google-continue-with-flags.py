"""Native Windows control: a quick-resume flag must not start authorization on an empty profile."""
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
OLD = "c168ef5d985cde3eacadc2098a0a80b397aa1a7a"
EDITS = [["def flags_and_command(args):\n    flags = set()\n    index = 0\n    while index < len(args):\n        arg = args[index]\n        if arg == \"--\":\n            break\n        if not arg.startswith(\"-\"):\n            return flags, index\n        name, separator, _ = arg.partition(\"=\")\n        flags.add(name)\n        if not separator and name in VALUE_FLAGS:\n            index += 1\n        index += 1\n    return flags, None\n","def option_tokens_and_command(args):\n    options = []\n    index = 0\n    while index < len(args):\n        arg = args[index]\n        if arg == \"--\":\n            break\n        if not arg.startswith(\"-\"):\n            return options, index\n        name, separator, _ = arg.partition(\"=\")\n        options.append(arg)\n        if not separator and name in VALUE_FLAGS:\n            index += 1\n        index += 1\n    return options, None\n\n\ndef flags_and_command(args):\n    options, command = option_tokens_and_command(args)\n    return {value.partition(\"=\")[0] for value in options}, command\n\n\ndef requests_quick_resume(args):\n    options, command = option_tokens_and_command(args)\n    if command is not None:\n        return False\n    enabled = False\n    for token in options:\n        name, separator, value = token.partition(\"=\")\n        if name in HELP_FLAGS or name in (\"--conversation\", \"--resume\", \"-r\"):\n            return False  # Help or an explicit target owns the launch.\n        if name in (\"--continue\", \"-c\"):\n            if separator and value.casefold() not in (\"true\", \"false\"):\n                return False  # Leave unfamiliar values to the official parser.\n            enabled = not separator or value.casefold() == \"true\"\n    return enabled\n"],["    def stop_empty_resume(self, args):\n        if args not in ([\"--continue\"], [\"-c\"]):\n            return False\n","    def stop_empty_resume(self, args):\n        if not requests_quick_resume(args):\n            return False\n"]]
UNIT = ["    def test_missing_workspace_does_not_lock_out_account_or_redirect_tasks(self):\n","    def test_quick_resume_detects_real_flags_even_with_other_launch_options(self):\n        self.history_empty.return_value = True\n        for args in ([\"--continue\", \"--mode\", \"plan\"], [\"--model\", \"fixture\", \"-c\"],\n                     [\"--continue=true\", \"--settings\", '{\"colorScheme\":\"terminal\"}'],\n                     [\"--mode\", \"plan\", \"-c=false\", \"-c\"], [\"--continue\", \"--print\", \"finish the draft\"]):\n            with (self.subTest(args=args),\n                  patch.object(self.session, \"authorized\", side_effect=AssertionError(\"do not sign in\"))):\n                self.assertEqual(self.session.dispatch(args), 2)\n        self.assertEqual(self.history_empty.call_count, 5)\n\n    def test_quick_resume_does_not_read_history_for_prompt_values_or_other_targets(self):\n        for args in ([\"--print\", \"--continue\"], [\"--prompt-interactive\", \"-c\"], [\"--\", \"--continue\"],\n                     [\"--continue=false\"], [\"--continue\", \"-c=false\"],\n                     [\"--continue=invalid\"], [\"--continue\", \"--conversation\", \"chosen-id\"],\n                     [\"--continue\", \"--resume\", \"chosen-id\"], [\"--continue\", \"--version\"],\n                     [\"conversations\", \"list\", \"--continue\"]):\n            with self.subTest(args=args):\n                self.assertFalse(self.session.stop_empty_resume(args))\n        self.history_empty.assert_not_called()\n\n    def test_missing_workspace_does_not_lock_out_account_or_redirect_tasks(self):\n"]
READY = b"https://accounts.google.com/"
DIAG = b"[AGY-RESUME-EMPTY]"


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
    app = subprocess.Popen([str(cmd),"/d","/v:off","/c","启动AI.bat","--antigravity","--continue","--mode","plan"],
                           cwd=root,stdin=inp,stdout=out,stderr=out)
    cutoff = time.monotonic()+85
    prompted = False
    try:
        while time.monotonic()<cutoff and app.poll() is None:
            view = win["visible_console"]()
            if not prompted and READY in view:
                check(phase=="baseline", "quick resume with no conversations launched native Google authorization")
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
        print(f"AGY_CONTINUE_WITH_FLAGS_CLASSIC phase={phase} cp=950 pending_google_login={prompted} "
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
        if line.startswith("AGY_CONTINUE_WITH_FLAGS_CLASSIC ") and "http" not in line:
            print(line,flush=True)
    safe = [x for x in result.stderr.decode("utf-8","replace").splitlines()
            if x.startswith("AssertionError: ") or x.startswith("subprocess.TimeoutExpired: ")]
    check(result.returncode==0,"real Windows classic check failed: "+"; ".join(safe))


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","test-owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack=runpy.run_path(str(REPO/"tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-agy-continue-flags-",dir=os.environ["RUNNER_TEMP"]) as d:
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
        for args in (("--mode","plan","-c"),("--continue=true","--mode","plan"),("--continue","--print","owned draft text")):
            rc,data=invoke(*args)
            check(rc==2 and DIAG in data and READY not in data,"headless path fell into account handling")
        print("AGY_CONTINUE_WITH_FLAGS_HEADLESS invalid_forms=3/3 stopped_before_auth=True",flush=True)
        suite=source_replace((REPO/TEST).read_bytes().replace(b"\r\n",b"\n"),[UNIT])
        (root/TEST).parent.mkdir(exist_ok=True)
        (root/TEST).write_bytes(suite)
        tmp=root/"antigravity/tmp"
        tests=subprocess.run([str(root/"tool/python/python.exe"),"-I","-B","-X","utf8",str(root/TEST),
             "GoogleMenuTest.test_quick_resume_detects_real_flags_even_with_other_launch_options",
             "GoogleMenuTest.test_quick_resume_does_not_read_history_for_prompt_values_or_other_targets",
             "GoogleMenuTest.test_empty_history_requires_exact_success_and_refuses_resume_before_auth"],
             cwd=root,env={**env,"TEMP":str(tmp),"TMP":str(tmp)},stdin=subprocess.DEVNULL,capture_output=True,timeout=45)
        check(tests.returncode==0 and b"Ran 3 tests" in tests.stderr,
              "Windows packaged unit checks failed: "+tests.stderr.decode("utf-8","replace")[-1200:])
        print(f"AGY_CONTINUE_WITH_FLAGS_UNIT tests=3/3 blob={blob(suite)}",flush=True)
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
        print(f"AGY_CONTINUE_WITH_FLAGS_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)


if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--owned":
        check(os.environ.get("GITHUB_ACTIONS")=="true" and sys.argv[3] in ("baseline","candidate"),
              "owned standalone console only")
        classic(Path(sys.argv[2]),sys.argv[3])
    else:
        main()
