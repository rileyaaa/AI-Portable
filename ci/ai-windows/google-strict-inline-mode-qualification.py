"""Qualify the official no-alternate-buffer option in the portable Windows menu."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE=Path(__file__).resolve()
PRODUCT="tool/antigravity/menu.py"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD="76cfbf5483c590c52515147b2fcbd2085e789fea"
NEW="a3b85a16bbf20a055381880f9d1e98d063a984d6"
OWNER="990d213585dab9e316839def23c1dcb87fdd3beb88fcc5f701651af1b5aaa213"
EDITS=json.loads(r'''[["SCREENS = {\"always\": \"减少闪烁（全屏缓冲）\", \"default\": \"终端原位显示\"}","SCREENS = {\"always\": \"减少闪烁（全屏缓冲）\", \"default\": \"终端原位显示（特殊页面可切屏）\",\n           \"never\": \"始终原位显示（不切备用缓冲）\"}"]]''')


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def item(data):
    return {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}


def cancel_with_saved_choice(root, host_env, tools, *, chose):
    with tools["Console"](root,host_env,columns=200,codepage=950 if chose else 936) as term:
        term.need("AI Portable")
        term.send("G")
        term.need("Google 设置")
        term.send("4")
        term.need("终端显示：")
        term.send("T")
        term.need("仅下次启动生效")
        term.need("3) 始终原位显示（不切备用缓冲）")
        term.send("３" if chose else "0")
        term.need("终端显示：始终原位显示（不切备用缓冲）")
        term.send("0")
        term.need("AI Portable")
        term.send("0")
        term.finish()
        check(b"https://accounts.google.com/" not in term.text,"appearance settings started authorization")


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","disposable Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="agy-official-never-render-",dir=os.environ["RUNNER_TEMP"]) as t:
        base=Path(t).resolve()
        root,host,archive=base/"便携 终端",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        def owner():
            return pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        env=tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        product=root/PRODUCT
        old=product.read_bytes()
        check(owner()==OWNER and blob(old)==OLD,"exact original shipping tree differs")
        initial={"model":"","effort":"","mode":"plan","proxy":"http://127.0.0.1:1",
                 "workspace":".","screen":"default","proxy_last":""}
        saved=root/"antigravity/home/menu.json"
        saved.parent.mkdir(parents=True,exist_ok=True)
        saved.write_text(json.dumps(initial),encoding="utf-8")
        native=root/"antigravity/home/.gemini/antigravity-cli/settings.json"
        native.parent.mkdir(parents=True,exist_ok=True)
        native_original=b'{"colorScheme":"dark"}'
        native.write_bytes(native_original)
        olddefs=runpy.run_path(str(product))
        check("never" not in olddefs["SCREENS"] and "default" in olddefs["SCREENS"],"baseline did not lack strict inline menu option")
        text=old.decode()
        for a,b in EDITS:
            check(text.count(a)==1,"source option anchor differs")
            text=text.replace(a,b,1)
        data=text.encode()
        check(blob(data)==NEW,"exact appearance candidate differs")
        product.write_bytes(data)
        files[PRODUCT]=item(data)
        cancel_with_saved_choice(root,env,tools,chose=True)
        preference_bytes=saved.read_bytes()
        wanted={**initial,"screen":"never"}
        got=json.loads(preference_bytes)
        check({**{"proxy_last":""},**got}==wanted,"menu reset more than the chosen renderer")
        cancel_with_saved_choice(root,env,tools,chose=False)
        check(saved.read_bytes()==preference_bytes,"reopen or cancels changed saved appearance")
        print("AGY_STRICT_INLINE real_CP950_choose_CP936_reopen saved=never other_preferences_unchanged",flush=True)

        m=runpy.run_path(str(product))
        prefs=m["Preferences"].read(saved)
        argv=m["session_args"]([],prefs,interactive_display=True)
        snapshot=json.loads(argv[argv.index("--settings")+1])
        check(snapshot=={"altScreenMode":"never"} and "--sandbox" in argv
              and "--settings" not in m["session_args"](["--print","inert"],prefs,interactive_display=True),
              "settings were not applied before spawn to interactive invocations only")
        work=root/"work"
        work.mkdir(exist_ok=True)
        file=work/"native-display.fixture.json"
        file.write_text(json.dumps(snapshot),encoding="utf-8")
        # Use the real bundled core's local conversation reader; it parses
        # the actual display snapshot without logging in or reaching chat UI.
        job=subprocess.run([str(tools["CMD"]),"/d","/v:off","/c","启动AI.bat","--antigravity",
                            "--settings",file.name,"conversations","list","--limit","1"],
                           cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,timeout=65)
        check(job.returncode==0 and b"No saved conversations found." in job.stdout
              and b"https://accounts.google.com/" not in job.stdout,
              f"real unauthenticated CLI did not accept the official display payload: rc={job.returncode}")
        check(native.read_bytes()==native_original and saved.read_bytes()==preference_bytes and not list(host.iterdir())
              and not list(saved.parent.rglob("*oauth-token*")) and not tools["held"](root/".antigravity.instance.lock"),
              "appearance changed official settings, account slots, host, or lock")
        print("AGY_STRICT_INLINE payload=official_native_local_command_accepted; no_chat_appearance_claim",flush=True)

        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                       lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        stage["assert_unchanged"](root,files)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        print(f"AGY_STRICT_INLINE_CANDIDATE git={blob(data)} sha={item(data)['sha256']} owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=STRICT_INLINE_OPTION_AVAILABLE; exact pinned app; no Google account or artifact",flush=True)


if __name__=="__main__":
    main()
