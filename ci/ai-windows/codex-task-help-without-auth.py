"""Native Codex task help must not ask for API keys or move credentials."""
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
OLD="5e220825cbed79ce3b60fb7d9bfd1dbc14310623"
NEW="b963bae75f34b2da0e38b27853619b581d4e4c1f"
OLD_OWNER="7a9480fc71591e79667bf2041ca3f6dbf21679dead6f4205491f47b4ea56ec95"
PRODUCTS=(PRODUCT,"Version_History/YOLO mode专用包-run-codex.ps1","Version_History/常用模式专用包-run-codex.ps1")
EDITS=json.loads(r'''[["# A native help/version request needs no credential recovery. Launcher-only\r\n# options have already been stripped; combined native or positional values\r\n# must still take the normal guarded path.\r\n$StandaloneCodexInfoArg = if ($CodexLaunchArgs.Count -eq 1 -and $CodexLaunchArgs[0] -cin @('--version','-V','--help','-h')) {\r\n    $CodexLaunchArgs[0]\r\n} else { '' }\r\n\r\n","# These exact native help/version forms only ask the pinned parser for usage.\r\n# Match launcher-filtered tokens, not prompt text after '--' or mixed flags.\r\n$nativeHelpFlags = @('--help','-h')\r\n$StandaloneCodexInfo = ($CodexLaunchArgs.Count -eq 1 -and $CodexLaunchArgs[0] -cin @('--version','-V','--help','-h')) -or\r\n    ($CodexLaunchArgs.Count -eq 2 -and $CodexLaunchArgs[0] -cin @('exec','e','review','resume','fork','completion') -and\r\n        $CodexLaunchArgs[1] -cin $nativeHelpFlags) -or\r\n    ($CodexLaunchArgs.Count -eq 3 -and $CodexLaunchArgs[0] -cin @('exec','e') -and\r\n        $CodexLaunchArgs[1] -cin @('resume','fork','review') -and $CodexLaunchArgs[2] -cin $nativeHelpFlags)\r\n\r\n"],["if (-not $StandaloneCodexInfoArg) {","if (-not $StandaloneCodexInfo) {"],["if ($StandaloneCodexInfoArg) {\r\n    $versionExit = Invoke-CodexChildInteractive -LaunchArgs @($StandaloneCodexInfoArg)\r\n    exit $versionExit\r\n}","if ($StandaloneCodexInfo) {\r\n    $infoExit = Invoke-CodexChildInteractive -LaunchArgs @($CodexLaunchArgs)\r\n    exit $infoExit\r\n}"]]''')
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
    template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="owned-codex-task-help-",dir=os.environ["RUNNER_TEMP"]) as d:
        base=Path(d).resolve()
        root,host,archive=base/"owned",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()

        def owner():
            return pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})

        env=windows["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        home=root/"home"
        product=root/PRODUCT
        original=product.read_bytes()
        check(owner()==OLD_OWNER and blob(original)==OLD,"wrong source baseline")
        check(all((root/p).read_bytes()==original for p in PRODUCTS),"mode launchers differ")
        revised=original
        for x,y in EDITS:
            x,y=x.encode(),y.encode()
            check(revised.count(x)==1,"candidate anchor is not unique")
            revised=revised.replace(x,y,1)
        check(blob(revised)==NEW,"exact candidate bytes differ")
        dirty={"mode":b"api","auth.json":ACTIVE,"auth-transition.block":b"owned-noncredential-marker"}

        def native_usage(data, command):
            return b"Usage:" in data and command in data

        with net["closed_model_service"]() as (url,posts):
            seed(home,{})
            config(root,url,"")
            rc,data=call(root,env,windows,("--portable-auth","api","exec","--help"))
            check(rc!=0 and not native_usage(data,b"codex exec") and b"OPENAI_API_KEY" in data,
                  "original did not require an API key solely to show task help")
            print(f"CODEX_TASK_HELP before=exec rc={rc} api_key_required",flush=True)

            seed(home,dirty)
            config(root,url,"fixture-api-key-not-a-secret")
            rc,data=call(root,env,windows,("--portable-auth=last","review","--help"))
            moved=profile(home)
            check(rc==0 and native_usage(data,b"codex review") and "auth-transition.block" not in moved
                  and "auth.json" not in moved and [body for name,body in moved.items()
                  if ".invalid-transition-" in name]==[ACTIVE],"original review help did not demonstrate auth state writes")
            print("CODEX_TASK_HELP before=review rc=0 native_usage_but_moved_auth",flush=True)

            for path in PRODUCTS:
                (root/path).write_bytes(revised)
                files[path]=item(revised)
            seed(home,dirty)
            config(root,url,"")
            for label,cmd,token in (
                 ("exec",("--portable-auth","api","exec","--help"),b"codex exec"),
                 ("review",("--portable-auth=last","review","--help"),b"codex review"),
                 ("exec-resume",("--portable-auth=browser","exec","resume","--help"),b"codex exec resume"),
                 ("fork",("--portable-auth=account_json","fork","--help"),b"codex fork"),
                 ("completion",("--portable-auth=api","completion","--help"),b"codex completion")):
                rc,data=call(root,env,windows,cmd)
                check(rc==0 and native_usage(data,token) and "严格便携模式已启动".encode() not in data
                      and profile(home)==dirty,
                      f"candidate did not return genuine read-only native help: {label} rc={rc} "
                      f"usage={native_usage(data,token)} state_kept={profile(home)==dirty}")
                print(f"CODEX_TASK_HELP after={label} rc=0 native_usage_and_exact_auth_preserved",flush=True)

            # A prompt containing the help flag is not asking the launcher for help.
            seed(home,{})
            rc,data=call(root,env,windows,("--portable-auth","api","exec","--","--help"))
            check(rc!=0 and b"OPENAI_API_KEY" in data and not native_usage(data,b"codex exec"),
                  "positional help-like text was incorrectly recognized as usage")
            check(not posts.is_set(),"help-only or guarded commands sent a model request")
            print("CODEX_TASK_HELP positional_flag_is_not_help guard_kept no_model_request",flush=True)

        check(not list(host.iterdir()),"help test wrote to unrelated profile")
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                        lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        stage["assert_unchanged"](root,files)
        print(f"CODEX_TASK_HELP_PRODUCT blob={blob(revised)} sha256={item(revised)['sha256']} "
              f"inventory={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)


if __name__=="__main__":
    main()
