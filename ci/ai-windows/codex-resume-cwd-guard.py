"""A read-only resume guard, exercised against the original Windows Codex."""
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import uuid

HERE = Path(__file__).resolve()
PATCH = {"identifier":"function Test-AndNormalizeCodexCliArgs {","insert":"# The official non-interactive resume can silently create a new conversation\n# when --last finds no session in the current cwd (especially after relocation).\n# Fail the ordinary scoped form before native startup; never broaden it to --all\n# or rewrite the upstream state database to guess which history the user meant.\nfunction Test-PortableScopedExecResume {\n    param([string[]]$Arguments)\n    if ($Arguments.Count -lt 3 -or $Arguments[0] -cnotin @('exec','e')) { return $false }\n    $resume = $false\n    $last = $false\n    for ($i = 1; $i -lt $Arguments.Count; $i++) {\n        $arg = $Arguments[$i]\n        if ($arg -ceq '--') { break }\n        if ($arg -cin @('-h','--help','-V','--version')) { return $false }\n        if ($arg -cin @('-m','--model','-o','--output-last-message','--output-schema',\n                       '-i','--image','--color','--thread-source','--cloud-env','--cyber-access-program')) {\n            $i++\n            continue\n        }\n        if (-not $resume -and -not $arg.StartsWith('-')) {\n            if ($arg -cne 'resume') { return $false }\n            $resume = $true\n        } elseif ($resume) {\n            if ($arg -ceq '--all') { return $false } # explicit native scope, not the default\n            if ($arg -ceq '--last') { $last = $true }\n        }\n    }\n    return ($resume -and $last)\n}\n\nfunction Get-PortableResumeWorkspaceWitness {\n    param([string]$SessionHome, [string]$Workspace)\n    # Only the first, bounded session_meta record is decoded. No prompts,\n    # answers, DB pages, credentials, old directories, or external paths are read.\n    $sessions = Join-Path $SessionHome 'sessions'\n    if (-not (Test-IsUnderDirectory -Path $sessions -Directory $Root)) { return 'unverified' }\n    if (-not [IO.Directory]::Exists($sessions)) {\n        if ([IO.File]::Exists($sessions)) { return 'unverified' }\n        return 'empty'\n    }\n    $target = [IO.Path]::GetFullPath($Workspace).TrimEnd('\\')\n    $pending = New-Object 'System.Collections.Generic.Stack[object]'\n    $pending.Push(@($sessions, 0))\n    $examined = 0\n    $other = $false\n    $unverified = $false\n    try {\n        while ($pending.Count -gt 0) {\n            $part = $pending.Pop()\n            foreach ($path in [IO.Directory]::EnumerateFileSystemEntries($part[0])) {\n                if ((++$examined) -gt 768) { return 'unverified' }\n                $name = [IO.Path]::GetFileName($path)\n                $isDayPart = ($part[1] -eq 0 -and $name -cmatch '^[0-9]{4}


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def seal(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def qualify_candidate(root, public, stable):
    launcher = root / "run-codex.ps1"
    old = launcher.read_bytes()
    text = old.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    with_eol = lambda value: value.replace("\n", eol)
    check(text.count(PATCH["identifier"]) == 1 and text.count(with_eol(PATCH["tail"])) == 1,
          "portable launcher differs from the qualification baseline")
    edited = text.replace(PATCH["identifier"], with_eol(PATCH["insert"]) + PATCH["identifier"])
    edited = edited.replace(with_eol(PATCH["tail"]), with_eol(PATCH["tail"] + PATCH["guard"]))
    candidate = edited.encode("utf-8")
    sha = hashlib.sha1(f"blob {len(candidate)}\0".encode() + candidate).hexdigest()
    check(sha == LAUNCHER_BLOB, "tested candidate bytes do not match the exact reviewed source")
    clean = root / public["CLEANER"]
    old_cleaner = clean.read_bytes()
    manifest = json.loads(base64.b64decode(old_cleaner.split(b"# AI_FACTORY_BASE64:", 1)[1].strip(), validate=True))
    cleaner_template = public["public_source"](public["CLEANER"], public["TEMPLATE_BLOB"])
    owner = {name: item.copy() for name, item in stable.items()}
    owner[public["CLEANER"]] = identity(cleaner_template)
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    check(cherry in owner, "reviewed fixture lacks Cherry source")
    owner[cherry] = {"git_blob": "HEAD:" + cherry}
    check(seal(owner) == OWNER_BASE, "staged original owner inventory does not match its reviewed pin")
    member = "run-codex.ps1"
    now = identity(candidate)
    record = [now["size"], now["sha256"]]
    if len(manifest[member]) == 3:
        record.append(base64.b64encode(candidate).decode("ascii"))
    manifest[member] = record
    owner[member] = now
    launcher.write_bytes(candidate)
    data = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    bootstrap = "\n".join(f"    '{n}' = '{item[1]}'" for n, item in sorted(manifest.items()) if
                          n.casefold() in {"tool/portable-reset.py", "tool/python/lib/site-packages/distutils-precedence.pth"}
                          or n.casefold().startswith("tool/python/") and n.count("/") == 2)
    template = cleaner_template.decode("utf-8-sig")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(data).hexdigest()),
                          ("# @@BOOTSTRAP@@", bootstrap),
                          ("@@FACTORY_DATA@@", base64.b64encode(data).decode("ascii"))):
        check(template.count(marker) == 1, "unexpected generated cleaner marker")
        template = template.replace(marker, value)
    rendered = template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    clean.write_bytes(rendered)
    candidate_files = {**stable, member: now, public["CLEANER"]: identity(rendered)}
    print(f"CANDIDATE_RESUME_PINS blob={sha} owner={seal(owner)} tree={seal(candidate_files)} "
          f"cleaner={candidate_files[public['CLEANER']]['sha256']}", flush=True)
    return candidate_files


