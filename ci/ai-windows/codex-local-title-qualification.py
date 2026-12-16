"""Verify the exact local-title guard and pack inventory using a disposable Windows tree."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
LAUNCHER = "run-codex.ps1"
HELPER = "tool/codex-resolve-resume-title.py"


def identity(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def main():
    cases = runpy.run_path(str(HERE.with_name("codex-resume-local-name.py")))
    native = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    fixture = runpy.run_path(str(HERE.with_name("codex-native-archive.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    check = cases["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    repo = HERE.parents[2]
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="ai-native-name-guard-candidate-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner_pin(items):
            return packer["owner_inventory"]({**items, CLEANER: identity(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        approved = (repo / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(owner_pin(files) == approved, "starting source tree does not match the approved inventory")
        lhs, rhs = (part.encode() for part in json.loads(PATCH))
        current = (root / LAUNCHER).read_bytes()
        check(identity(current) == files[LAUNCHER] and current.count(lhs) == 1
              and HELPER not in files and not (root / HELPER).exists(), "candidate input drift")
        for name, data in ((LAUNCHER, current.replace(lhs, rhs, 1)), (HELPER, HELPER_SOURCE.encode())):
            ident = identity(data)
            blob = hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
            pin = json.loads(PINS)[name]
            check(ident["sha256"] == pin["sha256"] and blob == pin["blob"], "candidate source SHA does not match")
            (root / name).write_bytes(data)
            files[name] = ident

        def read(name):
            return template if name == CLEANER else (root / stage["relative"](name)).read_bytes()

        rendered = packer["render_cleaner"]({name: value for name, value in files.items() if name != CLEANER}, read)
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = identity(rendered)
        print(f"RESUME_TITLE_PINS owner={owner_pin(files)} tree={packer['owner_inventory'](files)} "
              f"cleaner={files[CLEANER]['sha256']}", flush=True)
        cases["verify"](root, host, native, wire, timeline, fixture)
        stage["assert_unchanged"](root, files)
        print("PASS all original native Windows title and UUID routing accepted on the exact candidate source", flush=True)


PATCH = "[\"# The exact standalone flag runs the locked bundled command without building a\",\"function Get-PortableNamedResumeSelector {\\r\\n    param([string[]]$Arguments)\\r\\n    if ($Arguments.Count -lt 3 -or $Arguments[0] -cnotin @('exec','e')) { return }\\r\\n    $sawResume = $false\\r\\n    $anyWorkspace = $false\\r\\n    $options = $true\\r\\n    $position = -1\\r\\n    for ($i = 1; $i -lt $Arguments.Count; $i++) {\\r\\n        $value = $Arguments[$i]\\r\\n        if ($options -and $value -ceq '--') { $options = $false; continue }\\r\\n        if ($options -and $value.StartsWith('-')) {\\r\\n            if ($value -cin @('--last','-h','--help','-V','--version')) { return }\\r\\n            if ($sawResume -and $value -ceq '--all') { $anyWorkspace = $true; continue }\\r\\n            if ($value -cin @('-m','--model','-o','--output-last-message','--output-schema',\\r\\n                              '-i','--image','--color','--thread-source','--cloud-env','--cyber-access-program')) { $i++ }\\r\\n            continue\\r\\n        }\\r\\n        if (!$sawResume) {\\r\\n            if ($value -cne 'resume') { return }\\r\\n            $sawResume = $true\\r\\n            continue\\r\\n        }\\r\\n        if ($position -lt 0) { $position = $i }\\r\\n    }\\r\\n    if ($position -lt 0) { return }\\r\\n    $sessionId = [Guid]::Empty\\r\\n    if ([Guid]::TryParseExact($Arguments[$position], 'D', [ref]$sessionId)) { return }\\r\\n    return [pscustomobject]@{ Position = $position; Scope = $(if ($anyWorkspace) { 'all' } else { 'workspace' }) }\\r\\n}\\r\\n\\r\\n$resumeTitle = Get-PortableNamedResumeSelector -Arguments @($CodexLaunchArgs)\\r\\nif ($null -ne $resumeTitle) {\\r\\n    try {\\r\\n        $resolver = Join-Path $Root 'tool\\\\codex-resolve-resume-title.py'\\r\\n        $runnerPython = Join-Path $Root 'tool\\\\python\\\\python.exe'\\r\\n        Assert-PortableRegularInputFile 'local resume title resolver' $resolver\\r\\n        Assert-PortableRegularInputFile 'local resume title Python' $runnerPython\\r\\n        if ((Get-FileHash -LiteralPath $resolver -Algorithm SHA256).Hash.ToLowerInvariant() -cne 'f770a66ece4dd21c18bf83a44f0392f526fdf628ea2ccd62660e14d8e3a14a9d') {\\r\\n            throw 'Unexpected local title resolver.'\\r\\n        }\\r\\n        $argsForLookup = @('-I','-B','-X','utf8',$resolver,$resumeTitle.Scope,$CodexLaunchArgs[$resumeTitle.Position])\\r\\n        $lookup = New-CodexChildStartInfo -LaunchArgs $argsForLookup -RedirectOutput\\r\\n        $lookup.FileName = $runnerPython\\r\\n        foreach ($key in @($lookup.EnvironmentVariables.Keys)) {\\r\\n            if ($key -notin @('SYSTEMROOT','WINDIR','SystemDrive','ComSpec','PATH','TEMP','TMP')) {\\r\\n                $lookup.EnvironmentVariables.Remove($key)\\r\\n            }\\r\\n        }\\r\\n        Import-CodexProcessSupervisor\\r\\n        $match = Invoke-PortableProcess -StartInfo $lookup -PackageRoot $Root -TimeoutMs 15000 -MaxOutputChars 512\\r\\n        $confirmed = [Guid]::Empty\\r\\n        if ($match.ExitCode -ne 0 -or ![Guid]::TryParseExact($match.StdOut.Trim(), 'D', [ref]$confirmed)) {\\r\\n            throw 'No unique local session.'\\r\\n        }\\r\\n        # Native Codex can silently start a new task on a missing title.\\r\\n        # A verified UUID keeps its normal resume operation or fails explicitly.\\r\\n        $CodexLaunchArgs[$resumeTitle.Position] = $confirmed.ToString('D')\\r\\n    } catch {\\r\\n        Write-Host '未续聊：找不到唯一、可用的现有会话名称。请核对完整名称，或改用会话 UUID；没有发送提示或新建会话。[CODEX-RESUME-TITLE]' -ForegroundColor Yellow\\r\\n        exit 2\\r\\n    }\\r\\n}\\r\\n\\r\\n# The exact standalone flag runs the locked bundled command without building a\"]"
PINS = "{\"tool/codex-resolve-resume-title.py\":{\"sha256\":\"f770a66ece4dd21c18bf83a44f0392f526fdf628ea2ccd62660e14d8e3a14a9d\",\"blob\":\"b5c667c6787e76838ec1c06d0ce8375d2c5764af\"},\"run-codex.ps1\":{\"sha256\":\"c48e7c97dd15358e66c90f0946b93f6b580dd0faad086d9895af54eff9c6f3e8\",\"blob\":\"0fd61622fbb1c165d210af74f7dc0aef72dcb971\"}}"
HELPER_SOURCE = "\"\"\"Resolve one unambiguous portable Codex title without changing the original index.\"\"\"\nfrom contextlib import closing\nimport os\nfrom pathlib import Path\nimport re\nimport sqlite3\nimport stat\nimport sys\nimport tempfile\nimport uuid\n\n\nROOT = Path(os.path.abspath(__file__)).parents[1]\nWORK = ROOT / \"work\"\nSTATE = ROOT / \"sqlite\"\nTEMP = ROOT / \"tmp\"\nLIMIT = 48 * 1024 * 1024\n\n\nclass Refused(Exception):\n    pass\n\n\ndef require(ok):\n    if not ok:\n        raise Refused()\n\n\ndef inspect(path, *, directory=False, optional=False):\n    require(path == ROOT or path.is_relative_to(ROOT))\n    for current in (*reversed(path.parents), path):\n        try:\n            meta = current.lstat()\n        except FileNotFoundError:\n            if optional and current == path:\n                return None\n            raise\n        require(not meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)\n        if current != path or directory:\n            require(stat.S_ISDIR(meta.st_mode))\n        else:\n            require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1)\n    return meta\n\n\ndef witness(meta):\n    return (meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns)\n\n\ndef lexical_windows_path(value):\n    require(isinstance(value, str))\n    path = Path(os.path.normpath(value.removeprefix(\"\\\\\\\\?\\\\\")))\n    require(path.is_absolute() and re.fullmatch(r\"[A-Za-z]:\\\\\", path.anchor))\n    return path\n\n\ndef resolve(title, any_workspace):\n    inspect(STATE, directory=True)\n    inspect(TEMP, directory=True)\n    files = [path for path in STATE.glob(\"state_*.sqlite\") if re.fullmatch(r\"state_[0-9]+\\.sqlite\", path.name)]\n    require(len(files) == 1)\n    live = files[0]\n    wal = live.with_name(live.name + \"-wal\")\n    journal = live.with_name(live.name + \"-journal\")\n    require(inspect(journal, optional=True) is None)\n    current = [(file, inspect(file, optional=file == wal)) for file in (live, wal)]\n    require(0 < sum(meta.st_size for _, meta in current if meta is not None) <= LIMIT)\n    # Never let SQLite open the original index: short native runs can leave\n    # pages in the WAL, and opening them on a separate snapshot avoids altering\n    # any live SQLite file. The launcher's normal instance lock is already held.\n    with tempfile.TemporaryDirectory(dir=TEMP, prefix=\"codex-title-\") as temp:\n        staging = Path(temp)\n        for file, meta in current:\n            if meta is not None:\n                with file.open(\"rb\") as inp, (staging / file.name).open(\"xb\") as dst:\n                    raw = inp.read(meta.st_size + 1)\n                    require(len(raw) == meta.st_size)\n                    dst.write(raw)\n        for file, before in current:\n            after = inspect(file, optional=file == wal)\n            require((witness(before) if before else None) == (witness(after) if after else None))\n        require(inspect(journal, optional=True) is None)\n        with closing(sqlite3.connect(staging / live.name)) as db:\n            db.execute(\"PRAGMA trusted_schema=OFF\")\n            db.execute(\"PRAGMA query_only=ON\")\n            rows = db.execute(\n                \"SELECT id, cwd, rollout_path FROM threads \"\n                \"WHERE archived=0 AND attached_thread_parent_id IS NULL \"\n                \"AND coalesce(nullif(name, ''), title) = ? COLLATE BINARY LIMIT 65\",\n                (title,),\n            ).fetchall()\n    require(len(rows) <= 64)\n    candidates = [row for row in rows if any_workspace or lexical_windows_path(row[1]) == WORK]\n    require(len(candidates) == 1)\n    identifier, _, stored = candidates[0]\n    identifier = str(uuid.UUID(identifier))\n    rollout = lexical_windows_path(stored)\n    require(rollout.is_relative_to(ROOT / \"home/sessions\") and rollout.suffix == \".jsonl\"\n            and rollout.name.endswith(\"-\" + identifier + \".jsonl\"))\n    inspect(rollout)\n    return identifier\n\n\ndef main():\n    require(os.name == \"nt\" and len(sys.argv) == 3 and sys.argv[1] in (\"workspace\", \"all\"))\n    value = sys.argv[2]\n    require(0 < len(value) <= 1024 and value.isprintable())\n    print(resolve(value, sys.argv[1] == \"all\"), flush=True)\n\n\nif __name__ == \"__main__\":\n    try:\n        main()\n    except (Refused, OSError, ValueError, sqlite3.Error, TypeError, OverflowError):\n        sys.exit(2)\n"


if __name__ == "__main__":
    main()
