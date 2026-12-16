"""Compare real Windows reset preview choices, never authorizing file deletion."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
PRODUCT = "tool/portable-reset.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OWNER = "5e16376d7a7e30878803fae573ab5eadd302049d42c99551a7a21ebc7d37a63c"
OLD = "ca9dd2f887acfaa0674a9071e938f7400980a006"
NEW = "1f00fa3e43455249348f7ee51896a24a8bf01c86"
DRIVER = "f971d4708c6b1de8dd70563d1ede922f4fcdb3ff"
EDIT = json.loads(r'''["        if answer in (\"y\", \"yes\"):\n            return True\n        if answer in (\"n\", \"no\", \"\"):\n            return False\n","        # Match the launcher's IME shortcuts for choosing a preview only.\n        # The separate destructive RESET confirmation still requires ASCII.\n        if answer in (\"y\", \"yes\", \"ｙ\"):\n            return True\n        if answer in (\"n\", \"no\", \"ｎ\", \"\"):\n            return False\n        print(\"请输入 Y 或 N（也接受全角），回车保留。\")\n"]''')
LABELS = ("工作区 work：还原为发布状态", "插件 plugins：还原为发布状态", "技能 skills：还原为发布状态")


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "original reset helper differs")
    a, b = (s.encode("utf-8") for s in EDIT)
    check(raw.count(a) == 1, "exact reset input change missing")
    fixed = raw.replace(a, b, 1)
    check(blob(fixed) == NEW, "candidate reset git identity differs")
    return fixed


def fixtures(stage, scratch):
    # Keep the actual shipped BAT. Only the existing test driver switches
    # which documented flags it supplies in this runner-local test.
    raw = stage["public_source"]("ci/ai-windows/public-launchers.py", DRIVER)
    a = b'argv.extend(("' + "清理缓存.bat".encode() + b'", "-InteractiveMode", "-PreserveWork", "-CleanSkills"))'
    z = b'argv.extend(("' + "清理缓存.bat".encode() + b'", "-InteractiveMode"))'
    check(raw.count(a) == 1, "driver path differs")
    test_driver = scratch / "test-reset-console.py"
    test_driver.write_bytes(raw.replace(a, z, 1))
    return runpy.run_path(str(test_driver))


def trial(root, host, tools, witnesses, *, changed):
    env = dict(tools["fixture_environment"](host), AI_PUBLIC_MIXED_RESET="1")
    env.pop("OPENAI_API_KEY", None)
    with tools["Console"](root, env, columns=210, codepage=950 if changed else 936) as terminal:
        for i, (label, wide, narrow) in enumerate(zip(LABELS, ("Ｙ", "Ｎ", "ｙ"), ("Y", "N", "Y"))):
            terminal.need(label, timeout=35)
            terminal.send(wide)
            following = LABELS[i + 1] if i < 2 else "CLEANUP_PREVIEW"
            marker, _ = terminal.need_one((label, following), timeout=50)
            check(marker == (following if changed else label), "unexpected Chinese IME reset behavior")
            if not changed:
                terminal.send(narrow)
                terminal.need(following, timeout=50)
        terminal.need("CLEANUP_PREVIEW")
        terminal.need("work 还原")
        terminal.need("plugins 保留")
        terminal.need("skills 还原")
        terminal.need("输入 RESET")
        check(all(p.read_bytes() == content for p, content in witnesses.items()),
              "preview removed or changed fixture data")
        terminal.send("ＲＥＳＥＴ" if changed else "")
        terminal.need("CLEANUP_CANCELLED")
        terminal.finish()
        check(b"CLEANUP_RESET_OK" not in terminal.text, "unconfirmed reset unexpectedly executed")
    check(all(p.read_bytes() == content for p, content in witnesses.items()) and not list(host.iterdir()),
          "unconfirmed preview altered fixture or unrelated host state")
    print(f"RESET_IME candidate={changed} work=restore plugins=keep skills=restore; "
          f"wide_preliminary_keys_accepted={changed}; no deletion approved", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-reset-ime-preview-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        tools = fixtures(stage, base)

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        helper = root / PRODUCT
        old = helper.read_bytes()
        check(owner() == OWNER and blob(old) == OLD, "original package identity differs")
        witnesses = {}
        for name in ("work/user-test.txt", "home/plugins/user-test.txt", "home/skills/user-test.txt",
                     "tmp/user-fixture-cache.log"):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            check(not path.exists(), "unexpected fixture conflict")
            data = ("test-owned bytes - " + name).encode()
            path.write_bytes(data)
            witnesses[path] = data

        trial(root, host, tools, witnesses, changed=False)

        fixed = candidate(old)
        helper.write_bytes(fixed)
        files[PRODUCT] = item(fixed)
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)

        trial(root, host, tools, witnesses, changed=True)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(fixed)} sha256={item(fixed)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=WINDOWS_PREVIEW_FIX; ASCII RESET safeguard unchanged", flush=True)


if __name__ == "__main__":
    main()