def exercise(parent, root, host, helpers, resume, common):
    cmd = helpers["CMD"]
    profile = helpers["fixture_environment"](host)
    sentinel = host / "untouched.txt"
    sentinel.write_bytes(b"synthetic external file unchanged")
    destination = parent / "Moved 便攜 AI"
    with resume["local_responses"](common) as (base, calls):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": base, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        contents = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        (root / "env.local.ps1").write_bytes(contents)
        (root / "work").mkdir(exist_ok=True)

        def launch(current, label, args, *, stop=False):
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check", "--json",
                    "--output-last-message", label + ".txt", *args]
            with subprocess.Popen(argv, cwd=current, env=profile, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f",
                                    ],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError("owned Codex candidate did not exit") from None
            streams = list(resume["timeline"](visible))
            ids = [item.get("thread_id") for item in streams if item.get("type") == "thread.started"]
            guard = b"[CODEX-RESUME-CWD]" in visible
            launched = any(row.get("type") == "turn.completed" for row in streams)
            print(f"RESUME_GUARD stage={label} rc={child.returncode} guard={guard} "
                  f"started={len(ids)} model_requests={calls.qsize()} completed={launched}", flush=True)
            check(not helpers["held"](current / ".codex-portable.instance.lock"), "launcher retained its lock")
            if stop:
                check(guard and child.returncode == 2 and not ids and not launched and calls.empty()
                      and not (current / "work" / (label + ".txt")).exists(),
                      "proven relocation did not fail safely before creating a new turn")
                return "", ()
            check(not guard and child.returncode == 0 and len(ids) == 1 and launched and calls.qsize() == 1,
                  "candidate blocked an ordinary native session or failed its valid request")
            check(uuid.UUID(ids[0]).version is not None, "bad conversation ID in native control")
            on_wire = calls.get_nowait()
            check(on_wire[0] and (current / "work" / (label + ".txt")).read_text("utf-8").rstrip()
                  == common["RETURN"], "native loopback response did not complete")
            return ids[0], on_wire[2]

        seed, first = launch(root, "original-first", [resume["SEED"]])
        continued, context = launch(root, "original-resume", ["resume", "--last", resume["CONTINUE"]])
        check(continued == seed and context == (("user", resume["SEED"]), ("assistant", common["RETURN"]),
                                                ("user", resume["CONTINUE"])),
              "same-folder scoped resume no longer selects the original conversation")
        state_files = {p.relative_to(root): p.read_bytes() for p in (root / "sqlite").glob("*.sqlite*") if p.is_file()}
        session_files = {p.relative_to(root): p.read_bytes() for p in (root / "home/sessions").rglob("*.jsonl")}
        check(state_files and len(session_files) == 1, "native control did not produce real state and rollout files")
        root.rename(destination)
        launch(destination, "moved-refused", ["resume", "--last", resume["CONTINUE"]], stop=True)
        check(len(list((destination / "home/sessions").rglob("*.jsonl"))) == 1 and
              all((destination / rel).read_bytes() == data for rel, data in (state_files | session_files).items()),
              "read-only guard changed the original metadata or transcript")
        launch(destination, "moved-refused-again", ["resume", "--last", resume["CONTINUE"]], stop=True)
        print("PASS moved-only history fails explicitly on both attempts; existing state and rollout bytes unchanged", flush=True)
        new_id, new_input = launch(destination, "moved-explicit-new", [resume["SEED"]])
        resumed_id, _ = launch(destination, "moved-legitimate-resume", ["resume", "--last", resume["CONTINUE"]])
        check(new_id != seed and resumed_id == new_id and new_input == (("user", resume["SEED"]),),
              "intentionally starting a new conversation did not re-enable normal in-folder resume")
        check(all((destination / rel).read_bytes() == data for rel, data in session_files.items()),
              "new same-folder history unexpectedly wrote the relocated old thread")
        print("PASS new native conversations still allowed and are resumable in the relocated workspace", flush=True)
    check(not root.exists() and sentinel.read_bytes() == b"synthetic external file unchanged" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "candidate used the pre-move directory or modified external files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    public = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-moved-guard-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, baseline = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        public["download_baseline"](baseline)
        stable = public["stage_tree"](baseline, root)
        pins = qualify_candidate(root, public, stable)
        destination = exercise(parent, root, host, helpers, resume, common)
        public["assert_unchanged"](destination, pins)
        print("PASS exact candidate packaged bytes unchanged; no user history, real accounts, archive or artifact", flush=True)


if __name__ == "__main__":
    main()
) -or\n                             ($part[1] -in @(1,2) -and $name -cmatch '^[0-9]{2}


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def seal(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def qualify_candidate(root, public, stable):
    launcher = root / "run-codex.ps1"
    old = launcher.read_bytes()
    text = old.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    with_eol = lambda value: value.replace("\n", eol)
    check(text.count(PATCH["identifier"]) == 1 and text.count(with_eol(PATCH["tail"])) == 1,
          "portable launcher differs from the qualification baseline")
    edited = text.replace(PATCH["identifier"], with_eol(PATCH["insert"]) + PATCH["identifier"])
    edited = edited.replace(with_eol(PATCH["tail"]), with_eol(PATCH["tail"] + PATCH["guard"]))
    candidate = edited.encode("utf-8")
    sha = hashlib.sha1(f"blob {len(candidate)}\0".encode() + candidate).hexdigest()
    check(sha == LAUNCHER_BLOB, "tested candidate bytes do not match the exact reviewed source")
    clean = root / public["CLEANER"]
    old_cleaner = clean.read_bytes()
    manifest = json.loads(base64.b64decode(old_cleaner.split(b"# AI_FACTORY_BASE64:", 1)[1].strip(), validate=True))
    cleaner_template = public["public_source"](public["CLEANER"], public["TEMPLATE_BLOB"])
    owner = {name: item.copy() for name, item in stable.items()}
    owner[public["CLEANER"]] = identity(cleaner_template)
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    check(cherry in owner, "reviewed fixture lacks Cherry source")
    owner[cherry] = {"git_blob": "HEAD:" + cherry}
    check(seal(owner) == OWNER_BASE, "staged original owner inventory does not match its reviewed pin")
    member = "run-codex.ps1"
    now = identity(candidate)
    record = [now["size"], now["sha256"]]
    if len(manifest[member]) == 3:
        record.append(base64.b64encode(candidate).decode("ascii"))
    manifest[member] = record
    owner[member] = now
    launcher.write_bytes(candidate)
    data = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    bootstrap = "\n".join(f"    '{n}' = '{item[1]}'" for n, item in sorted(manifest.items()) if
                          n.casefold() in {"tool/portable-reset.py", "tool/python/lib/site-packages/distutils-precedence.pth"}
                          or n.casefold().startswith("tool/python/") and n.count("/") == 2)
    template = cleaner_template.decode("utf-8-sig")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(data).hexdigest()),
                          ("# @@BOOTSTRAP@@", bootstrap),
                          ("@@FACTORY_DATA@@", base64.b64encode(data).decode("ascii"))):
        check(template.count(marker) == 1, "unexpected generated cleaner marker")
        template = template.replace(marker, value)
    rendered = template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    clean.write_bytes(rendered)
    candidate_files = {**stable, member: now, public["CLEANER"]: identity(rendered)}
    print(f"CANDIDATE_RESUME_PINS blob={sha} owner={seal(owner)} tree={seal(candidate_files)} "
          f"cleaner={candidate_files[public['CLEANER']]['sha256']}", flush=True)
    return candidate_files


