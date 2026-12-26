"""Offline-only controls: private owner, explicit rights, complete ZIP, immutable prerelease."""
import hashlib
import importlib.util
import io
import json
import os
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
    def test_factory_paths_never_read_live_files(self):
        for name, src in pkg.FACTORY.items():
            with self.assertRaises(ValueError):
                pkg.package_file(ROOT, name)
            pkg.reject_development_archive_member(name)
            self.assertTrue(pkg.package_file(ROOT, src).is_file())
        for name in ["config/API.ENV", "login_json/me.json", "data/codex/auth/auth-browser.json",
                     "data/antigravity/auth/auth-google-antigravity.dat"]:
            with self.assertRaises(ValueError):
                pkg.reject_development_archive_member(name)
        template = (ROOT / pkg.FACTORY["config/api.env"]).read_text(encoding="utf8")
        self.assertEqual([s.strip() for s in template.splitlines() if s.strip() and not s.startswith("#")],
                         ["base_url =", "api_key =", "model ="])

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
                   GITHUB_RUN_ID="200", RECEIPT_DIGEST="a" * 64, OWNER_CONFIRM="true", REQUESTED_TAG=ctl.TAG)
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
            with self.assertRaises(ValueError):
                ctl.guard(SHA, visibility="public")
            with patch.dict(fixture, {"": {**fixture[""], "private": False, "visibility": "public"}}):
                ctl.guard(SHA, visibility="public")
                with self.assertRaises(ValueError):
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

    def test_release_error_only_discloses_a_recognized_class_and_request_id(self):
        from unittest.mock import Mock

        def response(message, request_id):
            reply = Mock(status=403)
            reply.read.return_value = json.dumps({"message": message, "token": "hidden-marker"}).encode()
            reply.getheader.return_value = request_id
            return reply

        for message, request_id, suffix in (
            ("Resource not accessible by integration secret-in-body", "B578:AB12:CD9F",
             " (Resource not accessible by integration) [request B578:AB12:CD9F]"),
            ("secret-in-body", "unexpected secret-in-header", ""),
        ):
            conn = Mock()
            conn.getresponse.return_value = response(message, request_id)
            with self.subTest(message=message), patch.object(ctl.http.client, "HTTPSConnection", return_value=conn), \
                    patch.dict(os.environ, {"GH_TOKEN": "synthetic-only"}):
                with self.assertRaises(ValueError) as caught:
                    ctl.request("/releases", method="POST", body={"synthetic": True})
                self.assertEqual(str(caught.exception), "GitHub POST /releases: HTTP 403" + suffix)
                conn.close.assert_called_once()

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
                        self.assertEqual(body["target_commitish"], SHA)
                        self.assertNotEqual(body["target_commitish"], ctl.SOURCE)
                        self.assertIn(hashes[ctl.ZIP], body["body"])
                        self.assertIn(ctl.SOURCE, body["body"])
                        self.assertIn(SHA, body["body"])
                        self.assertNotIn("@RUN@", body["body"])
                        self.assertNotIn("@TAG_SHA@", body["body"])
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

                with patch.object(ctl, "request", side_effect=request), patch.object(ctl, "guard") as guard, \
                        patch.object(ctl, "fresh"), patch.object(ctl, "verified_windows_run"), \
                        patch.object(ctl, "verify_control_source") as compare_source, \
                        patch.object(ctl, "readback", side_effect=compare), \
                        patch("sys.stdout", new=io.StringIO()):
                    if failed:
                        with self.assertRaisesRegex(ValueError, "bad download"):
                            ctl.publish(SHA, "200", files, hashes)
                        self.assertTrue(draft["draft"])
                    else:
                        ctl.publish(SHA, "200", files, hashes)
                        self.assertFalse(draft["draft"])
                    compare_source.assert_called_once_with(SHA)
                    self.assertTrue(all(call.args == (SHA,) for call in guard.call_args_list))
                self.assertTrue(draft["prerelease"])
            simulate(True)
            simulate(False)


    def test_r2_owner_revision_and_legacy_receipt_line_are_separate(self):
        self.assertEqual(set(pkg.OWNER_TAGS), {"r1", "r2", "r3"})
        self.assertEqual(pkg.OWNER_TAGS["r1"], "v0.177.3-portable.1-rc.1")
        self.assertEqual(pkg.OWNER_TAGS["r3"].split("-")[0], "v" + pkg.AI_CODEX_VERSION)
        self.assertRegex(pkg.OWNER_TAGS["r2"], r"^v\d+\.\d+\.\d+-portable\.2-rc\.[1-9]\d*$")
        self.assertEqual(ctl.REVISION, "r2")
        self.assertEqual(ctl.TAG, "v0.179.0-portable.2-rc.1")
        self.assertEqual(ctl.ZIP, "AI-Portable-v0.179.0-portable.2-rc.1-windows-x64.zip")
        class StopAfterInputs(Exception):
            pass

        for revision in ("r1", "r2", "r3"):
            with self.subTest(revision=revision), \
                 patch.object(pkg, "clean_checkout", return_value=(SHA, 0, [])), \
                 patch.object(pkg, "release_inputs", side_effect=StopAfterInputs) as inputs:
                with self.assertRaises(StopAfterInputs):
                    pkg.build_release(ROOT, revision, ai_development=True, owner_only=True)
                inputs.assert_called_once_with(ROOT, [], "r1", True)
        with patch.object(pkg, "clean_checkout", return_value=(SHA, 0, [])), \
             patch.object(pkg, "release_inputs") as inputs:
            with self.assertRaises(ValueError):
                pkg.build_release(ROOT, "r4", ai_development=True, owner_only=True)
            inputs.assert_not_called()

    def test_manual_workflow_has_no_binary_artifacts(self):
        path = ROOT / ".github/workflows"
        raw = (path / "owner-preview.yml").read_text(encoding="utf-8")
        wf = yaml.load(raw, Loader=yaml.BaseLoader)
        self.assertEqual(set(wf["on"]), {"workflow_dispatch", "workflow_call"})
        self.assertEqual(wf["on"]["workflow_dispatch"]["inputs"]["authorized"]["default"], "false")
        self.assertEqual(wf["permissions"], {})
        self.assertEqual(set(wf["jobs"]), {"publish"})
        pub = wf["jobs"]["publish"]
        self.assertIn("inputs.authorized && inputs.release_tag != ''", pub["if"])
        self.assertIn("github.event.inputs.profile == 'release' && inputs.source != ''", pub["if"])
        self.assertEqual(wf["on"]["workflow_call"]["inputs"]["source"], {"type":"string","required":"true"})
        self.assertIn("github.actor_id == '" + str(ctl.OWNER_ID) + "'", pub["if"])
        self.assertEqual(wf["on"]["workflow_dispatch"]["inputs"]["release_tag"]["type"], "string")
        self.assertEqual(pub["steps"][-1]["env"]["BUILD_FOLDER"], "${{ steps.build.outputs.folder }}")
        self.assertEqual(pub["steps"][-1]["env"]["SUMS_DIGEST"], "${{ steps.build.outputs.digest }}")
        checkouts = [step for step in pub["steps"] if "uses" in step]
        self.assertEqual(len(checkouts), 1)
        self.assertTrue(checkouts[0]["uses"].startswith("actions/checkout@"))
        checkout = checkouts[0]["with"]
        self.assertEqual(checkout["ref"], "${{ inputs.source || github.sha }}")
        self.assertEqual(checkout["lfs"], "true")
        self.assertEqual(checkout["persist-credentials"], "false")
        self.assertEqual(checkout["fetch-depth"], "2")
        self.assertIn("ci/ai-upgrade/release.py publish", pub["steps"][-1]["run"])
        build = next(s for s in pub["steps"] if s.get("id") == "build")
        self.assertIn("ci/ai-upgrade/release.py build", build["run"])
        self.assertNotIn("GH_TOKEN", str(pub["steps"][:-1]))
        self.assertEqual(pub["permissions"], {"contents": "write", "actions": "read"})
        for job in wf["jobs"].values():
            for condition in ("inputs.authorized", "github.event.repository.private", "github.triggering_actor",
                              "github.actor", "refs/heads/main", str(ctl.REPO_ID), ctl.REPO):
                self.assertIn(condition, job["if"])
        self.assertNotIn("upload-artifact", raw)
        self.assertNotIn("secrets.", raw)
        verify = yaml.load((path / "r3-windows.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(verify["permissions"], {"contents":"read"})
        self.assertEqual(set(verify["on"]), {"workflow_dispatch"})
        for name in ("owner-preview", "core-upgrade"):
            cfg = yaml.load((path / (name + ".yml")).read_text(), Loader=yaml.BaseLoader)
            flag = cfg["on"]["workflow_dispatch"]["inputs"]["public_release"]
            self.assertEqual((flag["type"], flag["default"]), ("boolean", "false"))
            job = cfg["jobs"]["publish" if name == "owner-preview" else "promote"]
            self.assertIn("github.event.repository.visibility == 'public' && inputs.public_release", job["if"])
        self.assertEqual(cfg["jobs"]["release"]["with"]["public_release"], "${{ inputs.public_release }}")

    def test_public_release_opt_in(self):
        release = source("ci/ai-upgrade/release.py")
        self.assertEqual(release.release_visibility({"RELEASE_VISIBILITY": "private"}), "private")
        for visibility in ("public", "internal", ""):
            with self.assertRaises(ValueError):
                release.release_visibility({"RELEASE_VISIBILITY": visibility, "PUBLIC_RELEASE": "false"})
        self.assertEqual(release.release_visibility({"RELEASE_VISIBILITY": "public", "PUBLIC_RELEASE": "true"}), "public")

    def test_prior_windows_identity_cannot_be_replaced_by_a_different_success(self):
        result = {"id": ctl.WINDOWS_RUN, "workflow_id": ctl.WINDOWS_WORKFLOW, "head_sha": ctl.WINDOWS_CONTROL,
                  "head_branch": "main", "event": "push", "status": "completed", "run_attempt": 1,
                  "path": ctl.WINDOWS_WORKFLOW_PATH, "conclusion": "success",
                  "actor": {"id": ctl.OWNER_ID, "login": ctl.OWNER},
                  "triggering_actor": {"id": ctl.OWNER_ID},
                  "repository": {"id": ctl.REPO_ID, "private": True},
                  "head_repository": {"id": ctl.REPO_ID, "private": True}}
        job = {"id": ctl.WINDOWS_JOB, "run_id": ctl.WINDOWS_RUN, "status": "completed", "conclusion": "success",
               "steps": [{"name": n, "conclusion": "success"} for n in ctl.WINDOWS_STEPS]}
        with patch.object(ctl, "request", side_effect=[result, {"total_count": 1, "jobs": [job]}]) as request:
            ctl.verified_windows_run()
            self.assertEqual([c.args[0] for c in request.call_args_list],
                             [f"/actions/runs/{ctl.WINDOWS_RUN}",
                              f"/actions/runs/{ctl.WINDOWS_RUN}/jobs?filter=latest&per_page=100"])
        for key, value in (("head_sha", SHA), ("conclusion", "failure"), ("run_attempt", 2),
                           ("repository", {"id": ctl.REPO_ID, "private": False}),
                           ("triggering_actor", {"id": 1}), ("id", 12)):
            with self.subTest(key=key), patch.object(ctl, "request", return_value={**result, key: value}):
                with self.assertRaisesRegex(ValueError, "Windows receipt"):
                    ctl.verified_windows_run()
        for bad in ({"total_count": 2, "jobs": [job]},
                    {"total_count": 1, "jobs": [{**job, "id": 0}]},
                    {"total_count": 1, "jobs": [{**job, "steps": []}]}):
            with self.subTest(job=bad), patch.object(ctl, "request", side_effect=[result, bad]):
                with self.assertRaisesRegex(ValueError, "Windows receipt"):
                    ctl.verified_windows_run()

    def test_current_control_does_not_release_unreviewed_product_changes(self):
        comparison = {"merge_base_commit": {"sha": ctl.SOURCE}, "behind_by": 0,
                      "status": "ahead", "files": [{"filename": "docs/environment-audit.md", "status": "added"}]}
        with patch.object(ctl, "request", return_value=comparison) as request:
            ctl.verify_control_source(SHA)
            request.assert_called_once_with(f"/compare/{ctl.SOURCE}...{SHA}")
        for changed in ({"merge_base_commit": {"sha": SHA}}, {"behind_by": 1}, {"status": "diverged"},
                        {"files": [{"filename": "run-codex.ps1", "status": "modified"}]},
                        {"files": [{"filename": "docs/environment-audit.md", "status": "deleted"}]}):
            with self.subTest(changed=changed), patch.object(ctl, "request", return_value={**comparison, **changed}):
                with self.assertRaisesRegex(ValueError, "untested product paths"):
                    ctl.verify_control_source(SHA)

    def test_exact_windows_source_zip_receipt_and_complete_map(self):
        members = {f"synthetic{i}": {"size": i, "sha256": "a" * 64} for i in range(8725)}
        member_sha = hashlib.sha256(json.dumps(members, sort_keys=True, separators=(",", ":"))
                                    .encode("ascii")).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "tmp/release-receipt"
            folder.mkdir(parents=True)
            archive = folder / ctl.ZIP
            manifest = folder / ctl.MANIFEST
            sums = folder / ctl.SUMS
            archive.write_bytes(b"synthetic archive")
            zip_hash = ctl.digest(archive)
            record = {"source_commit": ctl.SOURCE, "package_kind": "owner-local",
                      "codex_version": "0.179.0", "release_version": ctl.TAG, "archive": ctl.ZIP,
                      "browser_version": "158.0.8127.88", "target": "x86_64-pc-windows-msvc",
                      "google_input": "git-lfs", "antigravity": {"version": "1.6.0", "delivery": "bundled"},
                      "files": members, "file_count": len(members), "inventory_sha256": member_sha}

            def write(payload):
                manifest.write_text(json.dumps(payload), encoding="utf-8")
                sums.write_bytes(f"{ctl.digest(archive)}  {ctl.ZIP}\n{ctl.digest(manifest)}  {ctl.MANIFEST}\n".encode())

            def verify_inputs(root, inventory):
                self.assertEqual(os.environ["GITHUB_SHA"], ctl.SOURCE)
                self.assertEqual(inventory, members)
                return member_sha

            packager = {"check_root": lambda _: None, "package_file": lambda d, p: d / p,
                        "OWNER_TAGS": {ctl.REVISION: ctl.TAG}, "AGY_PIN": {"version": "1.6.0"},
                        "verify_owner": verify_inputs}
            with (patch.object(ctl.runpy, "run_path", return_value=packager),
                  patch.object(ctl, "WINDOWS_ZIP", zip_hash), patch.object(ctl, "WINDOWS_MEMBERS", member_sha),
                  patch.dict(os.environ, {"GITHUB_SHA": SHA})):
                write(record)
                self.assertEqual(ctl.inputs(root, folder, ctl.digest(sums))[1][ctl.ZIP], zip_hash)
                self.assertEqual(os.environ["GITHUB_SHA"], SHA)
                for key, value in (("source_commit", SHA), ("release_version", "v0.177.3-portable.2-rc.1"),
                                   ("file_count", 8724), ("files", {**members, "synthetic0": {}})):
                    with self.subTest(key=key):
                        write({**record, key: value})
                        with self.assertRaisesRegex(ValueError, "Unverified"):
                            ctl.inputs(root, folder, ctl.digest(sums))
                archive.write_bytes(b"different but self-consistent archive")
                write(record)
                with self.assertRaisesRegex(ValueError, "differ"):
                    ctl.inputs(root, folder, ctl.digest(sums))


if __name__ == "__main__":
    unittest.main()
