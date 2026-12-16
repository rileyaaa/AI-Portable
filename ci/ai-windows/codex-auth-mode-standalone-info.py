"""Windows compare standalone Codex help/version with launcher-only auth switches."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE=Path(__file__).resolve()
REPO=HERE.parents[2]
PRODUCT="run-codex.ps1"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD="7064efd6ddaaf4cf752124a5b1bc259720b24059"
EDITS=[["# Strictly standalone native information needs no credential mode or recovery.\r\n# Never apply this shortcut to combined or positional arguments.\r\n$StandaloneCodexInfoArg = if ($args.Count -eq 1 -and [string]$args[0] -cin @('--version','-V','--help','-h')) {\r\n    [string]$args[0]\r\n} else { '' }\r\n",""],["# Match the same two native arguments accepted by the status handler after\r\n","# A native help/version request needs no credential recovery. Launcher-only\r\n# options have already been stripped; combined native or positional values\r\n# must still take the normal guarded path.\r\n$StandaloneCodexInfoArg = if ($CodexLaunchArgs.Count -eq 1 -and $CodexLaunchArgs[0] -cin @('--version','-V','--help','-h')) {\r\n    $CodexLaunchArgs[0]\r\n} else { '' }\r\n\r\n# Match the same two native arguments accepted by the status handler after\r\n"]]
VERSION=b"codex-cli 0.177.3"
HELP=b"Usage: codex"
NAMES={"auth.json","auth-browser.json","auth-account-json.json","mode","auth-transition.block"}
ACTIVE=b'{"auth_mode":"chatgpt","tokens":{"access_token":"owned-mock-active","refresh_token":"synthetic-never-sent"}}'


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return dict(size=len(data),sha256=hashlib.sha256(data).hexdigest())


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def profile(home):
    return {p.name:p.read_bytes() for p in home.iterdir() if p.is_file() and
            (p.name in NAMES or p.name.startswith("auth.json.invalid-transition-"))}


def seed(home, records):
    # Scope is only this test's owned extracted archive, never a user profile.
    for key in profile(home):
        (home/key).unlink()
    for key,value in records.items():
        (home/key).write_bytes(value)


def config(root,url,key):
    values={"OPENAI_API_KEY":key,"CODEX_AUTH_MODE":"menu","CODEX_PROVIDER_MODE":"custom_provider",
            "CODEX_BASE_URL":url,"CODEX_MODEL":"owned-fixture-help","CODEX_PROXY_ENABLED":"false",
            "CODEX_ENABLE_PLUGINS":"false","CODEX_DISABLE_APPS":"true"}
    (root/"env.local.ps1").write_bytes("".join(f'$env:{k}="{v}"\n' for k,v in values.items()).encode())


def call(root,env,windows,args):
    cmd=windows["CMD"]
    target=root/"启动AI.bat"
    line=f'"{cmd}" /d /v:off /s /c ""{target}" --codex {" ".join(args)}"'
    r=subprocess.run(line,executable=str(cmd),cwd=root,env=env,stdin=subprocess.DEVNULL,
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=85)
    reply=r.stdout
    check(b"https://auth.openai.com/" not in reply and b"owned-mock-active" not in reply,
          "information/validation fixture unexpectedly displayed an authorization or token")
    return r.returncode,reply


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","owned Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    windows=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    net=runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    pack=runpy.run_path(str(REPO/"tool/package-release.py"))
    with tempfile.TemporaryDirectory(prefix="owned-codex-auth-info-",dir=os.environ["RUNNER_TEMP"]) as d:
        base=Path(d).resolve()
        root,host,archive=base/"owned",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        env=windows["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        home=root/"home"
        product=root/PRODUCT
        original=product.read_bytes()
        check(blob(original)==OLD,"wrong source baseline")
        revised=original
        for x,y in EDITS:
            x,y=x.encode(),y.encode()
            check(revised.count(x)==1,"candidate anchor is not unique")
            revised=revised.replace(x,y,1)
        dirty={"mode":b"api","auth.json":ACTIVE,"auth-transition.block":b"owned-noncredential-marker"}
        with net["closed_model_service"]() as (url,posts):
            seed(home,{})
            config(root,url,"")
            rc,data=call(root,env,windows,("--version",))
            check(rc==0 and VERSION in data,"standalone native control couldn't report version")
            rc,data=call(root,env,windows,("--portable-auth","api","--version"))
            check(rc!=0 and VERSION not in data and b"OPENAI_API_KEY" in data,
                  "baseline failed to reproduce API Key requirement for a native version request")
            print(f"CODEX_PROVIDER_INFO before=named-api-without-key rc={rc} native_version=False",flush=True)

            seed(home,dirty)
            config(root,url,"fixture-api-key-not-a-secret")
            rc,data=call(root,env,windows,("--portable-auth","last","--version"))
            moved=profile(home)
            check(rc==0 and VERSION in data and "严格便携模式已启动".encode() in data
                  and "auth-transition.block" not in moved and "auth.json" not in moved
                  and [body for name,body in moved.items() if ".invalid-transition-" in name]==[ACTIVE],
                  "original mode-qualified version did not reproduce authentication recovery")
            print("CODEX_PROVIDER_INFO before=auth-last rc=0 native_version=True but_moved_auth=True",flush=True)

            product.write_bytes(revised)
            seed(home,dirty)
            config(root,url,"")
            for cmd,token in (
                 (("--portable-auth","api","--version"),VERSION),
                 (("--portable-auth","last","--version"),VERSION),
                 (("--portable-auth=browser","--version"),VERSION),
                 (("--portable-auth=account_json","--help"),HELP)):
                rc,data=call(root,env,windows,cmd)
                check(rc==0 and token in data and "严格便携模式已启动".encode() not in data
                      and profile(home)==dirty,"candidate did more than display native help or version")
                print(f"CODEX_PROVIDER_INFO after={cmd[0]}:{cmd[-1]} rc=0 preserved_auth=True native=True",flush=True)
            for args in (("--portable-auth=unknown","--version"),("--portable-auth","browser","--version","-m")):
                rc,data=call(root,env,windows,args)
                check(rc!=0 and VERSION not in data and HELP not in data,
                      "invalid or combined native argument was promoted to a read-only shortcut")
            check(not posts.is_set(),"diagnostics sent a model request")
            print("CODEX_PROVIDER_INFO combined_guard=2/2 no_request=True",flush=True)
        check(not list(host.iterdir()),"info test wrote to unrelated profile")
        files[PRODUCT]=item(revised)
        template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
        own=pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                        lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        stage["assert_unchanged"](root,files)
        print(f"CODEX_PROVIDER_INFO_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={own} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)


if __name__=="__main__":
    main()
