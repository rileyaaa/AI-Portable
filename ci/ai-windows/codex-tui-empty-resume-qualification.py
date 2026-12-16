"""Exercise original Windows interactive Codex resume --last on a fresh profile."""
import hashlib
import json
import os
from pathlib import Path
import queue
import runpy
import sys
import tempfile
import time


HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
DRIVER = "ci/ai-windows/public-launchers.py"
DRIVER_BLOB = "a34d594f8f6d3692c6ad8b2ae0a34322ae3366c6"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "d27b627e3aeb5390b6c434282bc2d081430f0efb74ea5d4b34f0b6dd0a70b8e6"
EDITS = (
    ("# The official non-interactive resume can silently create a new conversation\n# when --last finds no session. Keep the user's explicit scope, but don't treat\n# positively empty active history as permission to start a new task.\nfunction Get-PortableExecLastResumeScope {\n    param([string[]]$Arguments)\n    if ($Arguments.Count -lt 3 -or $Arguments[0] -cnotin @('exec','e')) { return '' }\n    $resume = $false\n    $last = $false\n    $all = $false\n    for ($i = 1; $i -lt $Arguments.Count; $i++) {\n        $arg = $Arguments[$i]\n        if ($arg -ceq '--') { break }\n        if ($arg -cin @('-h','--help','-V','--version')) { return '' }\n        if ($arg -cin @('-m','--model','-o','--output-last-message','--output-schema',\n                       '-i','--image','--color','--thread-source','--cloud-env','--cyber-access-program')) {\n            $i++\n            continue\n        }\n        if (-not $resume -and -not $arg.StartsWith('-')) {\n            if ($arg -cne 'resume') { return '' }\n            $resume = $true\n        } elseif ($resume) {\n            if ($arg -ceq '--all') { $all = $true }\n            if ($arg -ceq '--last') { $last = $true }\n        }\n    }\n    if (!($resume -and $last)) { return '' }\n    if ($all) { return 'all' }\n    return 'workspace'\n}\n\n", "# The official resume can silently create a new conversation when --last\n# finds no session. Keep each entry's scope, but don't treat positively\n# empty active history as permission to start a new task.\nfunction Get-PortableLastResumeScope {\n    param([string[]]$Arguments)\n    if ($Arguments.Count -lt 2) { return '' }\n    $tui = $Arguments[0] -ceq 'resume'\n    if (!$tui -and $Arguments[0] -cnotin @('exec','e')) { return '' }\n    $resume = $tui\n    $last = $false\n    $all = $false\n    $positionals = 0\n    for ($i = 1; $i -lt $Arguments.Count; $i++) {\n        $arg = $Arguments[$i]\n        if ($arg -ceq '--') {\n            $positionals += $Arguments.Count - $i - 1\n            break\n        }\n        if ($arg -cin @('-h','--help','-V','--version')) { return '' }\n        if ($arg -cin @('-m','--model','-o','--output-last-message','--output-schema',\n                       '-i','--image','--color','--thread-source','--cloud-env','--cyber-access-program')) {\n            $i++\n            continue\n        }\n        if (-not $resume -and -not $arg.StartsWith('-')) {\n            if ($arg -cne 'resume') { return '' }\n            $resume = $true\n        } elseif ($resume) {\n            if ($arg -ceq '--all') { $all = $true }\n            elseif ($arg -ceq '--last') { $last = $true }\n            elseif (-not $arg.StartsWith('-')) { $positionals++ }\n        }\n    }\n    # Interactive last with both an explicit identifier and a prompt goes\n    # through native explicit-ID lookup, not the default latest fallback.\n    if (!($resume -and $last) -or ($tui -and $positionals -gt 1)) { return '' }\n    if ($tui) { return 'interactive' }\n    if ($all) { return 'all' }\n    return 'workspace'\n}\n\n"),
    ("$lastResumeScope = Get-PortableExecLastResumeScope -Arguments @($CodexLaunchArgs)", "$lastResumeScope = Get-PortableLastResumeScope -Arguments @($CodexLaunchArgs)"),
)


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def info(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def candidate(raw):
    check(blob(raw) == "05f80d6b4bb11607c4c88813faa414be96dd3971", "not the exact reviewed original launcher")
    eol = b"\r\n" if b"\r\n" in raw else b"\n"
    data = raw
    for before, after in EDITS:
        anchor = before.encode("utf-8").replace(b"\n", eol)
        check(data.count(anchor) == 1, "ambiguous exact test candidate")
        data = data.replace(anchor, after.encode("utf-8").replace(b"\n", eol), 1)
    check(blob(data) == "cd1bcf19d207b6d2d90c5566e653b5bbf8475552" and
          info(data)["sha256"] == "7c68c477d568796379568d221adcfe5cc0e2b050123ee6ed6a09d537eba2eed8", "candidate data differs")
    print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={info(data)['sha256']}", flush=True)
    return data


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    wire = runpy.run_path(str(HERE.with_name("codex-responses-loopback.py")))
    fixtures = runpy.run_path(str(HERE.with_name("codex-native-archive.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    stage["public_source"](DRIVER, DRIVER_BLOB)
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    agreed_prompt = fixtures["SEED"][0]
    check(agreed_prompt == "Active fixture conversation: A19.", "fixture seed mismatch")
    with tempfile.TemporaryDirectory(prefix="codex-interactive-resume-empty-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, archive, host = base / "便携 互動續聊", base / "public.zip", base / "test-host"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: info(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "not the immutable reviewed base")
        env = tools["fixture_environment"](host)
        env.update(CODEX_HOME=str(host), CODEX_SQLITE_HOME=str(host))
        env.pop("OPENAI_API_KEY", None)
        product = root / PRODUCT
        original = product.read_bytes()
        final = candidate(original)
        lock = root / ".codex-portable.instance.lock"
        active = root / "home/sessions"
        archived = root / "home/archived_sessions"

        def wait_released():
            deadline = time.monotonic() + 16
            while tools["held"](lock) and time.monotonic() < deadline:
                time.sleep(.18)
            check(not tools["held"](lock), "owned window close did not release the Codex lock")

        def term(mode):
            return tools["Console"](root, dict(env, AI_PUBLIC_CODEX_TUI_RESUME=mode), columns=155, codepage=65001)

        def files_in_history():
            return list(active.rglob("*.jsonl"))

        def await_content(terminal, marker):
            restricted = ("Open restricted", "Open existing task")
            seen, _ = terminal.need_one((marker, *restricted, "Do you trust the contents"), timeout=90)
            if seen in restricted:
                # In pinned 0.177.3, both these restricted variants are
                # the first row. Use its numeric selector then explicit
                # Enter; Down highlights Quit / Back (not a safe choice).
                with terminal.cv:
                    terminal.mark = len(terminal.text)
                os.write(terminal.keys, b"1")
                time.sleep(.18)
                os.write(terminal.keys, b"\r")
                terminal.need(marker, timeout=50)
            else:
                check(seen == marker, "the owned fixture did not reach the regular restricted TUI")

        check(not files_in_history() and not list(archived.rglob("*.jsonl")), "fixture did not begin empty")
        with fixtures["local_api"](wire) as (endpoint, model):
            cfg = {"OPENAI_API_KEY": wire["MARKER"], "CODEX_AUTH_MODE": "api",
                   "CODEX_MODEL": fixtures["MODEL"], "CODEX_REASONING_EFFORT": "medium",
                   "CODEX_BASE_URL": endpoint, "CODEX_PROVIDER_MODE": "custom_provider",
                   "CODEX_PROXY_ENABLED": "false", "CODEX_DISABLE_WEBSOCKET": "true", "CODEX_DISABLE_APPS": "true",
                   "CODEX_ENABLE_PLUGINS": "false", "CODEX_STARTUP_INTERACTIVE": "false"}
            original_cfg = "".join(f'$env:{k}="{v}"\n' for k, v in cfg.items()).encode("utf-8")
            (root / "env.local.ps1").write_bytes(original_cfg)
            if sys.argv[1:] == ["--continue-evidence"]:
                # The previous Windows job already proved cold rc2 / zero requests
                # with these exact candidate bytes; don't run that result again.
                print("Previously observed cold refusal kept; continuing at the native old and active controls",
                      flush=True)
            else:
                product.write_bytes(final)
                with term("last-draft") as after:
                    after.need("[CODEX-RESUME-EMPTY]", timeout=80)
                    after.need("FIXTURE_DIRECT_CODEX_TUI_RC=2", timeout=20)
                    check(tools["k"].WaitForSingleObject(after.proc.process, 10000) == 0,
                          "cold refusal did not return to its disposable driver")
                check(model.empty() and not files_in_history() and not tools["held"](lock),
                      "cold interactive refusal made a model request or created a conversation")
                print("PASS candidate cold interactive resume stops with rc2, no conversation and zero requests", flush=True)

                product.write_bytes(original)
            with term("last-draft") as old:
                await_content(old, "第二行。")
                try:
                    observed = model.get(timeout=40)
                except queue.Empty:
                    raise AssertionError("old interactive last did not submit its positional draft") from None
                check(observed == (True, (agreed_prompt,)), "only the fixture prompt may reach the owned loopback")
                old.need("第二行。", timeout=45)
                check(tools["held"](lock), "old model round trip must happen inside the actual native TUI")
            wait_released()
            active_files = files_in_history()
            check(len(active_files) == 1, "original interactive fallback did not persist a single conversation")
            original_rollout = active_files[0].read_bytes()
            check(agreed_prompt.encode("utf-8") in original_rollout, "original fixture draft not present in its saved thread")
            print("PASS original interactive resume --last on a fresh tree made one actual model request "
                  "and persisted the new conversation", flush=True)

            product.write_bytes(final)
            with term("last-history") as reopened:
                await_content(reopened, agreed_prompt)
                reopened.need("第二行。", timeout=35)
                check(tools["held"](lock), "real restored history was not displayed by the active native TUI")
            wait_released()
            check(model.empty() and files_in_history() == active_files and
                  active_files[0].read_bytes().startswith(original_rollout),
                  "interactive resume did not keep the same real history/old transcript and zero new model requests")
            check(not list(host.iterdir()) and (root / "env.local.ps1").read_bytes() == original_cfg
                  and not (root / "home/auth-browser.json").exists()
                  and not (root / "home/auth-account-json.json").exists(),
                  "synthetic owned case modified a host or persistent account")
            print("PASS with actual interactive history, Windows resume still opens the same transcript "
                  "without another request or a new conversation", flush=True)
        files[PRODUCT] = info(final)
        new_cleaner = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                              lambda n: template if n == CLEANER else (root/n).read_bytes())
        (root / CLEANER).write_bytes(new_cleaner)
        files[CLEANER] = info(new_cleaner)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={info(new_cleaner)['sha256']}", flush=True)
    check(not base.exists(), "Windows-owned scratch not reclaimed")
    print("PASS original Windows interactive TUI, only loopback and fixture conversation, no account or new archive", flush=True)


if __name__ == "__main__":
    main()
