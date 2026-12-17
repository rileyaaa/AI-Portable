"""The bundled Windows isolation checker must distinguish display text from plugin paths."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve()
SCRIPT="检查隔离.ps1"
CLEANER="清理缓存.ps1"
CHERRY="Version_History/AI_API_Get_Models_Cherry_Rules.bat"
MARKET="home/.agents/plugins/marketplace.json"
OLD="39acce72ec60003308aef71d55a9196e2d1fc662"
NEW="3b64adba8487fc39c8feef98c734e1d6424990d3"
OWNER="2cfa2274d26df5e3df4bab6d29f47f90a684b1bda17b8019d79729c028d7a4f5"
EDITS=json.loads(r'''[["Write-Host \"插件隔离检查（包内）：\" -ForegroundColor Green\r\n","# Match path-shaped values in parsed metadata, not examples or links in\r\n# the human-readable labels/descriptions. Keep other fields conservative.\r\nfunction Get-MarketplacePathCandidates($Node) {\r\n    if ($null -eq $Node) { return }\r\n    if ($Node -is [string]) {\r\n        foreach ($match in [regex]::Matches($Node, '(\\.\\.?[/\\\\][^\"'']+|[A-Za-z]:[/\\\\][^\"'']+)')) {\r\n            $match.Value\r\n        }\r\n    } elseif ($Node -is [array]) {\r\n        foreach ($entry in $Node) { Get-MarketplacePathCandidates $entry }\r\n    } elseif ($Node -is [pscustomobject]) {\r\n        foreach ($property in $Node.PSObject.Properties) {\r\n            if ($property.Value -is [string] -and\r\n                $property.Name -cin @('description','shortDescription','summary','displayName','title')) { continue }\r\n            Get-MarketplacePathCandidates $property.Value\r\n        }\r\n    }\r\n}\r\nWrite-Host \"插件隔离检查（包内）：\" -ForegroundColor Green\r\n"],["        $null=$jsonText | ConvertFrom-Json\r\n        Write-Host \"  OK  Marketplace JSON 可解析\"\r\n        foreach ($m in [regex]::Matches($jsonText, '(\\.\\.?[/\\\\][^\"'']+|[A-Za-z]:[/\\\\][^\"'']+)')) {\r\n            $ref=$m.Value; $resolved=if ([IO.Path]::IsPathRooted($ref)){$ref}else{Join-Path $CodexHome $ref}\r\n            if (-not (Test-IsUnderDirectory -Path $resolved -Directory $PluginRoot)) { $PackageWarnings=$true; Write-Host \"  警告：Marketplace 引用疑似越界：$ref\" -ForegroundColor Yellow }\r\n        }\r\n","        $catalog=$jsonText | ConvertFrom-Json\r\n        Write-Host \"  OK  Marketplace JSON 可解析\"\r\n        foreach ($ref in @(Get-MarketplacePathCandidates $catalog)) {\r\n            $resolved=if ([IO.Path]::IsPathRooted($ref)){$ref}else{Join-Path $CodexHome $ref}\r\n            if (-not (Test-IsUnderDirectory -Path $resolved -Directory $PluginRoot)) {\r\n                $PackageWarnings=$true\r\n                Write-Host '  警告：Marketplace 引用疑似越界，请检查插件路径。' -ForegroundColor Yellow\r\n            }\r\n        }\r\n"]]''')
WARN="Marketplace 引用疑似越界".encode()


def check(ok,label):
    if not ok:
        raise AssertionError(label)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii")+data).hexdigest()


def item(data):
    return {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}


def main():
    check(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true","disposable Windows only")
    stage=runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    win=runpy.run_path(str(HERE.with_name("public-launchers.py")))
    pack=runpy.run_path(str(HERE.parents[2]/"tool/package-release.py"))
    template=stage["public_source"](CLEANER,stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-marketplace-check-",dir=os.environ["RUNNER_TEMP"]) as t:
        base=Path(t).resolve()
        root,host,archive=base/"便携",base/"unrelated",base/"existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files=stage["stage_tree"](archive,root)
        archive.unlink()
        def owner():
            return pack["owner_inventory"]({**files,CLEANER:item(template),CHERRY:{"git_blob":"HEAD:"+CHERRY}})
        path=root/SCRIPT
        raw=path.read_bytes()
        check(owner()==OWNER and blob(raw)==OLD,"unexpected shipped isolation checker")
        market=root/MARKET
        prior=market.read_bytes() if market.is_file() else None
        market.parent.mkdir(parents=True,exist_ok=True)
        plugin=root/"home/plugins/owned-fixture/.codex-plugin/plugin.json"
        check(not plugin.exists(),"fixture must not overwrite an installed plugin")
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b'{"name":"owned-fixture","version":"0.0.0"}')
        env=win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY",None)
        cmd=[str(win["CMD"]),"/d","/v:off","/c","检查隔离.bat","-PackageOnly"]

        def run(must_warn, label):
            old_meta=market.read_bytes()
            call=subprocess.run(cmd,cwd=root,env=env,stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=70)
            body=call.stdout
            rc="WARN" if must_warn else "OK"
            mk=("PACKAGE_CHECK="+rc).encode()
            check(call.returncode==0 and mk in body and (WARN in body)==must_warn
                  and b"HOST_RESIDUE_SCOPE=NOT_SCANNED" in body,
                  f"isolation checker disagreed: {label}; rc={call.returncode}; "
                  f"warn_marker={b'PACKAGE_CHECK=WARN' in body}; marketplace_warning={WARN in body}")
            check(market.read_bytes()==old_meta,"checker rewrote a marketplace")
            print(f"MARKETPLACE_CHECK case={label} result={rc} expected_specific_warning={must_warn}",flush=True)
            return body

        catalog = {"name":"owned-fixture-market","interface":{"displayName":"Portable docs ./examples/a"},"plugins":[
            {"name":"owned-fixture","description":"See ./docs/reader for normal setup.",
            "source":{"source":"local","path":"./plugins/owned-fixture"},
            "policy":{"installation":"AVAILABLE","authentication":"ON_INSTALL"},"category":"Productivity"}]}
        market.write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding="utf-8")
        run(True,"baseline_normal_description_falsely_reported_outside")
        for a,b in EDITS:
            a,b=a.encode(),b.encode()
            check(raw.count(a)==1,"marketplace isolation code anchor differs")
            raw=raw.replace(a,b,1)
        check(blob(raw)==NEW,"patched checker does not match reviewed bytes")
        path.write_bytes(raw)
        files[SCRIPT]=item(raw)

        run(False,"ordinary_display_text_ignored_and_local_plugin_accepted")
        # A harmless relative reference that is not under the plugin directory.
        # It is never loaded, started, created or resolved against the host.
        catalog["plugins"][0]["source"]["path"]="./work/not-a-plugin"
        market.write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding="utf-8")
        observed=run(True,"actual_non_plugin_path_still_reported")
        check(b"./work/not-a-plugin" not in observed,"warning echoed a raw config path")

        if prior is None:
            market.unlink()
        else:
            market.write_bytes(prior)
        shutil.rmtree(plugin.parent.parent) # Only our disposable fixture, not an existing plugin.
        check(not list(host.iterdir()),"package-only check touched host fixture")
        rendered=pack["render_cleaner"]({k:v for k,v in files.items() if k!=CLEANER},
                                       lambda k:template if k==CLEANER else (root/k).read_bytes())
        (root/CLEANER).write_bytes(rendered)
        files[CLEANER]=item(rendered)
        stage["assert_unchanged"](root,files)
        tree=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        print(f"MARKETPLACE_CHECK_PRODUCT git={blob(raw)} sha={item(raw)['sha256']} owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}",flush=True)
    print("RESULT=REAL_WINDOWS_ISOLATION_CHECK_FIXED; local metadata only; no plugin startup, account, host scan or release",flush=True)


if __name__=="__main__":
    main()
