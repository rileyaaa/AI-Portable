"""Offline-only controls: private owner, explicit rights, complete ZIP, immutable prerelease."""
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).absolute().parents[1]


def source(file):
    spec = importlib.util.spec_from_file_location("tested", ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pkg = source("tool/package-release.py")
ctl = source(".github/maintenance/owner-preview.py")
SHA = "a" * 40


class OwnerTest(unittest.TestCase):
    def test_only_reviewed_home_sources(self):
        dirty = {"home/rules/default.rules", "home/.agents/plugins/marketplace.json",
                 "home/plugins/cache/old/SKILL.md", "home/skills/.system/other/SKILL.md",
                 "home/skills/docx/scripts/helper.py", "home/skills/user/SKILL.md", pkg.OWNER_TMP}
        names = pkg.OWNER_PROJECT | dirty | pkg.AI_REQUIRED | {pkg.VENDOR_LOCK}
        source = names | set(pkg.OWNER_MAP.values())
        out = set(pkg.owner_inputs(ROOT, source, names))
        self.assertFalse(out & dirty)
        self.assertEqual(len([n for n in out if n.startswith("home/skills/") and n.endswith("/SKILL.md")]), 10)
        self.assertTrue((pkg.AI_REQUIRED | {pkg.VENDOR_LOCK}) <= out)
        for missing in pkg.OWNER_PROJECT | set(pkg.OWNER_MAP.values()):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                pkg.owner_inputs(ROOT, source - {missing}, names - {missing})
        with self.assertRaises(ValueError):
            pkg.owner_inputs(ROOT, source, names | {"SKILLS.md"})

    def test_immutable_input_set(self):
        records = {name: {"size": 0, "sha256": "a" * 64}
                   for name in pkg.OWNER_PROJECT | pkg.OWNER_MAP.keys() | {pkg.VENDOR_LOCK}}
        token = pkg.owner_inventory(records)
        self.assertEqual(pkg.owner_inventory(dict(reversed(list(records.items())))), token)
        self.assertNotEqual(pkg.owner_inventory({**records, "tool/runtime.exe": {}}), token)
        for added in ("home/skills/other/SKILL.md", "Home/rules/personal.rules", pkg.OWNER_TMP, "foo.lock"):
            with self.assertRaises(ValueError):
                pkg.owner_inventory({**records, added: {}})
        with self.assertRaises(ValueError):
            pkg.owner_inventory({**records, pkg.VENDOR_LOCK: {"size": 23}})
        with self.assertRaises(ValueError):
            pkg.verify_owner(ROOT, records)

    def test_dispatch_only(self):
        env = dict(GITHUB_SHA=SHA, GITHUB_REPOSITORY=ctl.REPO, GITHUB_EVENT_NAME="workflow_dispatch",
                   GITHUB_REPOSITORY_ID=str(ctl.REPO_ID), GITHUB_REF="refs/heads/main",
                   GITHUB_ACTOR=ctl.OWNER, GITHUB_TRIGGERING_ACTOR=ctl.OWNER, GITHUB_ACTOR_ID=str(ctl.OWNER_ID),
                   GITHUB_RUN_ID="200", VERIFIED_RUN="200", RECEIPT_DIGEST="a" * 64, OWNER_CONFIRM="true")
        self.assertEqual(ctl.context(env), SHA)
        for key in env:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ctl.context({**env, key: "wrong"})

    def test_only_owner_can_read(self):
        fixture = {"": {"id": ctl.REPO_ID, "full_name": ctl.REPO, "private": True, "visibility": "private",
                        "default_branch": "main", "archived": False, "fork": False,
                        "owner": {"type": "User", "id": ctl.OWNER_ID}},
                   "/git/ref/heads/main": {"object": {"sha": SHA}},
                   "/collaborators?affiliation=all&per_page=100": [{"id": ctl.OWNER_ID, "login": ctl.OWNER}],
                   "/collaborators/rileyaaa/permission": {"permission": "admin"}}
        with patch.object(ctl, "request", side_effect=fixture.__getitem__):
            ctl.guard(SHA)
            for key, value in (("", {**fixture[""], "private": False}),
                               ("", {**fixture[""], "id": 0}),
                               ("/git/ref/heads/main", {"object": {"sha": "b" * 40}}),
                               ("/collaborators?affiliation=all&per_page=100", [{"id": 1, "login": "other"}]),
                               ("/collaborators/rileyaaa/permission", {"permission": "write"})):
                with self.subTest(key=key), patch.dict(fixture, {key: value}), self.assertRaises(ValueError):
                    ctl.guard(SHA)

    def test_existing_releases_untouched(self):
        for old in ([{"tag_name": ctl.TAG, "name": "draft"}], [{"tag_name": "older", "name": ctl.LABEL}]):
            with patch.object(ctl, "request", return_value=old) as api, self.assertRaises(ValueError):
                ctl.fresh()
            api.assert_called_once_with("/releases?per_page=100")
        for taken in ([[], {"object": {}}], [[], None, {"id": 123}]):
            with patch.object(ctl, "request", side_effect=taken), self.assertRaises(ValueError):
                ctl.fresh()
        with patch.object(ctl, "request", side_effect=[[], None, None]):
            ctl.fresh()

    def test_staged_preview_and_readback_before_visibility(self):
        with tempfile.TemporaryDirectory() as directory:
            files = {name: Path(directory) / name for name in (ctl.ZIP, ctl.MANIFEST, ctl.SUMS)}
            for name, file in files.items():
                file.write_bytes(name.encode("ascii"))
            hashes = {name: ctl.digest(file) for name, file in files.items()}

            def simulate(failed=False):
                draft, sent, read = {}, [], []

                def request(path, *, method="GET", body=None, upload=None, absent=False):
                    if method == "POST" and path == "/releases":
                        self.assertTrue(body["draft"] and body["prerelease"])
                        self.assertEqual(body["make_latest"], "false")
                        self.assertIn(hashes[ctl.ZIP], body["body"])
                        self.assertNotIn("@RUN@", body["body"])
                        draft.update(body, id=23, assets=sent)
                        return draft
                    if method == "POST" and upload:
                        name = Path(upload.name).name
                        self.assertEqual(path, "/releases/23/assets?name=" + name)
                        item = {"name": name, "size": files[name].stat().st_size, "state": "uploaded",
                                "digest": "sha256:" + hashes[name], "id": len(sent) + 4}
                        sent.append(item)
                        return item
                    if method == "PATCH":
                        self.assertEqual(read, list(files))
                        self.assertEqual(path, "/releases/23")
                        self.assertEqual(body, dict(draft=False, prerelease=True, make_latest="false"))
                        draft.update(body)
                        return draft
                    if path == "/git/ref/tags/" + ctl.TAG:
                        return None if absent else {"object": {"sha": SHA, "type": "commit"}}
                    if path == "/releases/latest":
                        return {"id": 22}
                    self.assertIn(path, ["/releases/23", "/releases/tags/" + ctl.TAG])
                    return draft

                def compare(item, digest):
                    if failed:
                        raise ValueError("bad download")
                    self.assertEqual(digest, hashes[item["name"]])
                    read.append(item["name"])

                with patch.object(ctl, "request", side_effect=request), patch.object(ctl, "guard"), \
                        patch.object(ctl, "fresh"), patch.object(ctl, "readback", side_effect=compare), \
                        patch("sys.stdout", new=io.StringIO()):
                    if failed:
                        with self.assertRaisesRegex(ValueError, "bad download"):
                            ctl.publish(SHA, "200", files, hashes)
                        self.assertTrue(draft["draft"])
                    else:
                        ctl.publish(SHA, "200", files, hashes)
                        self.assertFalse(draft["draft"])
                self.assertTrue(draft["prerelease"])
            simulate(True)
            simulate(False)


    def test_r2_owner_revision_and_legacy_receipt_line_are_separate(self):
        self.assertEqual(set(pkg.OWNER_TAGS), {"r1", "r2"})
        self.assertEqual(pkg.OWNER_TAGS["r1"], "v0.177.3-portable.1-rc.1")
        self.assertEqual(pkg.OWNER_TAGS["r2"], f"v{pkg.AI_CODEX_VERSION}-portable.2-rc.1")
        self.assertEqual(ctl.REVISION, "r2")
        # Main may advance the next package before the owner approves a new release route.
        # A controller pinned to a historical RC must reject the new candidate by identity.
        self.assertEqual(ctl.ZIP, f"AI-Portable-{ctl.TAG}-windows-x64.zip")
        if ctl.TAG != pkg.OWNER_TAGS[ctl.REVISION]:
            self.assertEqual(ctl.TAG, "v0.177.3-portable.2-rc.1")
            self.assertEqual(pkg.OWNER_TAGS[ctl.REVISION], "v0.179.0-portable.2-rc.1")
            self.assertNotEqual(ctl.ZIP, f"AI-Portable-{pkg.OWNER_TAGS[ctl.REVISION]}-windows-x64.zip")
        class StopAfterInputs(Exception):
            pass

        for revision in ("r1", "r2"):
            with self.subTest(revision=revision), \
                 patch.object(pkg, "clean_checkout", return_value=(SHA, 0, [])), \
                 patch.object(pkg, "release_inputs", side_effect=StopAfterInputs) as inputs:
                with self.assertRaises(StopAfterInputs):
                    pkg.build_release(ROOT, revision, ai_development=True, owner_only=True)
                inputs.assert_called_once_with(ROOT, [], "r1", True)
        with patch.object(pkg, "clean_checkout", return_value=(SHA, 0, [])), \
             patch.object(pkg, "release_inputs") as inputs:
            with self.assertRaises(ValueError):
                pkg.build_release(ROOT, "r3", ai_development=True, owner_only=True)
            inputs.assert_not_called()

    def test_manual_workflow_has_no_binary_artifacts(self):
        path = ROOT / ".github/workflows"
        raw = (path / "owner-preview.yml").read_text(encoding="utf-8")
        wf = yaml.load(raw, Loader=yaml.BaseLoader)
        self.assertEqual(list(wf["on"]), ["workflow_dispatch"])
        self.assertEqual(wf["on"]["workflow_dispatch"]["inputs"]["authorized"]["default"], "false")
        self.assertEqual(wf["permissions"], {})
        self.assertEqual(wf["jobs"]["preflight"]["permissions"], {"contents": "read"})
        self.assertEqual(wf["jobs"]["preflight"]["uses"], "./.github/workflows/ai-windows.yml")
        self.assertEqual(wf["jobs"]["preflight"]["with"], {"owner_release_revision": ctl.REVISION})
        publish_build = next(s["run"] for s in wf["jobs"]["publish"]["steps"] if s.get("id") == "build")
        self.assertIn("--version r2 --owner-only", publish_build)
        self.assertEqual(wf["jobs"]["publish"]["permissions"], {"contents": "write"})
        self.assertEqual(wf["jobs"]["publish"]["needs"], "preflight")
        for job in wf["jobs"].values():
            for condition in ("inputs.authorized", "github.event.repository.private", "github.triggering_actor",
                              "github.actor", "refs/heads/main", str(ctl.REPO_ID), ctl.REPO):
                self.assertIn(condition, job["if"])
        self.assertNotIn("upload-artifact", raw)
        self.assertNotIn("secrets.", raw)
        source = yaml.load((path / "ai-windows.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.assertIn("workflow_call", source["on"])
        self.assertEqual(source["on"]["workflow_call"]["inputs"]["owner_release_revision"]["default"], "r1")
        manual = source["on"]["workflow_dispatch"]["inputs"]["owner_release_revision"]
        self.assertEqual((manual["type"], manual["default"], manual["options"]), ("choice", "r1", ["r1", "r2"]))
        self.assertEqual(set(source["jobs"]), {"windows", "windows-public"})
        for job in source["jobs"].values():
            self.assertNotIn("uses", job)
            self.assertNotIn("write", job.get("permissions", {}).values())
        windows = source["jobs"]["windows"]
        self.assertIn("github.event.repository.private == true", windows["if"])
        self.assertIn("github.ref == 'refs/heads/main'", windows["if"])
        reader = next(x for x in windows["steps"] if x.get("run") == "python -X utf8 ci/ai-windows/readback.py")
        self.assertEqual(reader["env"]["OWNER_RELEASE_REVISION"], "${{ steps.build.outputs.revision }}")
        tester = next(s for s in source["jobs"]["windows"]["steps"] if s.get("id") == "build")
        self.assertIn("$env:OWNER_RELEASE_REVISION", tester["run"])
        self.assertIn("'r1', 'r2'", tester["run"])
        self.assertEqual(source["permissions"], {"contents": "read"})
        paths = [x["with"]["path"] for x in source["jobs"]["windows"]["steps"] if x.get("id") == "upload"]
        self.assertEqual(len(paths), 1)
        self.assertEqual([x.rsplit("/", 1)[-1] for x in paths[0].splitlines()], [ctl.MANIFEST, ctl.SUMS])


if __name__ == "__main__":
    unittest.main()
