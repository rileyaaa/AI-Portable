"""Check missing Google launch values never trigger manual auth in a real Windows console."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time

HERE=Path(__file__).resolve()
PRODUCT="tool/antigravity/menu.py"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
ORIGINAL="a3b85a16bbf20a055381880f9d1e98d063a984d6"
UPDATED="0c0dc06a21cd3d97f89cce4e95a7a1918d375455"
OWNER="867481c7d39d578e1cce6b98b6479b39c43ee193542b05b9c5f060bba6e60c56"
EDITS=json.loads(r'''[["            value = args[i]\n            i += 1\n        if name == \"--conversation\":","            value = args[i]\n            i += 1\n            if name in REQUIRED_START_VALUES - {\"--conversation\"} and (\n                    not value.strip() or value.startswith(\"-\")):\n                # A following switch is not a model, effort or mode value.\n                # Do not replace the native diagnosis with a sign-in prompt.\n                raise PortableError(f\"{name} 缺少参数。请先补齐再启动 Google CLI。[AGY-OPTION-VALUE]\")\n        if name == \"--conversation\":"]]''')
ARGS=(("--mode","--version"),("--model","--help"),("--effort","--continue"))
DIAGNOSTIC=b"[AGY-OPTION-VALUE]"
NO_ACCOUNT="尚未登录，请在 Antigravity 菜单中登录 Google。".encode()


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def driver(stage,base):
    source=stage["public_source"]("ci/ai-windows/public-launchers.py","f971d4708c6b1de8dd70563d1ede922f4fcdb3ff")
    anchor=b'        argv = [str(CMD), "/d", "/v:off", "/c"]\n'
    case=r'''        if os.environ.pop("AI_PUBLIC_OWNED_AGY_MISSING_VALUE", "") == "1":
            rc=subprocess.call([*argv,"\u542f\u52a8AI.bat","--antigravity","--mode","--version"],
                               stdin=keyboard,stdout=display,stderr=display)
            os.write(display,f"FIXTURE_BAD_MODE_EXIT={rc}\r\nFIXTURE_PARENT_CP_RESTORED\r\n".encode("ascii"))
            return
'''.encode("ascii")
    check(source.count(anchor)==1,"owned Console driver hook differs")
    path=base/"missing-arg-console.py"
    path.write_bytes(source.replace(anchor,anchor+case,1))
    return runpy.run_path(str(path))


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="google-missing-value-next-switch-",dir=os.environ["RUNNER_TEMP"]) as d:
        base=Path(d).resolve()
        root,host,archive=base/"便携",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        def owner():
            return pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        product=root/PRODUCT
        raw=product.read_bytes()
        check(owner()==OWNER and blob(raw)==ORIGINAL,"unexpected product source tree")
        tools=driver(stage,base)
        env=tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        prefs=root/"antigravity/home/menu.json"
        prefs.parent.mkdir(parents=True,exist_ok=True)
        frozen=b'{"model":"","effort":"","mode":"","proxy":"http://127.0.0.1:1","workspace":".","screen":"never"}'
        prefs.write_bytes(frozen)
        direct=[str(tools["CMD"]),"/d","/v:off","/c","启动AI.bat","--antigravity"]
        lock=root/".antigravity.instance.lock"

        def call(*args):
            outcome=subprocess.run([*direct,*args],cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=65)
            return outcome.returncode,outcome.stdout+outcome.stderr

        def fixture_console(cp):
            return tools["Console"](root,dict(env,AI_PUBLIC_OWNED_AGY_MISSING_VALUE="1"),columns=180,codepage=cp)

        with fixture_console(950) as original:
            original.need("复制下方完整网址",timeout=60)
            check(tools["held"](lock) and DIAGNOSTIC not in original.text,
                  "original fixture did not enter manual auth for the missing value")
            # Exit this disposable console; do not open or submit any authorization input.
        until=time.monotonic()+12
        while tools["held"](lock) and time.monotonic()<until:
            time.sleep(.12)
        check(not tools["held"](lock),"old test left lock held")
        print("AGY_NEXT_SWITCH before=ordinary_CP950_console_incorrectly_enters_manual_sign_in",flush=True)

        for x,y in EDITS:
            x,y=x.encode(),y.encode()
            check(raw.count(x)==1,"required value source anchor changed")
            raw=raw.replace(x,y,1)
        check(blob(raw)==UPDATED,"expected candidate bytes differ")
        product.write_bytes(raw)
        files[PRODUCT]=item(raw)

        for args in ARGS:
            rc,data=call(*args)
            check(rc==2 and DIAGNOSTIC in data and args[0].encode() in data and NO_ACCOUNT not in data,
                  f"missing value was not diagnosed before auth: {args[0]} rc={rc}")
        print("AGY_NEXT_SWITCH after=3_required_options_return_rc2_without_authorization",flush=True)
        with fixture_console(936) as candidate:
            candidate.need("[AGY-OPTION-VALUE]",timeout=65)
            candidate.need("FIXTURE_BAD_MODE_EXIT=2")
            candidate.finish()
            check(b"https://accounts.google.com/" not in candidate.text
                  and "复制下方完整网址".encode() not in candidate.text,"missing mode began authorization")
        rc,data=call("--mode","plan","--version")
        check(rc==0 and b"1.5.29" in data and DIAGNOSTIC not in data,"valid mode followed by help/version no longer works")
        rc,data=call("--print","--model --help")
        check(rc==1 and NO_ACCOUNT in data and DIAGNOSTIC not in data,
              "opaque prompt text incorrectly counted as launch options")
        check(prefs.read_bytes()==frozen and not list(prefs.parent.rglob("*oauth-token*")) and not list(host.iterdir())
              and not tools["held"](lock),"option diagnosis changed saved settings, user state or lock")
        print("AGY_NEXT_SWITCH after=valid_native_version_and_opaque_prompt_keep_original_behavior",flush=True)

        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                       lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        stage["assert_unchanged"](root,files)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        print(f"AGY_NEXT_SWITCH_PRODUCT git={blob(raw)} sha={item(raw)['sha256']} owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=INVALID_GOOGLE_LAUNCH_NO_UNEXPECTED_SIGN_IN; real pinned CLI; no accounts or artifacts",flush=True)


if __name__=="__main__":
    main()