def exercise(parent, root, host, helpers, resume, common):
    cmd = helpers["CMD"]
    profile = helpers["fixture_environment"](host)
    sentinel = host / "untouched.txt"
    sentinel.write_bytes(b"synthetic external file unchanged")
    destination = parent / "Moved 便攜 AI"
    with resume["local_responses"](common) as (base, calls):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": base, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        contents = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        (root / "env.local.ps1").write_bytes(contents)
        (root / "work").mkdir(exist_ok=True)

        def launch(current, label, args, *, stop=False):
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check", "--json",
                    "--output-last-message", label + ".txt", *args]
            with subprocess.Popen(argv, cwd=current, env=profile, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f",
                                    ],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError("owned Codex candidate did not exit") from None
            streams = list(resume["timeline"](visible))
            ids = [item.get("thread_id") for item in streams if item.get("type") == "thread.started"]
            guard = b"[CODEX-RESUME-CWD]" in visible
            launched = any(row.get("type") == "turn.completed" for row in streams)
            print(f"RESUME_GUARD stage={label} rc={child.returncode} guard={guard} "
                  f"started={len(ids)} model_requests={calls.qsize()} completed={launched}", flush=True)
            check(not helpers["held"](current / ".codex-portable.instance.lock"), "launcher retained its lock")
            if stop:
                check(guard and child.returncode == 2 and not ids and not launched and calls.empty()
                      and not (current / "work" / (label + ".txt")).exists(),
                      "proven relocation did not fail safely before creating a new turn")
                return "", ()
            check(not guard and child.returncode == 0 and len(ids) == 1 and launched and calls.qsize() == 1,
                  "candidate blocked an ordinary native session or failed its valid request")
            check(uuid.UUID(ids[0]).version is not None, "bad conversation ID in native control")
            on_wire = calls.get_nowait()
            check(on_wire[0] and (current / "work" / (label + ".txt")).read_text("utf-8").rstrip()
                  == common["RETURN"], "native loopback response did not complete")
            return ids[0], on_wire[2]

        seed, first = launch(root, "original-first", [resume["SEED"]])
        continued, context = launch(root, "original-resume", ["resume", "--last", resume["CONTINUE"]])
        check(continued == seed and context == (("user", resume["SEED"]), ("assistant", common["RETURN"]),
                                                ("user", resume["CONTINUE"])),
              "same-folder scoped resume no longer selects the original conversation")
        state_files = {p.relative_to(root): p.read_bytes() for p in (root / "sqlite").glob("*.sqlite*") if p.is_file()}
        session_files = {p.relative_to(root): p.read_bytes() for p in (root / "home/sessions").rglob("*.jsonl")}
        check(state_files and len(session_files) == 1, "native control did not produce real state and rollout files")
        root.rename(destination)
        launch(destination, "moved-refused", ["resume", "--last", resume["CONTINUE"]], stop=True)
        check(len(list((destination / "home/sessions").rglob("*.jsonl"))) == 1 and
              all((destination / rel).read_bytes() == data for rel, data in (state_files | session_files).items()),
              "read-only guard changed the original metadata or transcript")
        launch(destination, "moved-refused-again", ["resume", "--last", resume["CONTINUE"]], stop=True)
        print("PASS moved-only history fails explicitly on both attempts; existing state and rollout bytes unchanged", flush=True)
        new_id, new_input = launch(destination, "moved-explicit-new", [resume["SEED"]])
        resumed_id, _ = launch(destination, "moved-legitimate-resume", ["resume", "--last", resume["CONTINUE"]])
        check(new_id != seed and resumed_id == new_id and new_input == (("user", resume["SEED"]),),
              "intentionally starting a new conversation did not re-enable normal in-folder resume")
        check(all((destination / rel).read_bytes() == data for rel, data in session_files.items()),
              "new same-folder history unexpectedly wrote the relocated old thread")
        print("PASS new native conversations still allowed and are resumable in the relocated workspace", flush=True)
    check(not root.exists() and sentinel.read_bytes() == b"synthetic external file unchanged" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "candidate used the pre-move directory or modified external files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    public = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-moved-guard-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, baseline = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        public["download_baseline"](baseline)
        stable = public["stage_tree"](baseline, root)
        pins = qualify_candidate(root, public, stable)
        destination = exercise(parent, root, host, helpers, resume, common)
        public["assert_unchanged"](destination, pins)
        print("PASS exact candidate packaged bytes unchanged; no user history, real accounts, archive or artifact", flush=True)


if __name__ == "__main__":
    main()
)\n                $isRollout = $name -cmatch '^rollout-[0-9T-]+-[a-fA-F0-9-]{36}\\.jsonl


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def seal(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def qualify_candidate(root, public, stable):
    launcher = root / "run-codex.ps1"
    old = launcher.read_bytes()
    text = old.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    with_eol = lambda value: value.replace("\n", eol)
    check(text.count(PATCH["identifier"]) == 1 and text.count(with_eol(PATCH["tail"])) == 1,
          "portable launcher differs from the qualification baseline")
    edited = text.replace(PATCH["identifier"], with_eol(PATCH["insert"]) + PATCH["identifier"])
    edited = edited.replace(with_eol(PATCH["tail"]), with_eol(PATCH["tail"] + PATCH["guard"]))
    candidate = edited.encode("utf-8")
    sha = hashlib.sha1(f"blob {len(candidate)}\0".encode() + candidate).hexdigest()
    check(sha == LAUNCHER_BLOB, "tested candidate bytes do not match the exact reviewed source")
    clean = root / public["CLEANER"]
    old_cleaner = clean.read_bytes()
    manifest = json.loads(base64.b64decode(old_cleaner.split(b"# AI_FACTORY_BASE64:", 1)[1].strip(), validate=True))
    cleaner_template = public["public_source"](public["CLEANER"], public["TEMPLATE_BLOB"])
    owner = {name: item.copy() for name, item in stable.items()}
    owner[public["CLEANER"]] = identity(cleaner_template)
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    check(cherry in owner, "reviewed fixture lacks Cherry source")
    owner[cherry] = {"git_blob": "HEAD:" + cherry}
    check(seal(owner) == OWNER_BASE, "staged original owner inventory does not match its reviewed pin")
    member = "run-codex.ps1"
    now = identity(candidate)
    record = [now["size"], now["sha256"]]
    if len(manifest[member]) == 3:
        record.append(base64.b64encode(candidate).decode("ascii"))
    manifest[member] = record
    owner[member] = now
    launcher.write_bytes(candidate)
    data = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    bootstrap = "\n".join(f"    '{n}' = '{item[1]}'" for n, item in sorted(manifest.items()) if
                          n.casefold() in {"tool/portable-reset.py", "tool/python/lib/site-packages/distutils-precedence.pth"}
                          or n.casefold().startswith("tool/python/") and n.count("/") == 2)
    template = cleaner_template.decode("utf-8-sig")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(data).hexdigest()),
                          ("# @@BOOTSTRAP@@", bootstrap),
                          ("@@FACTORY_DATA@@", base64.b64encode(data).decode("ascii"))):
        check(template.count(marker) == 1, "unexpected generated cleaner marker")
        template = template.replace(marker, value)
    rendered = template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    clean.write_bytes(rendered)
    candidate_files = {**stable, member: now, public["CLEANER"]: identity(rendered)}
    print(f"CANDIDATE_RESUME_PINS blob={sha} owner={seal(owner)} tree={seal(candidate_files)} "
          f"cleaner={candidate_files[public['CLEANER']]['sha256']}", flush=True)
    return candidate_files


