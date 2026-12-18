"""Full-scope archive tests. All GitHub requests and writes here are simulated."""
from copy import deepcopy
import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

A = runpy.run_path(str(Path(__file__).resolve().parents[1] / ".github/maintenance/archive-action-runs.py"))
History, KEEP = A["History"], A["KEEP"]
SHA, OURS = "2"*40, 8000
RUNS = {900000+i for i in range(318)}
ARTS = A["AUDITED_REDUNDANT_ARTIFACTS"]
STABLE = A["UNIQUE_ARTIFACTS"]


class Server:
    def __init__(self):
        self.rows = {}
        self.removed = []
        self.files = {}
        self.block = None
        self.bad_page = None
        self.foreign = None
        self.list_calls = 0
        self.lag_after = None
        self.lag_once = False
        self.lag_reads = 0
        self.external_after = None
        self.unlink_artifact = False
        for i in RUNS | KEEP | {OURS}:
            r = {"id":i,"head_sha":SHA,"workflow_id":1234,"status":"completed","conclusion":"success",
                 "run_attempt":1,"repository":{"id":1426337408},"event":"workflow_dispatch","path":"a.yml"}
            if i == OURS:
                r.update(status="in_progress",conclusion=None,path=".github/workflows/archive-actions-history.yml")
            elif i % 2 and i not in A["REQUIRED_RUNS"]:
                r["conclusion"] = "failure"
            self.rows[i]=r
        self.files[10000] = {"id":10000, "digest":"sha256:abcd", "workflow_run":None, "size_in_bytes":17}
        for i,r in STABLE.items():
            self.files[i] = {"id":i,"digest":"sha256:kept","workflow_run":{"id":r},"size_in_bytes":130}

    def request(self, method, path):
        if method == "DELETE":
            i=int(path.rsplit("/",1)[1])
            if i==self.block:
                raise ValueError("Simulated permission failure")
            if i in KEEP | {OURS}:
                raise AssertionError("Illegal target")
            self.removed.append(i)
            self.rows.pop(i)
            for k,a in list(self.files.items()):
                if (a["workflow_run"] or {}).get("id")==i:
                    if self.unlink_artifact:
                        a["workflow_run"] = None
                    else:
                        self.files.pop(k)
            return 204,None
        assert method=="GET"
        if path=="":
            return 200,{"id":1426337408, "full_name":"rileyaaa/AI-Portable","private":True,"visibility":"private",
                        "archived":False,"fork":False,"owner":{"id":122988789,"type":"User"},"default_branch":"main"}
        if path=="/git/ref/heads/main":
            return 200,{"object":{"sha":SHA}}
        root,sep,page=path.partition("?per_page=100&page=")
        if sep:
            page=int(page)
            is_runs=root=="/actions/runs"
            if is_runs: self.list_calls+=1
            data=list((self.rows if is_runs else self.files).values())
            cut=deepcopy(data[(page-1)*100:page*100])
            total=len(data)
            if is_runs and page==self.bad_page:
                total+=1
            if is_runs and page==2 and self.lag_after is not None and len(self.removed)>=self.lag_after:
                if not self.lag_once or not self.lag_reads:
                    self.lag_reads+=1
                    total+=1
            if is_runs and page==2 and self.external_after is not None and len(self.removed)>=self.external_after:
                cut[0]["id"]=7777
            return 200,{"total_count":total, "workflow_runs" if is_runs else "artifacts":cut}
        i=int(path.rsplit("/",1)[1])
        if self.foreign==i:
            return 200,dict(self.rows[i],repository={"id":17})
        return (200, deepcopy(self.rows[i])) if i in self.rows else (404,None)


