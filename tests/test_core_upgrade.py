"""Synthetic upgrade policy fixtures. They are not Windows/native evidence."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
UP = runpy.run_path(str(ROOT / "ci/ai-upgrade/upgrade.py"))
PACK = runpy.run_path(str(ROOT / "tool/package-release.py"))
FIX = runpy.run_path(str(ROOT / "tests/test_runtime_upgrade_overlay.py"))


def dumped(obj):
    return json.dumps(obj).encode()


def pin(version, marker="a", build="1234"):
    return {"version": version, "url": "https://storage.googleapis.com/antigravity-public/"
            f"antigravity-cli/{version}-{build}/windows-x64/cli_windows_x64.exe",
            "sha512": marker * 128}


def digest(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE).decode().strip()


def write(root, files):
    for path, body in files.items():
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)


class StablePlan(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.current_c, self.current_g = "0.179.0", "1.6.0"
        self.next_c, self.next_g = self.current_c, self.current_g
        self.flags = dict(draft=False, prerelease=False)
        self.current_pin = pin(self.current_g)
        self.feed = self.current_pin.copy()
        self.requests = []
        self.arc = "codex-package-x86_64-pc-windows-msvc.tar.gz"
        self.codex = SimpleNamespace(ARCHIVE=self.arc, LATEST_STABLE_API="latest",
                                     github_request=self.metadata, official_plan=self.plan)
        write(self.root, {
            UP["CODEX_LOCK"]: dumped({"target": "x86_64-pc-windows-msvc", "version": self.current_c,
                                       "archive": self.asset(self.current_c)["browser_download_url"],
                                       "archive_sha256": "c" * 64}),
            UP["GOOGLE_LOCK"]: dumped(self.current_pin),
        })
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@invalid.example", "commit", "-qm", "locked")
        self.base = git(self.root, "rev-parse", "HEAD")

    def asset(self, version):
        return {"name": self.arc, "digest": "sha256:" + "c" * 64,
                "browser_download_url": f"https://github.com/openai/codex/releases/download/rust-v{version}/{self.arc}"}

    def metadata(self, url):
        self.requests.append(url)
        version = self.next_c if url == "latest" else url.rsplit("rust-v", 1)[-1]
        return dumped({"tag_name": "rust-v" + version, **self.flags, "assets": [self.asset(version)]})

    def plan(self, _repo, url):
        self.requests.append(url)
        version = url.rsplit("rust-v", 1)[-1]
        return {"old_version": self.current_c, "version": version, "release_url": url,
                "prerelease": self.flags["prerelease"]}

    def discover(self, codex="", google=""):
        return UP["discover"](self.root, codex, google, codex=self.codex, feed=lambda: self.feed)

    def test_equal_versions_are_verified_not_downloaded(self):
        with patch.dict(UP["discover"].__globals__, {"fetch": lambda *a, **k: self.fail("binary download") }):
            result = self.discover()
        self.assertEqual(result["base"], self.base)
        self.assertEqual(len(self.requests), 2)
        self.assertFalse(any(UP["changed"](result, name) for name in ("codex", "google")))
        self.assertEqual(git(self.root, "status", "--short"), "")

    def test_either_or_both_changes_are_unambiguous(self):
        for c, g in ((True, False), (False, True), (True, True)):
            with self.subTest(c=c,g=g):
                self.next_c = "0.180.0" if c else self.current_c
                self.feed = pin("1.7.0") if g else self.current_pin
                plan = self.discover()
                self.assertEqual(tuple(UP["changed"](plan, n) for n in ("codex", "google")), (c,g))
                self.assertEqual(plan, self.discover(self.next_c, self.feed["version"]))

    def test_only_stable_semver_inputs(self):
        for version in ("0.180.0-alpha.1", "2.0.0-beta", "1.2.3-rc.2", "../1.2.3", "v1.2.3", "01.2.3", "1.2.3+meta", "1.2.3\n"):
            with self.subTest(version=version):
                for value in ((version,""), ("",version)):
                    with self.assertRaisesRegex(ValueError, "stable X.Y.Z"):
                        self.discover(*value)
        self.assertEqual(self.requests, [])

    def test_stable_downturn_explicit_and_auto(self):
        with self.assertRaisesRegex(ValueError, "Downgrade"):
            self.discover("0.178.0")
        self.next_c = "0.178.0"
        with self.assertRaisesRegex(ValueError, "Downgrade"):
            self.discover()
        self.next_c = self.current_c
        self.feed = pin("1.5.0")
        with self.assertRaisesRegex(ValueError, "Downgrade"):
            self.discover()
        with self.assertRaisesRegex(ValueError, "Downgrade"):
            self.discover(google="1.5.1")

    def test_prerelease_metadata_and_draft_are_refused(self):
        for field in ("draft", "prerelease"):
            with self.subTest(field=field):
                self.flags = {"draft": False, "prerelease": False, field: True}
                with self.assertRaisesRegex(ValueError, "published stable"):
                    self.discover()
        self.flags = {"draft": False, "prerelease": True}
        with self.assertRaisesRegex(ValueError, "published stable"):
            self.discover("0.180.0")

    def test_google_equal_replacement_wrong_mirror_wrong_arch_or_unsigned(self):
        for g in (pin(self.current_g, "b"), pin(self.current_g, build="4321"),
                  {**self.current_pin, "url": "https://elsewhere.invalid/cli_windows_x64.exe"},
                  {**self.current_pin, "url": self.current_pin["url"].replace("x64", "arm64")},
                  {**self.current_pin, "sha512": "malformed"}, {**self.current_pin, "isStable": False}):
            with self.subTest(pin=g), self.assertRaises(ValueError):
                self.feed = g
                self.discover()
        self.feed = self.current_pin
        with self.assertRaisesRegex(ValueError, "official stable Windows feed"):
            self.discover(google="1.7.0")

    def test_repackaged_equal_codex_does_not_skip_detecting_digest_change(self):
        p = self.root / UP["CODEX_LOCK"]
        lock = json.loads(p.read_bytes())
        lock["archive_sha256"] = "d" * 64
        p.write_bytes(dumped(lock))
        with self.assertRaisesRegex(ValueError, "same-version"):
            self.discover()

    def test_receipt_does_not_need_previous_actions_history(self):
        plan = self.discover()
        self.assertNotIn("run_id", json.dumps(plan))
        self.assertNotIn("artifact", json.dumps(plan))
        self.assertEqual(plan["google"]["metadata"], UP["GOOGLE"])

    def test_fetch_checks_digest_and_never_loses_an_existing_file(self):
        class Response(io.BytesIO):
            status=200
        source=b"official fixture"*200
        target=self.root/"payload"
        fake=UP["fetch"].__globals__
        with patch.dict(fake,{"official_open":lambda *args: Response(source)}):
            with self.assertRaisesRegex(ValueError,"digest mismatch"):
                UP["fetch"]("https://does-not-execute.example",target,"f"*64,size=len(source))
            self.assertFalse(target.exists())
            target.write_bytes(b"my old data")
            with self.assertRaises(FileExistsError):
                UP["fetch"]("https://does-not-execute.example",target,"f"*64,size=len(source))
            self.assertEqual(target.read_bytes(),b"my old data")
            target.unlink()
            self.assertEqual(UP["fetch"]("https://does-not-execute.example",target,
                                         hashlib.sha256(source).hexdigest(),size=len(source)),len(source))
        self.assertEqual(target.read_bytes(),source)

    def test_duplicate_json_fields_refused(self):
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            UP["obj"](b'{"version":"0.1.0","version":"0.2.0"}')


class ArchiveAndLedger(unittest.TestCase):
    def make_checkout(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        git(root, "init", "-q")
        git(root, "config", "user.name", "Test")
        git(root, "config", "user.email", "test@invalid.example")
        return root

    def test_inventory_candidate_maps_actual_old_package_sources(self):
        root = self.make_checkout()
        exe = UP["GOOGLE_EXE"]
        new = b"new verified core"
        old_sha = "e" * 64
        oldptr = f"version https://git-lfs.github.com/spec/v1\noid sha256:{old_sha}\nsize 1234\n".encode()
        guide = UP["PACKAGE_README"]
        keep = "tool/node/node.exe"
        write(root, {exe:oldptr, guide:b"Old template", keep:b"tool bytes",
                     "ci/ai-release/inventory.sha256":b"locked\n"})
        git(root, "add", ".")
        git(root, "commit", "-qm", "base")
        base = git(root, "rev-parse", "HEAD")
        git(root, "checkout", "--detach", base)
        touched = UP["stage"](root, {"base": base}, {exe:new, guide:b"New template"})
        candidate = git(root, "rev-parse", "HEAD")
        self.assertEqual(touched, sorted((exe, guide)))
        self.assertEqual(PACK["candidate_baseline_inventory"](root,
                         {exe:digest(new), "README.md":digest(b"New template"), keep:digest(b"tool bytes")}, base, candidate),
                         {exe:{"size":1234,"sha256":old_sha}, "README.md":digest(b"Old template"), keep:digest(b"tool bytes")})
        # Same bytes + same authorized parent result in the same detached commit.
        git(root, "checkout", "--detach", base)
        UP["stage"](root, {"base":base}, {guide:b"New template", exe:new})
        self.assertEqual(git(root, "rev-parse", "HEAD"), candidate)
        git(root, "checkout", "--detach", base)
        UP["stage"](root, {"base":base}, {keep:b"changed shared tool", exe:new})
        with self.assertRaisesRegex(ValueError, "Unreviewed candidate runtime"):
            PACK["candidate_baseline_inventory"](root, {exe:digest(new),keep:digest(b"changed shared tool")},
                                                base, git(root,"rev-parse","HEAD"))
        git(root, "checkout", "--detach", base)
        UP["stage"](root, {"base":base}, {exe:new,"ci/ai-release/inventory.sha256":b"self-approved"})
        with self.assertRaisesRegex(ValueError, "cannot approve its own"):
            PACK["candidate_baseline_inventory"](root, {exe:digest(new)},base,git(root,"rev-parse","HEAD"))

    def test_receipt_requires_all_cases_and_no_claim_for_real_accounts(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root=Path(t.name)
        partial={"base":"b"*40, "candidate_commit":"a"*40, "archive_members":10,
                 "archive_members_sha256":"d"*64, "manual_not_tested":list(UP["SYNTHETIC"]),
                 "tests":dict.fromkeys(UP["TESTS"],"NOT_RUN")}
        write(root,{"result.json":dumped(partial)})
        with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(root/"summary")}):
            with self.assertRaisesRegex(ValueError,"matrix incomplete"):
                UP["finish"](root)
            for test in UP["TESTS"]:
                UP["mark"](root,test)
            with redirect_stdout(io.StringIO()):
                UP["finish"](root)
        self.assertEqual(len((root/"summary").read_text().split("NOT TESTED"))-1,5)

    def test_branch_checkout_cannot_be_promoted_by_candidate_staging(self):
        root=self.make_checkout()
        write(root,{"one": b"old"})
        git(root,"add",".")
        git(root,"commit","-qm","base")
        with self.assertRaisesRegex(ValueError,"detached checkout"):
            UP["stage"](root,{"base":git(root,"rev-parse","HEAD")},{"one":b"new"})
        self.assertEqual((root/"one").read_bytes(),b"old")


class RealSourceCompatibility(unittest.TestCase):
    def test_current_readme_recipe_with_official_shape_synthetic_upgrade(self):
        # Real current code/docs, inert bytes for synthetic future binaries and licences.
        # The old helper failed here on the archived README paragraph before updating any files.
        fx=FIX["RuntimeUpgradeOverlayTest"]()
        before=json.loads((ROOT/UP["CODEX_LOCK"]).read_bytes())
        old=before["version"]
        nums=list(UP["stable"](old))
        new=".".join(map(str,(nums[0],nums[1]+1,0)))
        tag="rust-v"+new
        common=fx.setUp.__func__.__globals__
        with patch.dict(common, {"OLD":old, "NEW":new, "TAG":tag,
                                 "RELEASE":"https://github.com/openai/codex/releases/tag/"+tag,
                                 "META":"https://api.github.com/repos/openai/codex/releases/tags/"+tag}):
            fx.setUp()
            self.addCleanup(fx.doCleanups)
            for rel in fx.upgrade.ALLOWED:
                if (ROOT/rel).is_file() and rel not in fx.upgrade.UPSTREAM:
                    write(fx.source,{rel:(ROOT/rel).read_bytes()})
            for rel in (UP["PACKAGE_README"],UP["GOOGLE_LOCK"],PACK["AGY_BACKUP"]):
                write(fx.source,{rel:(ROOT/rel).read_bytes()})
            # The fixture metadata is used by the real stable verifier; no network.
            with patch.object(fx.upgrade,"github_request",side_effect=lambda url:fx.responses[url].encode()):
                with redirect_stdout(io.StringIO()):
                    plan=fx.upgrade.official_plan(fx.source,common["RELEASE"])
                    outputs=fx.upgrade.compile_updates(fx.source,fx.archive,plan,changelog_date="2001-02-03")
            self.assertIn("2001-02-03".encode(), outputs["docs/development.md"])
        self.assertIn(("内置官方 **Codex "+new+"**").encode(),outputs["README.md"])
        self.assertEqual(outputs["docs/usage.md"].count(new.encode()), 1)
        self.assertNotIn(old.encode(), outputs["docs/usage.md"])
        # Exercise both independently verified overlays and their real packager lock.
        fake_google = bytearray(65536)
        fake_google[:2] = b"MZ"
        struct.pack_into("<I",fake_google,0x3c,0x80)
        fake_google[0x80:0x86] = bytes.fromhex("504500006486")
        google_old=json.loads((fx.source/UP["GOOGLE_LOCK"]).read_bytes())
        g=tuple(map(int,google_old["version"].split(".")))
        google_new=pin(f"{g[0]}.{g[1]+1}.0")
        google_new["sha512"]=hashlib.sha512(fake_google).hexdigest()
        plan2={"base":fx.base,"codex":plan,"google":{**google_new,"old_version":google_old["version"]}}
        temp=fx.root/"untrusted-candidate-downloads"
        temp.mkdir()
        downloads=[]
        def fetch_fixture(url,dest,digest,**kw):
            content=bytes(fake_google) if "storage.googleapis.com" in url else fx.archive.read_bytes()
            assert hashlib.new(kw.get("algorithm","sha256"),content).hexdigest()==digest
            dest.write_bytes(content)
            downloads.append(url)
            return len(content)
        with patch.dict(UP["make_updates"].__globals__,{"fetch":fetch_fixture}):
            with patch.object(fx.upgrade,"github_request",side_effect=lambda url:fx.responses[url].encode()):
                paired=UP["make_updates"](fx.source,temp,plan2,fx.upgrade)
                self.assertEqual(paired, UP["make_updates"](fx.source,temp,plan2,fx.upgrade))
        self.assertEqual(len(downloads),4)
        self.assertEqual(json.loads(paired[UP["GOOGLE_LOCK"]]),google_new)
        import ast
        def versions(raw):
            return ast.literal_eval(next(line for line in raw.decode().splitlines()
                                         if line.startswith("VERSIONS = ")).split(" = ")[1])
        backup=PACK["AGY_BACKUP"]
        self.assertEqual(versions(paired[backup]), versions((ROOT/backup).read_bytes()) | {google_new["version"]})
        self.assertIn(google_new["sha512"].encode(),paired[UP["PACKAGER"]])
        self.assertIn(new.encode(),paired[UP["PACKAGER"]])
        self.assertIn(google_new["version"].encode(),paired[UP["PACKAGE_README"]])
        self.assertEqual(list(temp.iterdir()),[])
        self.assertEqual(json.loads((fx.source/UP["GOOGLE_LOCK"]).read_bytes()),google_old)
        contracts=UP["env_proof"](fx.source,{"codex":plan},outputs,fx.upgrade)
        self.assertIn("env.ps1",contracts)
        with self.assertRaisesRegex(ValueError,"observed effect"):
            UP["env_proof"](fx.source,{"codex":plan},
                            {**outputs,"env.ps1":outputs["env.ps1"]+b"\n$env:NEW_SETTING='x'\n"},fx.upgrade)


if __name__ == "__main__":
    unittest.main()
