"""Offline RC notes and publication checks. No external connections."""
import base64
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
R = runpy.run_path(str(ROOT / "ci/ai-upgrade/release.py"))
owner = R["owner"]
TAG = "v0.180.0-portable.3-rc.1"
NEXT = "v0.180.0-portable.3-rc.99"
HISTORY = [dict(tag_name=TAG, published_at="2026-01-01", draft=False),
           dict(tag_name=NEXT, published_at="2026-02-01", draft=True),
           dict(tag_name="other", published_at="2026-03-01", draft=False)]


def receipt(c="0.180.0", g="1.6.4"):
    return {"sources": {"codex": dict(version=c, old_version=c), "google": dict(version=g, old_version=g)}}


def previous(path):
    assert path.endswith("?ref=" + TAG)
    v = "0.180.0" if "/codex/" in path else "1.6.4"
    return dict(type="file", encoding="base64",
                content=base64.b64encode(json.dumps(dict(version=v)).encode()).decode())


class Notes(unittest.TestCase):
    def test_curated_only_for_exact_version(self):
        with patch.object(owner, "request", side_effect=AssertionError):
            text = R["changes"](TAG, receipt(), [])
            self.assertIn("从 1.6.3 升到 1.6.4", text)
            self.assertIn("从旧版迁移", text)
            self.assertNotIn("<!--", text)
            with self.assertRaises(ValueError):
                R["changes"](TAG, receipt(g="1.6.5"), [])
            with self.assertRaises(ValueError):
                R["changes"]("../invalid", receipt(), [])

    def test_empty_release_history_on_new_core(self):
        notes = R["changes"]("v0.181.0-portable.3-rc.1", receipt("0.181.0"), [])
        self.assertIn("config/api.env", notes)
        self.assertNotIn("0.180.0", notes)

    def test_rc2_supplement_preserves_actual_versions(self):
        with patch.object(owner, "request", side_effect=previous):
            for g, phrase in (("1.6.4","均未变化"), ("1.6.5","从 1.6.4 更新至 1.6.5")):
                body = R["changes"]("v0.180.0-portable.3-rc.2", receipt(g=g), HISTORY)
                self.assertIn(phrase, body)
                self.assertIn("config/api.env", body)
                self.assertNotIn("<!--", body)

    def test_revalidation_compares_with_previous_release_not_draft_or_receipt(self):
        with patch.object(owner, "request", side_effect=previous):
            for c, g in (("0.180.0", "1.6.5"), ("0.181.0", "1.6.4"), ("0.181.0", "1.6.5"),
                         ("0.180.0", "1.6.4")):
                text = R["changes"](f"v{c}-portable.3-rc.99", receipt(c, g), HISTORY)
                self.assertEqual("Codex 从" in text, c != "0.180.0")
                self.assertEqual("Google Antigravity CLI 从" in text, g != "1.6.4")
                self.assertEqual("均未变化" in text, (c, g) == ("0.180.0", "1.6.4"))
                self.assertNotIn("从旧版迁移", text)

    def test_unavailable_or_mismatched_history_does_not_invent_a_diff(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        data = receipt(g="1.6.5")
        with patch.object(owner, "request", side_effect=OSError("synthetic")):
            self.assertNotIn("更新至", R["changes"](NEXT, data, HISTORY))
        data["sources"]["google"]["old_version"] = "1.6.4"
        with patch.object(owner, "request", return_value={"type": "dir"}):
            text = R["changes"](NEXT, data, HISTORY)
            self.assertIn("本次入库", text)
            self.assertIn("1.6.4 更新至 1.6.5", text)
            self.assertNotIn("相比", text)

    def test_duplicate_draft_on_page_two_stops_before_upload(self):
        with patch.object(owner, "request", side_effect=[[dict(tag_name="old", name="old")]*100,
                          [dict(tag_name=owner.TAG, name="draft")]]) as api:
            with self.assertRaisesRegex(ValueError, "Previous release"):
                owner.fresh()
            self.assertEqual(api.call_args.args, ("/releases?per_page=100&page=2",))

    def test_verified_summary_and_post_publish_readback(self):
        sha = "a"*40
        meta = dict(archive="example.zip", codex_version="0.180.0", antigravity=dict(version="1.6.4"),
                    browser_version="158.0.8127.88", file_count=8732)
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary"
            files = {n: Path(tmp) / n for n in (meta["archive"], owner.MANIFEST, owner.SUMS)}
            for path in files.values():
                path.write_bytes(b"test")
            hashes = {n: owner.digest(p) for n,p in files.items()}

            def api(path, *, method="GET", body=None, upload=None, absent=False):
                if path == "/releases" and method == "POST":
                    state.update(body, id=1, assets=[], html_url="https://example.invalid/rc")
                    return state
                if upload:
                    name = path.split("=")[1]
                    item = dict(name=name, state="uploaded", size=4, digest="sha256:" + hashes[name])
                    state["assets"].append(item)
                    return item
                if path == "/releases/1":
                    if method == "PATCH":
                        state.update(body)
                        if tamper:
                            state["body"] = "unexpected"
                    return state
                if path == "/releases/tags/" + TAG:
                    return state
                self.assertEqual(path, "/git/ref/tags/" + TAG)
                return None if absent else {"object": {"type": "commit", "sha": sha}}

            with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), GITHUB_RUN_ID="1",
                            RELEASE_VISIBILITY="private"), patch.object(owner, "TAG", TAG), \
                    redirect_stdout(io.StringIO()), patch.object(owner, "guard"), patch.object(owner, "fresh", return_value=[]), \
                    patch.object(owner, "readback"), patch.object(owner, "request", side_effect=api):
                for tamper in (False, True):
                    state = {}
                    if tamper:
                        with self.assertRaisesRegex(ValueError, "Published notes changed"):
                            R["publish"](sha, files, hashes, meta, receipt())
                        self.assertFalse(summary.exists())
                    else:
                        R["publish"](sha, files, hashes, meta, receipt())
                        text = summary.read_text(encoding="utf-8")
                        for value in (sha, TAG, hashes["example.zip"], "从旧版迁移"):
                            self.assertIn(value, text)
                        self.assertTrue(state["prerelease"])
                        self.assertEqual(state["make_latest"], "false")
                        summary.unlink()


if __name__ == "__main__":
    unittest.main()