class HistoryTests(unittest.TestCase):
    def setup(self):
        api=Server()
        return api, History(api.request,SHA,OURS,wait=lambda _:None)

    def test_318_success_and_failure_runs_paginated_and_no_holds_or_self(self):
        api,h=self.setup()
        original, plan, artifacts, proof=h.plan()
        self.assertEqual(len(original),323)
        self.assertEqual(set(plan),RUNS)
        self.assertFalse(api.removed)
        h.delete(proof)
        self.assertEqual(set(h.removed),RUNS)
        self.assertEqual(set(api.rows),KEEP|{OURS})
        self.assertEqual(set(api.files),set(STABLE)|{10000})
        self.assertGreater(api.list_calls,8)

    def test_second_batch_inconsistent_count_uses_only_readback_retry(self):
        api, h = self.setup()
        api.lag_after, api.lag_once = 72, True
        h.delete(h.plan()[-1])
        self.assertEqual(api.lag_reads, 1)
        self.assertEqual(api.removed, sorted(RUNS))
        self.assertEqual(h.removed, sorted(RUNS))

    def test_unrelated_run_during_readback_is_not_treated_as_cache_lag(self):
        api, h = self.setup()
        api.external_after = 36
        with self.assertRaisesRegex(ValueError, "outside the acknowledged batch"):
            h.delete(h.plan()[-1])
        self.assertEqual(api.removed, sorted(RUNS)[:36])

    def test_keeps_deletion_bounded_if_readback_never_converges(self):
        api, h = self.setup()
        api.lag_after = 36
        with self.assertRaisesRegex(ValueError, "did not reach consistent readback"):
            h.delete(h.plan()[-1])
        self.assertEqual(api.removed, sorted(RUNS)[:36])
        self.assertFalse(h.removed)

    def test_known_redundant_artifact_can_temporarily_lose_its_link(self):
        api,h=self.setup()
        ident,(run,rev)=next(iter(ARTS.items()))
        api.rows[run]=dict(api.rows[min(RUNS)],id=run)
        api.files[ident]={"id":ident,"workflow_run":{"id":run},"digest":"sha256:"+rev,"size_in_bytes":250}
        api.unlink_artifact=True
        h.delete(h.plan()[-1])
        self.assertIsNone(api.files[ident]["workflow_run"])
        self.assertTrue({10000} | set(STABLE) <= api.files.keys())

    def test_incomplete_inventory_never_writes(self):
        api,h=self.setup()
        api.bad_page=2
        with self.assertRaisesRegex(ValueError,"paging"):
            h.plan()
        self.assertFalse(api.removed)

    def test_running_or_queued_never_cancelled_or_deleted(self):
        for status in ("queued","in_progress","waiting"):
            api,h=self.setup()
            api.rows[min(RUNS)]["status"]=status
            with self.assertRaisesRegex(ValueError,"queued or active"):
                h.plan()
            self.assertFalse(api.removed)

    def test_unreviewed_artifact_blocks_but_redundant_content_can_go(self):
        api,h=self.setup()
        ident,(run,rev)=next(iter(ARTS.items()))
        api.rows[run]=dict(api.rows[min(RUNS)],id=run)
        api.files[ident]={"id":ident,"workflow_run":{"id":run},"digest":"sha256:"+rev,"size_in_bytes":250}
        svc=h.plan()
        self.assertIn(run,svc[1])
        api.files[ident]["digest"]="sha256:unexpected"
        with self.assertRaisesRegex(ValueError,"unaudited"):
            h.delete(svc[-1])
        self.assertFalse(api.removed)

    def test_foreign_direct_metadata_aborts_without_mutations(self):
        api,h=self.setup()
        issued=h.plan()[-1]
        api.foreign=min(RUNS)
        with self.assertRaisesRegex(ValueError,"changed"):
            h.delete(issued)
        self.assertFalse(api.removed)

    def test_partial_failure_and_new_approved_snapshot_can_resume(self):
        api,h=self.setup()
        q=h.plan()[-1]
        ids=sorted(RUNS); api.block=ids[1]
        with self.assertRaisesRegex(ValueError,"permission failure"):
            h.delete(q)
        self.assertEqual(api.removed,ids[:1])
        h=History(api.request,SHA,OURS,wait=lambda _:None)
        with self.assertRaisesRegex(ValueError,"preview changed"):
            h.delete(q)
        api.block=None
        h.delete(h.plan()[-1])
        self.assertEqual(set(api.rows),KEEP | {OURS})

    def test_proof_and_current_owner_guard(self):
        e={"GITHUB_SHA":SHA,"GITHUB_RUN_ID":str(OURS),"GITHUB_EVENT_NAME":"workflow_dispatch",
           "GITHUB_REPOSITORY":"rileyaaa/AI-Portable","GITHUB_REPOSITORY_ID":"1426337408",
           "GITHUB_ACTOR_ID":"122988789","GITHUB_ACTOR":"rileyaaa","GITHUB_TRIGGERING_ACTOR":"rileyaaa",
           "GITHUB_REF":"refs/heads/main","OWNER_CONFIRM":"true","OWNER_MODE":"delete"}
        self.assertEqual(A["context"](e,"delete"),(SHA,OURS))
        for k,v in [("OWNER_CONFIRM","false"),("GITHUB_ACTOR_ID","33"),("GITHUB_REPOSITORY","other/repo"),
                    ("GITHUB_EVENT_NAME","push"),("GITHUB_TRIGGERING_ACTOR","other"),("GITHUB_REF","refs/tags/wrong")]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                A["context"](dict(e,**{k:v}),"delete")
        with patch.dict(os.environ,e,clear=True):
            for p in ["/releases/487513976","/actions/runs/"+str(OURS),"/actions/runs/"+str(min(KEEP))]:
                with self.assertRaises(ValueError):
                    A["api"]("DELETE",p)

    def test_wait_once_only_for_explicit_rate_limit(self):
        class Response:
            def __init__(self,status,headers): self.status,self.headers=status,headers
            def getheader(self,key,default=None): return self.headers.get(key,default)
        class Conn:
            def request(self,*args,**kwargs): pass
            def getresponse(self): return responses.pop(0)
            def close(self): pass
        with patch.dict(os.environ, GITHUB_RUN_ID=str(OURS), GH_TOKEN="test"):
            g=A["api"].__globals__
            with patch.object(g["http"].client,"HTTPSConnection",side_effect=lambda *a,**k:Conn()), \
                 patch.object(g["time"],"sleep") as wait:
                calls = "/actions/runs/"+str(min(RUNS))
                responses=[Response(429,{"Retry-After":"3"}),Response(204,{})]
                self.assertEqual(A["api"]("DELETE",calls),(204,None))
                wait.assert_called_once_with(4)
                responses=[Response(403,{})]
                with self.assertRaisesRegex(ValueError,"no retry"):
                    A["api"]("DELETE",calls)
                self.assertEqual(wait.call_count,1)


if __name__=="__main__":
    unittest.main()
