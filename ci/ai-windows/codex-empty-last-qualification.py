"""Show native Codex --last fallback, and qualify the empty-history guard on Windows."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import uuid


HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "c637d84df98d982cac1a387237e6d4618954dd696ff8a5629ed0ae4794a6714b"
OLD_BLOB = "3207c2a8d14c93b2d1e906ead9557d1df4adaa0b"
NEW_BLOB = "05f80d6b4bb11607c4c88813faa414be96dd3971"
NEW_SHA = "560a60e8340d7f7371c37ce50f8c11e1e57d588fb1d9605252ab16bbdcfbd158"
PATCHES = (
    ("# The official non-interactive resume can silently create a new conversation\n# when --last finds no session in the current cwd (especially after relocation).\n# Fail the ordinary scoped form before native startup; never broaden it to --all\n# or rewrite the upstream state database to guess which history the user meant.\nfunction Test-PortableScopedExecResume {\n    param([string[]]$Arguments)\n    if ($Arguments.Count -lt 3 -or $Arguments[0] -cnotin @('exec','e')) { return $false }\n    $resume = $false\n    $last = $false\n    for ($i = 1; $i -lt $Arguments.Count; $i++) {\n        $arg = $Arguments[$i]\n        if ($arg -ceq '--') { break }\n        if ($arg -cin @('-h','--help','-V','--version')) { return $false }\n        if ($arg -cin @('-m','--model','-o','--output-last-message','--output-schema',\n                       '-i','--image','--color','--thread-source','--cloud-env','--cyber-access-program')) {\n            $i++\n            continue\n        }\n        if (-not $resume -and -not $arg.StartsWith('-')) {\n            if ($arg -cne 'resume') { return $false }\n            $resume = $true\n        } elseif ($resume) {\n            if ($arg -ceq '--all') { return $false } # explicit native scope, not the default\n            if ($arg -ceq '--last') { $last = $true }\n        }\n    }\n    return ($resume -and $last)\n}\n\n", "# The official non-interactive resume can silently create a new conversation\n# when --last finds no session. Keep the user's explicit scope, but don't treat\n# positively empty active history as permission to start a new task.\nfunction Get-PortableExecLastResumeScope {\n    param([string[]]$Arguments)\n    if ($Arguments.Count -lt 3 -or $Arguments[0] -cnotin @('exec','e')) { return '' }\n    $resume = $false\n    $last = $false\n    $all = $false\n    for ($i = 1; $i -lt $Arguments.Count; $i++) {\n        $arg = $Arguments[$i]\n        if ($arg -ceq '--') { break }\n        if ($arg -cin @('-h','--help','-V','--version')) { return '' }\n        if ($arg -cin @('-m','--model','-o','--output-last-message','--output-schema',\n                       '-i','--image','--color','--thread-source','--cloud-env','--cyber-access-program')) {\n            $i++\n            continue\n        }\n        if (-not $resume -and -not $arg.StartsWith('-')) {\n            if ($arg -cne 'resume') { return '' }\n            $resume = $true\n        } elseif ($resume) {\n            if ($arg -ceq '--all') { $all = $true }\n            if ($arg -ceq '--last') { $last = $true }\n        }\n    }\n    if (!($resume -and $last)) { return '' }\n    if ($all) { return 'all' }\n    return 'workspace'\n}\n\n"),
    ("if (Test-PortableScopedExecResume -Arguments @($CodexLaunchArgs)) {\n    $witness = Get-PortableResumeWorkspaceWitness -SessionHome $env:CODEX_HOME -Workspace $PortableWork\n    if ($witness -eq 'other') {", "$lastResumeScope = Get-PortableExecLastResumeScope -Arguments @($CodexLaunchArgs)\nif ($lastResumeScope) {\n    $witness = Get-PortableResumeWorkspaceWitness -SessionHome $env:CODEX_HOME -Workspace $PortableWork\n    if ($witness -eq 'empty') {\n        Write-Host '未续聊：目前没有可续用的未封存会话。本次没有发送提示或新建对话。可先恢复已封存会话，或用 codex exec 明确开始新对话。[CODEX-RESUME-EMPTY]' -ForegroundColor Yellow\n        exit 2\n    }\n    if ($lastResumeScope -eq 'workspace' -and $witness -eq 'other') {"),
)


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def info(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def candidate(before):
    check(blob(before) == OLD_BLOB, "unexpected original Codex launcher")
    data = before
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    for old, replacement in PATCHES:
        anchor = old.encode("utf-8").replace(b"\n", newline)
        check(data.count(anchor) == 1, "candidate Codex launcher edit became ambiguous")
        data = data.replace(anchor, replacement.encode("utf-8").replace(b"\n", newline), 1)
    check(blob(data) == NEW_BLOB and info(data)["sha256"] == NEW_SHA, "candidate Codex launcher identity mismatch")
    print(f"CANDIDATE member={PRODUCT} git={NEW_BLOB} sha256={NEW_SHA}", flush=True)
    return data


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    common = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    fixtures = runpy.run_path(str(HERE.with_name("codex-native-archive.py")))
    timeline = runpy.run_path(str(HERE.with_name("codex-native-resume.py")))["timeline"]
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    seeded, explicit_new = fixtures["SEED"]
    continued, declined = fixtures["NEXT"]
    with tempfile.TemporaryDirectory(prefix="codex-no-empty-resume-fallback-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, archive, fake = base / "便携 Codex 續聊", base / "public.zip", base / "fake-host"
        fake.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: info(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "reviewed old source inventory mismatch")
        path = root / PRODUCT
        original = path.read_bytes()
        after = candidate(original)
        env = tools["fixture_environment"](fake)
        env.update(CODEX_HOME=str(fake), CODEX_SQLITE_HOME=str(fake))
        active, archived = root / "home/sessions", root / "home/archived_sessions"
        state = root / "sqlite"
        cfg = root / "env.local.ps1"
        cmd = tools["CMD"]

        def active_files():
            return list(active.rglob("*.jsonl"))

        def snapshot_index():
            return {p.name: p.read_bytes() for p in state.glob("state_*") if p.is_file()}

        with fixtures["local_api"](common) as (endpoint, receipts):
            settings = {"OPENAI_API_KEY": common["MARKER"], "CODEX_AUTH_MODE": "api",
                        "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": endpoint,
                        "CODEX_MODEL": fixtures["MODEL"], "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                        "CODEX_ENABLE_PLUGINS": "false", "CODEX_PROXY_ENABLED": "false",
                        "CODEX_STARTUP_INTERACTIVE": "false"}
            fixture_config = "".join(f'$env:{key} = "{value}"\n' for key, value in settings.items()).encode()
            cfg.write_bytes(fixture_config)

            def invoke(label, args, *, batch=True):
                prefix = ["exec", "--skip-git-repo-check", "--json"] if batch else []
                with subprocess.Popen([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--codex", *prefix, *args],
                                      cwd=root, env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
                    try:
                        data = process.communicate(timeout=65)[0]
                    except subprocess.TimeoutExpired:
                        subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(process.pid), "/t", "/f"],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       timeout=8, check=False)
                        raise AssertionError(label + ": test-owned fixture timed out") from None
                ev = list(timeline(data))
                ids = [item.get("thread_id") for item in ev if item.get("type") == "thread.started"]
                done = sum(item.get("type") == "turn.completed" for item in ev)
                requests = [receipts.get_nowait() for _ in range(receipts.qsize())]
                print(f"RESUME_EMPTY {label} rc={process.returncode} requests={len(requests)} "
                      f"started={len(ids)} completed={done}", flush=True)
                check(not tools["held"](root / ".codex-portable.instance.lock"), "Codex fixture lock retained")
                return process.returncode, data, ids, done, requests

            def refused(label, args):
                rc, out, ids, done, req = invoke(label, args)
                check(rc == 2 and b"[CODEX-RESUME-EMPTY]" in out and not ids and not done and not req
                      and not active_files(), "confirmed no-history resume started work or did not stop clearly")

            def successful(label, args, context):
                rc, _, ids, done, req = invoke(label, args)
                check(rc == 0 and done == 1 and len(ids) == 1 and req == [(True, context)],
                      "actual original Codex request did not reach the expected own loopback state")
                check(str(uuid.UUID(ids[0])) == ids[0], "native thread identity")
                return ids[0]

            check(not active_files() and not list(archived.rglob("*.jsonl")), "public package was not a fresh fixture")
            state_before = snapshot_index()
            path.write_bytes(after)
            refused("after-cold-default-scope", ["resume", "--last", seeded])
            check(snapshot_index() == state_before, "cold refusal changed the fixture index")
            path.write_bytes(original)
            first = successful("before-cold-native-fallback", ["resume", "--last", seeded], (seeded,))
            check(len(active_files()) == 1 and first in active_files()[0].name,
                  "old fallback did not create a persistent conversation")
            print("PASS A/B fresh Windows: original --last silently starts a new persisted task and sends the prompt; "
                  "candidate stops with zero requests and no new session or index changes", flush=True)
            path.write_bytes(after)
            old_rollout = active_files()[0]
            receipt = old_rollout.read_bytes()
            found = successful("after-native-last-all-with-live-history",
                               ["resume", "--all", "--last", continued], (seeded, continued))
            check(found == first and old_rollout.read_bytes().startswith(receipt), "existing native --all resumed wrong thread")
            before_archive = old_rollout.read_bytes()
            rc, out, ids, done, req = invoke("native-local-archive", ["archive", first], batch=False)
            saved = list(archived.rglob("*.jsonl"))
            check(rc == 0 and b"Archived session " in out and not done and not req and not ids
                  and len(saved) == 1 and not active_files() and saved[0].read_bytes() == before_archive,
                  "only the generated test archive should remain")
            archive_index = snapshot_index()
            refused("after-archived-only-last-all", ["resume", "--last", "--all", declined])
            check(snapshot_index() == archive_index and saved[0].read_bytes() == before_archive,
                  "archived-only refusal changed local metadata or history")
            new = successful("after-explicit-new-exec", [explicit_new], (explicit_new,))
            check(new != first and len(active_files()) == 1 and saved[0].read_bytes() == before_archive,
                  "user-requested new task changed a previously archived session")
            check(cfg.read_bytes() == fixture_config and not list(fake.iterdir()) and
                  not (root / "home/auth-browser.json").exists() and not (root / "home/auth-account-json.json").exists(),
                  "loopback case changed unrelated settings, account or inherited host files")
            print("PASS archived-only --last --all never sends or creates; real active --last --all "
                  "retains the same UUID and context; explicit exec remains available", flush=True)

        files[PRODUCT] = info(after)
        cleaner = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                          lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(cleaner)
        files[CLEANER] = info(cleaner)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={info(cleaner)['sha256']}", flush=True)
    check(not base.exists(), "runner-owned test history wasn't reclaimed")
    print("PASS source-pinned original Windows Codex; test-only loopback, no real account, archive or artifact upload", flush=True)


if __name__ == "__main__":
    main()
