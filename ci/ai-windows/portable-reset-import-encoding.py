"""Offline Windows importer and real reset of BOM-encoded credential-export fixtures."""
import codecs
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE=Path(__file__).resolve()
PRODUCT="tool/portable-reset.py"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
BASE="48e8a54f209e5ed3769784cbf166be3840819137"
NEW="09768905f5efddf7a547b24ef83cd761cdde8587"
OLD_OWNER="d568b92a155d04da3afeda64441ca05be9579a7d28a7d478a9c2e1545ed2e5e4"
EDITS=json.loads(r'''[["import base64\nimport contextlib","import base64\nimport codecs\nimport contextlib"],["        with check:\n            masked = JSON_STR.sub(lambda m: m[0] if m[1] else b'\"\"' if m[0] == b'\"\"' else b'\"*\"',\n                                  path.read_bytes())","        with check:\n            raw = path.read_bytes()"],["    try:\n        data = json.loads(masked.decode(\"utf-8-sig\"), object_pairs_hook=keys)\n    except (ValueError, RecursionError):\n        raise Stop(\"账号导入文件格式不明，清理已取消。\") from None","    try:\n        # The Windows importer uses BOM detection. Decoding a declared\n        # UTF-16/32 export for the existing byte masker does not rewrite it.\n        if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):\n            raw = raw.decode(\"utf-32\").encode(\"utf-8\")\n        elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):\n            raw = raw.decode(\"utf-16\").encode(\"utf-8\")\n        masked = JSON_STR.sub(lambda m: m[0] if m[1] else b'\"\"' if m[0] == b'\"\"' else b'\"*\"', raw)\n        data = json.loads(masked.decode(\"utf-8-sig\"), object_pairs_hook=keys)\n    except (ValueError, RecursionError):\n        raise Stop(\"账号导入文件格式不明，清理已取消。\") from None"]]''')
EXPORTS={
    "export-windows-unicode.json":(codecs.BOM_UTF16_LE,"utf-16-le"),
    "export-utf16-be.json":(codecs.BOM_UTF16_BE,"utf-16-be"),
    "export-utf32-le.json":(codecs.BOM_UTF32_LE,"utf-32-le"),
    "export-utf32-be.json":(codecs.BOM_UTF32_BE,"utf-32-be"),
    "export-utf8-bom.json":(codecs.BOM_UTF8,"utf-8"),
}


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def item(data):
    return {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}


def actual_importer(root, base, env):
    # Import only definitions via the Windows parser, never the script's
    # top-level scanning/network/account code. All input files are our own.
    path=base/"probe-native-json-format.ps1"
    text=r'''
param([string]$Package)
$ErrorActionPreference='Stop'
$Root=$Package
$LoginDir=Join-Path $Root 'login_json'
$tokens=$null
$errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $Root 'login-json.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw "Fixture source AST failed" }
$defs=@($ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] },$false) |
        ForEach-Object { $_.Extent.Text })
. ([ScriptBlock]::Create(($defs -join [Environment]::NewLine)))
$cases=0
foreach ($file in (Get-ChildItem -LiteralPath $LoginDir -File -Filter 'export-*.json')) {
    $parsed=@(Get-CredentialEntriesForFile -Path $file.FullName)
    if ($parsed.Count -ne 1 -or $parsed[0].LoadError -or !$parsed[0].FileRevision) {
        throw "A supported fixture encoding failed normal Windows JSON import"
    }
    $cases++
}
[Console]::WriteLine(('IMPORTER_PARSED_BOM_FILES=' + $cases))
'''
    path.write_text(text,encoding="utf-8",newline="\n")
    runtime=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    result=subprocess.run([str(runtime),"-NoLogo","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",
                           "-File",str(path),"-Package",str(root)],
                          cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=35)
    check(result.returncode==0 and b"IMPORTER_PARSED_BOM_FILES=5" in result.stdout,
          f"exact PowerShell importer parsing did not accept the fixture family: rc={result.returncode}")
    print("RESET_IMPORT_ENCODING native_Windows_importer_parse_only=5/5",flush=True)


def driver(stage, base):
    source=stage["public_source"]("ci/ai-windows/public-launchers.py","f971d4708c6b1de8dd70563d1ede922f4fcdb3ff")
    old='argv.extend(("清理缓存.bat", "-InteractiveMode", "-PreserveWork", "-CleanSkills"))'.encode()
    new='argv.extend(("清理缓存.bat", "-PreserveWork", "-PreservePlugins", "-PreserveSkills"))'.encode()
    check(source.count(old)==1,"Windows reset console gate differs")
    path=base/"owned-reset-console.py"
    path.write_bytes(source.replace(old,new,1))
    return runpy.run_path(str(path))


