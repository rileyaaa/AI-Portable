"""Only offline fixtures: no GitHub visits, pushes or real core binaries."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("promotion", HERE / "core-promotion.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class PromotionTests(unittest.TestCase):
    def test_patch_is_sources_and_exact_pointer_index(self):
        f = HERE / "core-promotion.patch"
        self.assertEqual(p.digest(f), p.PATCH_HASH)
        out = subprocess.check_output(["git", "apply", "--numstat", "-z", str(f)])
        self.assertEqual({r.split(b"\t", 2)[2].decode("utf-8") for r in out.rstrip(b"\0").split(b"\0")},
                         p.PRODUCT)
        self.assertFalse(p.PRODUCT & p.PREP)
        for rel, (_, size, oid) in p.PAYLOADS.items():
            block = next(x for x in f.read_bytes().split(b"diff --git ") if
                         x.startswith(f"a/{rel} b/{rel}\n".encode("ascii")))
            self.assertIn(f"+oid sha256:{oid}\n+size {size}\n".encode("ascii"), block)

    def test_extract_exact_regular_member_not_any_archive_path(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            arc, out = root / "codex.tar.gz", root / "out"
            out.mkdir()
            payload = b"fixture only"
            row = ("bin/core.exe", len(payload), hashlib.sha256(payload).hexdigest())
            with tarfile.open(arc, "w:gz") as archive:
                for rel, data in (("outer/bin/core.exe", payload), ("../not-extracted", b"other")):
                    item = tarfile.TarInfo(rel)
                    item.size = len(data)
                    archive.addfile(item, io.BytesIO(data))
            p.extract_codex(arc, out, {"core.exe": row})
            self.assertEqual((out / "core.exe").read_bytes(), payload)
            self.assertEqual(list(out.iterdir()), [out / "core.exe"])

    def test_wrong_member_hash_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            arc = root / "codex.tar.gz"
            with tarfile.open(arc, "w:gz") as archive:
                item = tarfile.TarInfo("bin/core.exe")
                item.size = 1
                archive.addfile(item, io.BytesIO(b"x"))
            with self.assertRaisesRegex(RuntimeError, "hash mismatch"):
                p.extract_codex(arc, root, {"core.exe": ("bin/core.exe", 1, "0" * 64)})

    def simulate(self, d, scenario=None):
        root = Path(d)
        archive = root / "test.zip"
        archive.write_bytes(b"fixture")
        sha, candidate = "a" * 40, "b" * 40
        (root / "verified.json").write_text(json.dumps(
            {"source": candidate, "zip": p.digest(archive), "archive": str(archive)}), encoding="utf-8")
        payload = (None, 7, hashlib.sha256(b"payload").hexdigest())
        calls = []

        def fake_git(*args, env=None):
            if args[:2] == ("diff", "--name-only"):
                return ("\0".join(p.PRODUCT | ({p.WORKFLOW} if scenario == "workflow change" else set()))
                        + "\0").encode("utf-8")
            if args[:2] == ("status", "--porcelain"):
                return b""
            if args[:2] == ("lfs", "fsck"):
                calls.append("fsck")
            elif args[:2] == ("lfs", "push"):
                calls.append("LFS mock store")
                if scenario == "upload failure":
                    raise RuntimeError("test LFS store failed")
            elif args[0] == "-c" and args[2:4] == ("lfs", "fetch"):
                calls.append("LFS mock independent readback")
                if scenario != "missing readback":
                    obj = root / "remote-lfs" / "objects" / payload[2][:2] / payload[2][2:4] / payload[2]
                    obj.parent.mkdir(parents=True)
                    obj.write_bytes(b"payload" if scenario != "bad checksum" else b"hayload")
            elif args[:2] == ("push", "origin"):
                calls.append("main mock advance")
                self.assertEqual(args[2], f"{candidate}:refs/heads/main")
            else:
                self.fail(f"unexpected git operation {args}")
            return b""

        def owner(wanted, env):
            self.assertEqual(wanted, sha)
            calls.append("live owner/main guard")
            if scenario == "main advance" and calls.count("live owner/main guard") == 2:
                raise RuntimeError("Concurrent main change")

        with (patch.object(p, "checkout_sha", side_effect=lambda ref="HEAD": sha if ref == "HEAD^" else candidate),
              patch.object(p, "check_index"), patch.object(p, "confirm_owner", side_effect=owner),
              patch.object(p, "owner_api", return_value={"object": {"sha": candidate}}),
              patch.object(p, "git", side_effect=fake_git),
              patch.object(p, "PAYLOADS", {p.AGY: payload})):
            if scenario is None:
                self.assertEqual(p.store_and_promote(sha, root, {}), (candidate, p.digest(archive)))
            else:
                with self.assertRaises(RuntimeError):
                    p.store_and_promote(sha, root, {})
        return calls

    def test_complete_payloads_read_back_before_single_normal_push(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.simulate(d), ["live owner/main guard", "fsck", "LFS mock store",
                             "LFS mock independent readback", "live owner/main guard", "main mock advance"])

    def test_early_abort_never_advances_main(self):
        for scenario in ("upload failure", "missing readback", "bad checksum", "main advance", "workflow change"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as d:
                calls = self.simulate(d, scenario)
                self.assertNotIn("main mock advance", calls)
                if scenario == "workflow change":
                    self.assertEqual(calls, [])

    def test_private_owner_and_exact_main_must_still_match(self):
        owner = {"id": p.OWNER_ID, "type": "User"}
        repo = {"private": True, "visibility": "private", "id": p.REPO_ID, "owner": owner,
                "full_name": p.REPO, "default_branch": "main", "archived": False, "fork": False}
        good = {"": repo, "/collaborators?affiliation=all&per_page=100": [],
                "/collaborators/rileyaaa/permission": {"permission": "admin"},
                "/git/ref/heads/main": {"object": {"sha": p.BASE}}}
        with patch.object(p, "owner_api", side_effect=lambda key, _: good[key]):
            p.confirm_owner(p.BASE, {})
            good["/collaborators?affiliation=all&per_page=100"] = [{"id": 0, "login": "someone"}]
            with self.assertRaisesRegex(RuntimeError, "sole"):
                p.confirm_owner(p.BASE, {})
            good["/collaborators?affiliation=all&per_page=100"] = []
            repo["private"] = False
            with self.assertRaisesRegex(RuntimeError, "private"):
                p.confirm_owner(p.BASE, {})


if __name__ == "__main__":
    unittest.main()