def exercise(parent, root, host, helpers, resume, common):
    cmd = helpers["CMD"]
    profile = helpers["fixture_environment"](host)
    sentinel = host / "untouched.txt"
    sentinel.write_bytes(b"synthetic external file unchanged")
    destination = parent / "Moved 便攜 AI"
    with resume["local_responses"](common) as (base, calls):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": base, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        contents = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        (root / "env.local.ps1").write_bytes(contents)
        (root / "work").mkdir(exist_ok=True)

        def launch(current, label, args, *, stop=False):
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check", "--json",
                    "--output-last-message", label + ".txt", *args]
            with subprocess.Popen(argv, cwd=current, env=profile, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f",
                                    ],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError("owned Codex candidate did not exit") from None
            streams = list(resume["timeline"](visible))
            ids = [item.get("thread_id") for item in streams if item.get("type") == "thread.started"]
            guard = b"[CODEX-RESUME-CWD]" in visible
            launched = any(row.get("type") == "turn.completed" for row in streams)
            print(f"RESUME_GUARD stage={label} rc={child.returncode} guard={guard} "
                  f"started={len(ids)} model_requests={calls.qsize()} completed={launched}", flush=True)
            check(not helpers["held"](current / ".codex-portable.instance.lock"), "launcher retained its lock")
            if stop:
                check(guard and child.returncode == 2 and not ids and not launched and calls.empty()
                      and not (current / "work" / (label + ".txt")).exists(),
                      "proven relocation did not fail safely before creating a new turn")
                return "", ()
            check(not guard and child.returncode == 0 and len(ids) == 1 and launched and calls.qsize() == 1,
                  "candidate blocked an ordinary native session or failed its valid request")
            check(uuid.UUID(ids[0]).version is not None, "bad conversation ID in native control")
            on_wire = calls.get_nowait()
            check(on_wire[0] and (current / "work" / (label + ".txt")).read_text("utf-8").rstrip()
                  == common["RETURN"], "native loopback response did not complete")
            return ids[0], on_wire[2]

        seed, first = launch(root, "original-first", [resume["SEED"]])
        continued, context = launch(root, "original-resume", ["resume", "--last", resume["CONTINUE"]])
        check(continued == seed and context == (("user", resume["SEED"]), ("assistant", common["RETURN"]),
                                                ("user", resume["CONTINUE"])),
              "same-folder scoped resume no longer selects the original conversation")
        state_files = {p.relative_to(root): p.read_bytes() for p in (root / "sqlite").glob("*.sqlite*") if p.is_file()}
        session_files = {p.relative_to(root): p.read_bytes() for p in (root / "home/sessions").rglob("*.jsonl")}
        check(state_files and len(session_files) == 1, "native control did not produce real state and rollout files")
        root.rename(destination)
        launch(destination, "moved-refused", ["resume", "--last", resume["CONTINUE"]], stop=True)
        check(len(list((destination / "home/sessions").rglob("*.jsonl"))) == 1 and
              all((destination / rel).read_bytes() == data for rel, data in (state_files | session_files).items()),
              "read-only guard changed the original metadata or transcript")
        launch(destination, "moved-refused-again", ["resume", "--last", resume["CONTINUE"]], stop=True)
        print("PASS moved-only history fails explicitly on both attempts; existing state and rollout bytes unchanged", flush=True)
        new_id, new_input = launch(destination, "moved-explicit-new", [resume["SEED"]])
        resumed_id, _ = launch(destination, "moved-legitimate-resume", ["resume", "--last", resume["CONTINUE"]])
        check(new_id != seed and resumed_id == new_id and new_input == (("user", resume["SEED"]),),
              "intentionally starting a new conversation did not re-enable normal in-folder resume")
        check(all((destination / rel).read_bytes() == data for rel, data in session_files.items()),
              "new same-folder history unexpectedly wrote the relocated old thread")
        print("PASS new native conversations still allowed and are resumable in the relocated workspace", flush=True)
    check(not root.exists() and sentinel.read_bytes() == b"synthetic external file unchanged" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "candidate used the pre-move directory or modified external files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    public = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-moved-guard-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, baseline = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        public["download_baseline"](baseline)
        stable = public["stage_tree"](baseline, root)
        pins = qualify_candidate(root, public, stable)
        destination = exercise(parent, root, host, helpers, resume, common)
        public["assert_unchanged"](destination, pins)
        print("PASS exact candidate packaged bytes unchanged; no user history, real accounts, archive or artifact", flush=True)


if __name__ == "__main__":
    main()
\n                if (-not ($isDayPart -or $isRollout)) { continue }\n                if (-not (Test-IsUnderDirectory -Path $path -Directory $Root)) { $unverified = $true; continue }\n                if ($isDayPart -and [IO.Directory]::Exists($path)) {\n                    $pending.Push(@($path, ($part[1] + 1)))\n                    continue\n                }\n                if (-not $isRollout) { $unverified = $true; continue }\n                $leaf = Get-Item -LiteralPath $path -Force -ErrorAction Stop\n                if ($leaf.PSIsContainer -or $leaf.LinkType -or ([string]$leaf.Mode).Contains('l')) {\n                    $unverified = $true\n                    continue\n                }\n                $reader = $null\n                try {\n                    $reader = [IO.File]::OpenText($path)\n                    $buf = New-Object char[] 1024\n                    $line = New-Object Text.StringBuilder\n                    $end = $false\n                    while ($line.Length -lt 262144 -and -not $end) {\n                        $count = $reader.Read($buf, 0, $buf.Length)\n                        if ($count -eq 0) { break }\n                        $nl = [Array]::IndexOf($buf, [char]10, 0, $count)\n                        if ($nl -ge 0) { $count = $nl; $end = $true }\n                        [void]$line.Append($buf, 0, $count)\n                    }\n                    if (-not $end) { $unverified = $true; continue }\n                    $meta = $line.ToString() | ConvertFrom-Json -ErrorAction Stop\n                    $cwd = [string]$meta.payload.cwd\n                    $cwd = $cwd -replace '^\\\\\\\\\\?\\\\(?=[A-Za-z]:\\\\)', ''\n                    if ($meta.type -cne 'session_meta' -or $cwd -cnotmatch '^[A-Za-z]:\\\\') {\n                        $unverified = $true\n                        continue\n                    }\n                    if ([IO.Path]::GetFullPath($cwd).TrimEnd('\\').Equals($target, [StringComparison]::OrdinalIgnoreCase)) {\n                        return 'current'\n                    }\n                    $other = $true\n                } catch {\n                    $unverified = $true\n                } finally {\n                    if ($reader) { $reader.Dispose() }\n                }\n            }\n        }\n    } catch {\n        return 'unverified'\n    }\n    if ($unverified) { return 'unverified' }\n    if ($other) { return 'other' }\n    return 'empty'\n}\n\n","tail":"$CodexLaunchArgs = Test-AndNormalizeCodexCliArgs -InputArgs $CodexLaunchArgs\n","guard":"\nif (Test-PortableScopedExecResume -Arguments @($CodexLaunchArgs)) {\n    $witness = Get-PortableResumeWorkspaceWitness -SessionHome $env:CODEX_HOME -Workspace $PortableWork\n    if ($witness -ne 'current') {\n        $reason = switch ($witness) {\n            'other' { '当前工作目录没有可确认的会话；如果便携目录搬移过，原会话文件仍可能留在包内。' }\n            'empty' { '当前便携目录没有可确认的已保存会话。' }\n            default { '无法安全核对当前工作目录的会话记录。' }\n        }\n        Write-Host \"未续聊：$reason 本次没有新建对话，也未修改历史或数据库。要开始新对话，请明确运行 codex exec。[CODEX-RESUME-CWD]\" -ForegroundColor Yellow\n        exit 2\n    }\n}\n"}
LAUNCHER_BLOB = "948ad1be4d9e9333dce780a23d8fcd4b4be0a708"
OWNER_BASE = "16ddf2e676f8999e265614f6a27faff866973fdc68b2053808f6bcaf687f12ed"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def identity(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def seal(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def qualify_candidate(root, public, stable):
    launcher = root / "run-codex.ps1"
    old = launcher.read_bytes()
    text = old.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    with_eol = lambda value: value.replace("\n", eol)
    check(text.count(PATCH["identifier"]) == 1 and text.count(with_eol(PATCH["tail"])) == 1,
          "portable launcher differs from the qualification baseline")
    edited = text.replace(PATCH["identifier"], with_eol(PATCH["insert"]) + PATCH["identifier"])
    edited = edited.replace(with_eol(PATCH["tail"]), with_eol(PATCH["tail"] + PATCH["guard"]))
    candidate = edited.encode("utf-8")
    sha = hashlib.sha1(f"blob {len(candidate)}\0".encode() + candidate).hexdigest()
    check(sha == LAUNCHER_BLOB, "tested candidate bytes do not match the exact reviewed source")
    clean = root / public["CLEANER"]
    old_cleaner = clean.read_bytes()
    manifest = json.loads(base64.b64decode(old_cleaner.split(b"# AI_FACTORY_BASE64:", 1)[1].strip(), validate=True))
    cleaner_template = public["public_source"](public["CLEANER"], public["TEMPLATE_BLOB"])
    owner = {name: item.copy() for name, item in stable.items()}
    owner[public["CLEANER"]] = identity(cleaner_template)
    cherry = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
    check(cherry in owner, "reviewed fixture lacks Cherry source")
    owner[cherry] = {"git_blob": "HEAD:" + cherry}
    check(seal(owner) == OWNER_BASE, "staged original owner inventory does not match its reviewed pin")
    member = "run-codex.ps1"
    now = identity(candidate)
    record = [now["size"], now["sha256"]]
    if len(manifest[member]) == 3:
        record.append(base64.b64encode(candidate).decode("ascii"))
    manifest[member] = record
    owner[member] = now
    launcher.write_bytes(candidate)
    data = json.dumps(manifest, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    bootstrap = "\n".join(f"    '{n}' = '{item[1]}'" for n, item in sorted(manifest.items()) if
                          n.casefold() in {"tool/portable-reset.py", "tool/python/lib/site-packages/distutils-precedence.pth"}
                          or n.casefold().startswith("tool/python/") and n.count("/") == 2)
    template = cleaner_template.decode("utf-8-sig")
    for marker, value in (("@@FACTORY_SHA@@", hashlib.sha256(data).hexdigest()),
                          ("# @@BOOTSTRAP@@", bootstrap),
                          ("@@FACTORY_DATA@@", base64.b64encode(data).decode("ascii"))):
        check(template.count(marker) == 1, "unexpected generated cleaner marker")
        template = template.replace(marker, value)
    rendered = template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig")
    clean.write_bytes(rendered)
    candidate_files = {**stable, member: now, public["CLEANER"]: identity(rendered)}
    print(f"CANDIDATE_RESUME_PINS blob={sha} owner={seal(owner)} tree={seal(candidate_files)} "
          f"cleaner={candidate_files[public['CLEANER']]['sha256']}", flush=True)
    return candidate_files


def exercise(parent, root, host, helpers, resume, common):
    cmd = helpers["CMD"]
    profile = helpers["fixture_environment"](host)
    sentinel = host / "untouched.txt"
    sentinel.write_bytes(b"synthetic external file unchanged")
    destination = parent / "Moved 便攜 AI"
    with resume["local_responses"](common) as (base, calls):
        values = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api", "CODEX_PROVIDER_MODE": "custom_provider",
                  "CODEX_BASE_URL": base, "CODEX_MODEL": resume["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true",
                  "CODEX_DISABLE_APPS": "true", "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                  "CODEX_STARTUP_INTERACTIVE": "false"}
        contents = "".join(f'$env:{name} = "{value}"\n' for name, value in values.items()).encode()
        (root / "env.local.ps1").write_bytes(contents)
        (root / "work").mkdir(exist_ok=True)

        def launch(current, label, args, *, stop=False):
            argv = [str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec", "--skip-git-repo-check", "--json",
                    "--output-last-message", label + ".txt", *args]
            with subprocess.Popen(argv, cwd=current, env=profile, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as child:
                try:
                    visible = child.communicate(timeout=75)[0]
                except subprocess.TimeoutExpired:
                    subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f",
                                    ],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=False)
                    raise AssertionError("owned Codex candidate did not exit") from None
            streams = list(resume["timeline"](visible))
            ids = [item.get("thread_id") for item in streams if item.get("type") == "thread.started"]
            guard = b"[CODEX-RESUME-CWD]" in visible
            launched = any(row.get("type") == "turn.completed" for row in streams)
            print(f"RESUME_GUARD stage={label} rc={child.returncode} guard={guard} "
                  f"started={len(ids)} model_requests={calls.qsize()} completed={launched}", flush=True)
            check(not helpers["held"](current / ".codex-portable.instance.lock"), "launcher retained its lock")
            if stop:
                check(guard and child.returncode == 2 and not ids and not launched and calls.empty()
                      and not (current / "work" / (label + ".txt")).exists(),
                      "proven relocation did not fail safely before creating a new turn")
                return "", ()
            check(not guard and child.returncode == 0 and len(ids) == 1 and launched and calls.qsize() == 1,
                  "candidate blocked an ordinary native session or failed its valid request")
            check(uuid.UUID(ids[0]).version is not None, "bad conversation ID in native control")
            on_wire = calls.get_nowait()
            check(on_wire[0] and (current / "work" / (label + ".txt")).read_text("utf-8").rstrip()
                  == common["RETURN"], "native loopback response did not complete")
            return ids[0], on_wire[2]

        seed, first = launch(root, "original-first", [resume["SEED"]])
        continued, context = launch(root, "original-resume", ["resume", "--last", resume["CONTINUE"]])
        check(continued == seed and context == (("user", resume["SEED"]), ("assistant", common["RETURN"]),
                                                ("user", resume["CONTINUE"])),
              "same-folder scoped resume no longer selects the original conversation")
        state_files = {p.relative_to(root): p.read_bytes() for p in (root / "sqlite").glob("*.sqlite*") if p.is_file()}
        session_files = {p.relative_to(root): p.read_bytes() for p in (root / "home/sessions").rglob("*.jsonl")}
        check(state_files and len(session_files) == 1, "native control did not produce real state and rollout files")
        root.rename(destination)
        launch(destination, "moved-refused", ["resume", "--last", resume["CONTINUE"]], stop=True)
        check(len(list((destination / "home/sessions").rglob("*.jsonl"))) == 1 and
              all((destination / rel).read_bytes() == data for rel, data in (state_files | session_files).items()),
              "read-only guard changed the original metadata or transcript")
        launch(destination, "moved-refused-again", ["resume", "--last", resume["CONTINUE"]], stop=True)
        print("PASS moved-only history fails explicitly on both attempts; existing state and rollout bytes unchanged", flush=True)
        new_id, new_input = launch(destination, "moved-explicit-new", [resume["SEED"]])
        resumed_id, _ = launch(destination, "moved-legitimate-resume", ["resume", "--last", resume["CONTINUE"]])
        check(new_id != seed and resumed_id == new_id and new_input == (("user", resume["SEED"]),),
              "intentionally starting a new conversation did not re-enable normal in-folder resume")
        check(all((destination / rel).read_bytes() == data for rel, data in session_files.items()),
              "new same-folder history unexpectedly wrote the relocated old thread")
        print("PASS new native conversations still allowed and are resumable in the relocated workspace", flush=True)
    check(not root.exists() and sentinel.read_bytes() == b"synthetic external file unchanged" and
          not any(file.is_file() and file != sentinel for file in host.rglob("*")),
          "candidate used the pre-move directory or modified external files")
    return destination


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    public = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    resume = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    with tempfile.TemporaryDirectory(prefix="ai-codex-moved-guard-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, baseline = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        public["download_baseline"](baseline)
        stable = public["stage_tree"](baseline, root)
        pins = qualify_candidate(root, public, stable)
        destination = exercise(parent, root, host, helpers, resume, common)
        public["assert_unchanged"](destination, pins)
        print("PASS exact candidate packaged bytes unchanged; no user history, real accounts, archive or artifact", flush=True)


if __name__ == "__main__":
    main()