def check_preview(root, tools, env, marker):
    helper=subprocess.run([str(tools["CMD"]),"/d","/v:off","/c","清理缓存.bat","-WhatIf"],cwd=root,env=env,
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=70)
    check(helper.returncode==2 and marker in helper.stdout and b"CLEANUP_PREVIEW" not in helper.stdout,
          f"the boxed reset did not stop before preview as expected: rc={helper.returncode}")
    check(b"inert-fixture-value" not in helper.stdout,"edits exposed raw authentication fields")


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","disposable native Windows runner only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-import-bom-reset-",dir=os.environ["RUNNER_TEMP"]) as t:
        base=Path(t).resolve()
        root,host,archive=base/"便携 帳號設定",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()

        def owner():
            return pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})

        product=root/PRODUCT
        raw=product.read_bytes()
        check(owner()==OLD_OWNER and blob(raw)==BASE,"unexpected package or reset helper")
        tools=driver(stage,base)
        env=tools["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        # The probe's startup profiles also stay in our isolated runner folder.
        probe_home=base/"offline-probe-home"
        output=root/"login_json"
        output.mkdir(exist_ok=True)
        data=json.dumps({"accounts":[{"credentials":[{"accessToken":"inert-fixture-value",
                                                     "account_id":"fixture-only","name":"中文檔"}]}]},
                        ensure_ascii=False,separators=(",",":"))
        sources={}
        for stem,(bom,encoding) in EXPORTS.items():
            path=output/stem
            sources[path]=bom+data.encode(encoding)
            path.write_bytes(sources[path])
        check(all(f.is_file() for f in sources),"offline account fixtures did not materialize")
        probe_home.mkdir()
        actual_importer(root,base,dict(env,HOME=str(probe_home),USERPROFILE=str(probe_home),
                                      APPDATA=str(probe_home),LOCALAPPDATA=str(probe_home),
                                      TEMP=str(probe_home),TMP=str(probe_home)))
        log=root/"tmp/bom-cleanup-fixture.log"
        log.parent.mkdir(exist_ok=True)
        log.write_bytes(b"owned stale cache")
        generated=output/"login_json_report.cache.json"
        generated.write_bytes(b'{"source":"owned old result"}')

        check_preview(root,tools,env,"账号导入文件格式不明".encode())
        check(log.is_file() and generated.is_file() and all(p.read_bytes()==v for p,v in sources.items()),
              "original preview altered disposable files")
        print("RESET_IMPORT_ENCODING before=valid_importer_exports_were_rejected_by_no_change_preview",flush=True)

        for a,b in EDITS:
            a,b=a.encode(),b.encode()
            check(raw.count(a)==1,"candidate reset source anchor differs")
            raw=raw.replace(a,b,1)
        check(blob(raw)==NEW,"edited reset code differs")
        product.write_bytes(raw)
        files[PRODUCT]=item(raw)
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                       lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)

        bad=output/"export-malformed.json"
        malformed=codecs.BOM_UTF16_LE+b"{"
        bad.write_bytes(malformed)
        check_preview(root,tools,env,"账号导入文件格式不明".encode())
        check(bad.read_bytes()==malformed and log.is_file() and generated.is_file(),
              "malformed BOM negative control was modified")
        bad.unlink()  # Only this test fixture, never a live account export.
        print("RESET_IMPORT_ENCODING malformed_BOM_still_stops_before_mutation",flush=True)

        with tools["Console"](root,dict(env,AI_PUBLIC_MIXED_RESET="1"),columns=200,codepage=950) as term:
            term.need("CLEANUP_PREVIEW",timeout=60)
            term.need("输入 RESET")
            check(log.is_file() and generated.is_file() and all(p.read_bytes()==v for p,v in sources.items()),
                  "new preview changed files")
            term.send("RESET")
            term.need("CLEANUP_RESET_OK",timeout=75)
            term.finish()
        check(not log.exists() and not generated.exists() and all(p.read_bytes()==v for p,v in sources.items()),
              "retry did not preserve all original exports and remove cache/report")
        check(not list(host.iterdir()) and all(not tools["held"](root/n) for n in
               (".codex-portable.instance.lock",".antigravity.instance.lock",".codex-browser.instance.lock")),
              "temporary reset wrote to an unrelated host or retained a lock")
        stage["assert_unchanged"](root,files)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        print("RESET_IMPORT_ENCODING after=UTF8_BOM_UTF16_LE_BE_UTF32_LE_BE_OWNER_BYTES_PRESERVED; log/cache cleared",flush=True)
        print(f"BOM_RESET_PRODUCT git={blob(raw)} sha={item(raw)['sha256']} owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=BOM_ACCOUNT_EXPORT_RESET_FIXED; only owned synthetics; no actual login, network or upload",flush=True)


if __name__=="__main__":
    main()
