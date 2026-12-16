"""Qualify proposed Google G save behavior in the hash-pinned Windows package."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve()
MEMBER = "tool/antigravity/menu.py"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
CLEANER = "清理缓存.ps1"


def identity(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def checked_candidate(raw, check):
    pending = raw
    for before, after in json.loads(PATCH):
        needle = before.encode()
        check(pending.count(needle) == 1, "candidate patch expected exactly one source match")
        pending = pending.replace(needle, after.encode(), 1)
    pins = json.loads(PINS)
    blob = hashlib.sha1(f"blob {len(pending)}\0".encode("ascii") + pending).hexdigest()
    check(identity(pending)["sha256"] == pins["sha256"] and blob == pins["blob"],
          "candidate source hashes changed")
    return pending


def run_unit_fixture(root, repo):
    unittest_file = root / "tests/test_antigravity_menu.py"
    unittest_file.parent.mkdir()
    shutil.copyfile(repo / "tests/test_antigravity_menu.py", unittest_file)
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(unittest_file)],
                   cwd=root, stdin=subprocess.DEVNULL, check=True, timeout=80)


def main():
    native = runpy.run_path(str(HERE.with_name("google-preferences-concurrent-edit.py")))
    check = native["check"]
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helper = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    repo = HERE.parents[2]
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    if sys.argv[1:] == ["--unit-only"]:
        original = stage["public_source"](MEMBER, "a26cb39c5e9c761818f29d995068b6eda0561ba2")
        with tempfile.TemporaryDirectory(prefix="agy-staged-unit-candidate-", dir=os.environ["RUNNER_TEMP"]) as tmp:
            root = Path(tmp).resolve()
            dest = root / MEMBER
            dest.parent.mkdir(parents=True)
            dest.write_bytes(checked_candidate(original, check))
            shutil.copyfile(repo / "tool/cli-versions.json", root / "tool/cli-versions.json")
            run_unit_fixture(root, repo)
        print("PASS corrected unit fixtures with the byte-identical Windows-qualified preference candidate", flush=True)
        return
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="ai-agy-preference-write-proof-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host, archive = parent / "AI Portable", parent / "fake-host", parent / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        installed = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner_pin(values):
            return packer["owner_inventory"]({**values, CLEANER: identity(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        approved = (repo / "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
        check(owner_pin(installed) == approved, "starting inventory does not match the reviewed owner source")
        native["verify"](root, host, helper, before=True)
        path = root / MEMBER
        pending = path.read_bytes()
        check(identity(pending) == installed[MEMBER], "baseline product bytes changed")
        pending = checked_candidate(pending, check)
        sealed = identity(pending)
        path.write_bytes(pending)
        installed[MEMBER] = sealed

        def read(name):
            return template if name == CLEANER else (root / stage["relative"](name)).read_bytes()

        rendered = packer["render_cleaner"]({name: entry for name, entry in installed.items() if name != CLEANER}, read)
        (root / CLEANER).write_bytes(rendered)
        installed[CLEANER] = identity(rendered)
        print(f"PREF_WRITE_PINS owner={owner_pin(installed)} tree={packer['owner_inventory'](installed)} "
              f"cleaner={installed[CLEANER]['sha256']}", flush=True)
        native["verify"](root, host, helper)
        run_unit_fixture(root, repo)
        stage["assert_unchanged"](root, installed)
        print("PASS exact proposed Google G write behavior; Windows package source matched, no artifact published", flush=True)


PATCH = "[[\"        self.prefs, self.saved = (Preferences(), False) if recover else Preferences.inspect(self.config)\",\"        self.prefs, self.saved = (Preferences(), False) if recover else Preferences.inspect(self.config)\\n        # None is an invalid file explicitly reopened in G's repair flow.\\n        self._prefs_seen = None if recover else (self.prefs, self.saved)\"],[\"    def save(self, prefs):\\n        prefs.save(self.config)\\n        self.prefs = prefs\\n        self.saved = True\\n        say(\\\"已保存设置。\\\")\",\"    def save(self, prefs):\\n        # The wrapper lock excludes another launcher, not an editor changing\\n        # the file while we wait for a menu choice. Do not overwrite fields\\n        # from a newer snapshot that the user did not see when choosing.\\n        try:\\n            current = Preferences.inspect(self.config)\\n        except InvalidPreferences:\\n            current = None\\n        if current != self._prefs_seen:\\n            raise PortableError(\\\"Google 设置文件已在外部变更，本次未保存。\\\"\\n                                \\\"请返回 AI 选择菜单，再重新按 G 修改。[AGY-PREFS-CHANGED]\\\")\\n        prefs.save(self.config)\\n        self.prefs = prefs\\n        self.saved = True\\n        self._prefs_seen = (prefs, True)\\n        say(\\\"已保存设置。\\\")\"]]"
PINS = "{\"sha256\":\"2fa0a84427c1240fc3515bde52c5cfb7811d5f83fb15e7d0c7ae489a3befed7a\",\"blob\":\"f7304ef1bb027216dcfe58a0bcf91ea52d71843c\"}"


if __name__ == "__main__":
    main()
