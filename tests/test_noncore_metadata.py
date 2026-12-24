"""Check the exact component review and synthetic stable wheel selection, no network."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
m=runpy.run_path(str(ROOT/"ci/ai-upgrade/noncore-metadata.py"))


class Review(unittest.TestCase):
    def test_summary_separates_candidates_from_unknowns(self):
        note = m["wheel_summary"]({"one": {"state": "无需升级"}, "two": {"state": "无法验证"},
                                   "three": {"state": "暂缓升级"}})
        self.assertIn("无法验证 1 项（two）", note)
        self.assertIn("暂缓升级 1 项（three）", note)
        self.assertIn("没有安装候选", note)

    def test_current_ledger_covers_all_pins(self):
        record=m["validate"]()
        self.assertEqual(len(record["python_wheels"]),49)
        self.assertEqual(len(record["authored_skill_sources"]),10)
        self.assertEqual({row["state"] for row in record["components"].values()},m["STATE"])

    def test_metadata_ignores_preview_yanked_and_incompatible_wheels(self):
        tags=m["pack_tags"]("3.14.11")
        def row(ver,tag="py3-none-any",yanked=False):
            filename=f"sample-{ver}-{tag}.whl"
            return {"filename":filename,"url":"https://files.pythonhosted.org/"+filename,"size":50,
                    "digests":{"sha256":"a"*64},"packagetype":"bdist_wheel","yanked":yanked}
        releases={"1.0":[row("1.0")],"1.1":[row("1.1")],"2.0rc1":[row("2.0rc1")],
                  "3.0":[row("3.0","cp315-cp315-win_amd64")],"4.0":[row("4.0",yanked=True)]}
        result=m["read_compatible"]("sample","1.0","a"*64,"3.14.11",tags,
                    fetch=lambda _:json.dumps({"releases":releases}).encode())
        self.assertEqual(result["latest_compatible"],"1.1")
        self.assertEqual(result["state"],"暂缓升级")
        self.assertTrue(result["current_official_pin_found"])
        wrong=m["read_compatible"]("sample","1.0","b"*64,"3.14.11",tags,
                    fetch=lambda _:json.dumps({"releases":releases}).encode())
        self.assertEqual(wrong["state"],"无法验证")


if __name__=="__main__":
    unittest.main()
