"""Offline maintenance checks. No upstream requests, hosted runner or release."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import yaml

ROOT = Path(__file__).resolve().parents[1]
P = runpy.run_path(str(ROOT / "ci/ai-upgrade/promote.py"))
git, up = P["git"], P["up"]
workflow = yaml.load((ROOT / ".github/workflows/core-upgrade.yml").read_bytes(), Loader=yaml.BaseLoader)
jobs = workflow["jobs"]


class Boundaries(unittest.TestCase):
    def test_modes_and_permissions(self):
        self.assertEqual(set(workflow["on"]), {"workflow_dispatch"})
        control = workflow["on"]["workflow_dispatch"]["inputs"]["profile"]
        self.assertEqual(control["default"], "check")
        self.assertEqual(set(control["options"]), {"check","maintain","release","baseline-test","revalidate"})
        self.assertEqual(workflow["permissions"], {"contents":"read"})
        self.assertEqual({k for k,v in jobs.items() if v.get("permissions",{}).get("contents")=="write"},
                         {"promote","release"})
        self.assertIn("inputs.profile == 'release'", jobs["release"]["if"])
        self.assertNotIn("maintain", jobs["release"]["if"])
        self.assertNotIn("revalidate", jobs["release"]["if"])
        self.assertIn("inputs.profile == 'revalidate'", jobs["promote"]["if"])
        self.assertIn("needs.discover.outputs.lane == 'revalidate'", jobs["promote"]["if"])
        self.assertIn("r3-remaining-regression.py", str(jobs["candidate"]["steps"]))
        self.assertIn("--case remaining-native", str(jobs["candidate"]["steps"]))
        # A quick native fixture failure must not waste the long TUI/network matrix.
        commands = [str(step.get("run", "")) for step in jobs["candidate"]["steps"]]
        remaining = next(i for i, v in enumerate(commands) if "r3-remaining-regression.py" in v)
        build = next(i for i, v in enumerate(commands) if "upgrade.py candidate" in v)
        self.assertEqual(remaining, build + 1)
        self.assertIn("needs.candidate.result == 'success'", jobs["promote"]["if"])
        self.assertIn("needs.inventory.result == 'success'", jobs["promote"]["if"])
        self.assertIn("github.event.repository.visibility == 'public' && inputs.public_release",
                      jobs["promote"]["if"])
        self.assertNotIn("continue-on-error", str(jobs["candidate"]))
        self.assertNotIn("github.token", str(jobs["candidate"]))
        runpy.run_path(str(ROOT / ".github/maintenance/02-compatibility.py"))["check_workflows"](ROOT)

    def test_discovery_lanes(self):
        lane = up["lane"]
        for profile in ("check", "maintain", "release"):
            self.assertEqual(lane(profile, True, False), "upgrade")
            self.assertEqual(lane(profile, False, True), "upgrade")
            self.assertEqual(lane(profile, False, False), "baseline" if profile == "maintain" else "noop")
        self.assertEqual(lane("baseline-test", False, True), "baseline")
        with self.assertRaises(ValueError):
            lane("baseline-test", True, True)
        self.assertEqual(lane("revalidate", False, False), "revalidate")
        for update, adapter in ((True, False), (False, True), (True, True)):
            with self.assertRaises(ValueError):
                lane("revalidate", update, adapter)

    @patch("time.sleep")
    def test_transient_only_and_bounded(self, sleep):
        def http(code):
            return HTTPError("https://invalid.invalid/", code, "test", {}, None)
        call = Mock(side_effect=[http(429), http(503), "ok"])
        self.assertEqual(up["retry_read"](call)(), "ok")
        self.assertEqual(sleep.call_count, 2)
        for err, count in ((http(403), 1), (ValueError("mismatch"), 1), (TimeoutError(), 3)):
            call = Mock(side_effect=err)
            with self.assertRaises(type(err)):
                up["retry_read"](call)()
            self.assertEqual(call.call_count, count)

    def test_visibility_rechecked_at_push(self):
        with patch("subprocess.check_output", return_value="public") as gh:
            with self.assertRaisesRegex(ValueError, "Visibility changed"):
                P["push_verified"](ROOT, "a"*40, "b"*40, ("private", "fixture"))
            self.assertEqual(gh.call_count, 1)

    @unittest.skipUnless(shutil.which("bash"), "Bash required for summary")
    def test_user_summary(self):
        command = jobs["result"]["steps"][0]["run"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"summary"
            env = dict(os.environ, GITHUB_STEP_SUMMARY=str(path), MODE="maintain", LANE="baseline",
                       CHECKED="success", TOOLS="success", WHEELS="failure", CATALOG="held",
                       WRITTEN="success", SOURCE="a"*40, GITHUB_SHA="a"*40, TAG="", PUBLISHED="skipped")
            for delta, rc, phrase in [
                ({}, 0, "无需提交"), ({"CHECKED":"failure"}, 1, "未入库"),
                ({"WRITTEN":"skipped"}, 1, "未确认入库"), ({"LANE":"noop"}, 0, "没有待升级"),
                ({"MODE":"check"}, 0, "只读运行"),
                ({"MODE":"revalidate","LANE":"revalidate","TAG":"rc","SOURCE":"b"*40},0,"完整复验及新收据"),
                ({"MODE":"revalidate","LANE":"revalidate","CHECKED":"failure"},1,"未入库"),
                ({"MODE":"release","PUBLISHED":"failure","TAG":"rc"}, 1, "先检查"),
                ({"MODE":"release","PUBLISHED":"success","TAG":"rc"}, 0, "已发布")]:
                path.write_bytes(b"")
                run = subprocess.run(["bash","-e","-c",command],env={**env,**delta},capture_output=True)
                self.assertEqual(run.returncode,rc)
                self.assertIn(phrase, path.read_text(encoding="utf-8"))


# Exercise the real updater with a synthetic provider, including its shrink guards,
# PowerShell data embedding, deterministic Git rebuild and no-op second pass.
PROVIDER = """
const rows = Array.from({length:5000},(_,i)=>i);
globalThis.fetch = async (url) => {
  if (process.env.HOLD) return new Response('',{status:503});
  const doc = url.includes('/commits/') ?
    {sha:'a'.repeat(40),commit:{committer:{date:'2026-01-01'}}} :
    url.endsWith('/models.json') ?
    {models:rows.map(i=>({id:'fixture'+i,capabilities:['reasoning']}))} :
    url.endsWith('/provider-models.json') ?
    {overrides:rows.map(i=>({modelId:'fixture'+i,apiModelId:'alias'+i}))} : {};
  return Response.json(doc);
};
"""


@unittest.skipUnless(shutil.which("node"), "Node required for the real updater")
class LocalCatalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        parent = Path(tmp.name).resolve()
        self.root = root = parent / "checkout"
        root.mkdir()
        provider = parent / "fixture.mjs"
        provider.write_text(PROVIDER, encoding="utf8")
        env = patch.dict(os.environ, NODE_OPTIONS="--import=" + provider.as_uri())
        env.start()
        self.addCleanup(env.stop)
        for path in (up["CHERRY"], ".github/maintenance/update-cherry-models.mjs",
                     ".github/maintenance/check-cherry.ps1", up["PACKAGER"], P["LOCK"], P["RECORD"]):
            (root/path).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/path,root/path)
        git(root,"init","-q","-b","main")
        git(root,"config","user.name","Test")
        git(root,"config","user.email","test@example.invalid")
        git(root,"config","core.autocrlf","false")
        git(root,"init","--bare","-q","-b","main",str(parent/"remote.git"))
        git(root,"remote","add","origin",str(parent/"remote.git"))
        (root/P["LOCK"]).write_bytes(b"d"*64 + b"\n")
        self.commit()

    def commit(self):
        root = self.root
        git(root,"add",".")
        git(root,"commit","-qm","base")
        git(root,"push","-q","origin","HEAD:main")
        git(root,"checkout","--detach","-q")
        self.base = up["head"](root)
        pack = runpy.run_path(str(root / up["PACKAGER"]))
        self.plan = {"base":self.base}
        for key, v in (("codex",pack["AI_CODEX_VERSION"]), ("google",pack["AGY_PIN"]["version"])):
            self.plan[key] = {"version":v,"old_version":v}

    def replay(self):
        root = self.root
        row = up["catalog"](root,self.plan)
        self.assertEqual(row["state"], "updated")
        sha = up["head"](root)
        self.assertNotEqual(sha, self.base)
        self.assertEqual(P["remote"](root), self.base)
        git(root,"checkout","--detach","-q",self.base)
        with self.assertRaises(ValueError):
            P["replay_catalog"](root,self.plan,{"catalog":row},"release")
        plan = P["replay_catalog"](root,self.plan,{"catalog":row},"maintain")
        self.assertEqual(plan["base"],sha)
        self.assertEqual(up["catalog"](root,plan)["state"],"current")
        return plan

    def test_hold_unavailable_source(self):
        with patch.dict(os.environ,HOLD="1"):
            self.assertEqual(up["catalog"](self.root,self.plan),{"state":"held"})
            with self.assertRaises(subprocess.CalledProcessError):
                up["catalog"](self.root,self.plan,"a"*40)
        self.assertEqual(up["head"](self.root), self.base)
        self.assertEqual(git(self.root,"status","--porcelain"),"")

    def test_catalog_only_then_noop(self):
        plan = self.replay()
        sha = plan["base"]
        r = {"sources":plan,"schema":1,"classification":"baseline","tracked_changes":{},
             "candidate_commit":sha,"base":sha,"tests":dict.fromkeys(up["TESTS"],"PASS"),
             "manual_not_tested":list(up["SYNTHETIC"])}
        for delta in ({"tests":{}},{"tracked_changes":{"other":{}}},{"candidate_commit":self.base}):
            with self.assertRaises(ValueError):
                P["catalog_only"](self.root,{**r,**delta},plan,self.base,None)
        self.assertEqual(P["remote"](self.root), self.base)
        self.assertEqual(P["catalog_only"](self.root,r,plan,self.base,None),sha)
        self.assertEqual(P["catalog_only"](self.root,r,plan,sha,None),sha)
        self.assertEqual(P["remote"](self.root), sha)

    def test_two_validated_commits_single_push(self):
        root = self.root
        if not up["pending_adapter"](ROOT):
            self.skipTest("One-time R3 transition already completed")
        shutil.copyfile(ROOT/P["LOCK"],root/P["LOCK"])
        self.commit()
        plan = self.replay()
        updates = up["make_updates"](root,root,plan,None)
        paths = up["stage"](root,plan,updates)
        data = updates[up["PACKAGER"]]
        row = {"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}
        receipt = {"sources":plan,"base":plan["base"],"candidate_commit":up["head"](root),
                   "tracked_changes":{up["PACKAGER"]:row},"proposed_owner_inventory_sha256":"c"*64}
        self.assertEqual(P["remote"](root), self.base)
        sha = P["promote"](root,receipt,json.dumps(receipt).encode(),paths,root/"cache",dispatch=self.base)
        self.assertEqual(P["remote"](root), sha)
        self.assertEqual(git(root,"rev-parse",sha+"^^"),self.base)
        self.assertEqual(git(root,"rev-parse",sha+"^"),plan["base"])


if __name__ == "__main__":
    unittest.main()
