"""Synthetic contract tests; cannot prove Windows system containment."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).absolute().parent))
from check_candidate_windows_trace import check


def event(pid, op, path="", detail="", result="SUCCESS"):
    return {"PID": str(pid), "Operation": op, "Path": path, "Detail": detail, "Result": result}


class TraceTests(unittest.TestCase):
    package = r"D:\package with spaces"
    cmd = r"C:\Windows\System32\cmd.exe"
    positive = package + r"\tmp\receipt.txt"

    def trace(self, *extra):
        return [
            event(100, "Process Start", self.cmd, "Parent PID: 9, Command line: synthetic"),
            event(101, "Process Start", self.package + r"\codex.exe", "Parent PID: 100, Command line: synthetic"),
            event(101, "WriteFile", self.positive), *extra,
            event(101, "Process Exit"), event(100, "Process Exit"),
        ]

    def observe(self, rows):
        return check(rows, self.package, 100, [self.cmd], self.positive)

    def test_explicit_os_shell_packaged_process_and_positive_fixture(self):
        self.assertFalse(self.observe(self.trace(
            event(8, "WriteFile", r"C:\out-of-scope\system.txt")))["fail"])

    def test_outside_write_host_binary_registry_and_destination_fail(self):
        for e, key in [
            (event(101, "WriteFile", r"D:\package with spaces-EVIL\file"), "outside_write"),
            (event(101, "RegSetValue", r"HKCU\Software\Example\Input"), "outside_write"),
            (event(101, "Load Image", r"C:\Users\sample\tool.dll"), "host_image"),
            (event(101, "SetRenameInformationFile", self.positive, r"FileName: C:\Users\sample\out"), "outside_write"),
            (event(101, "CreateFile", r"C:\Users\sample\missing", "Desired Access: Generic Write", "ACCESS DENIED"), "outside_attempt"),
        ]:
            with self.subTest(key=key, op=e["Operation"]):
                result = self.observe(self.trace(e))
                self.assertTrue(result["fail"])
                self.assertEqual(result["counts"][key], 1)

    def test_owned_creation_requires_matching_child_start(self):
        child = event(101, "Process Create", self.package + r"\worker.exe", "PID: 102, Command line: synthetic")
        started = event(102, "Process Start", child["Path"], "Parent PID: 101, Command line: synthetic")
        exited = event(102, "Process Exit")
        outside = event(102, "WriteFile", r"C:\Users\sample\outside.txt")
        for order in ((child, started), (started, child)):
            with self.subTest(order=order[0]["Operation"]):
                self.assertFalse(self.observe(self.trace(*order, exited))["fail"])
                checked = self.observe(self.trace(*order, outside, exited))
                self.assertTrue(checked["fail"])
                self.assertEqual(checked["counts"]["outside_write"], 1)
        for extra in [
            (child, outside, exited),
            (event(101, "Process Create", child["Path"], "Unknown child"),),
            (child, child, started, exited),
            (child, event(102, "Process Start", child["Path"], "Parent PID: 8"), exited),
            (started, exited, child),
            (child, event(101, "Process Exit"),
             event(101, "Process Start", child["Path"], "Parent PID: 100"), started, exited),
        ]:
            with self.subTest(extra=extra):
                result = self.observe(self.trace(*extra))
                self.assertTrue(result["fail"])
                self.assertFalse(result["trace_has_complete_lifetimes"])
                self.assertEqual(result["counts"]["child_start_unverified"], 1)
        delayed = self.observe(self.trace(child, outside, started, exited))
        self.assertTrue(delayed["fail"])
        self.assertFalse(delayed["trace_has_complete_lifetimes"])
        self.assertEqual(delayed["counts"]["process_order_unproved"], 1)
        self.assertNotIn("outside_write", delayed["counts"])
        # Failed or unrelated launches do not establish an owned child.
        self.assertFalse(self.observe(self.trace(
            event(101, "Process Create", child["Path"], "Unknown child", "ACCESS DENIED"),
            event(8, "Process Create", child["Path"], "PID: 102"), outside, exited))["fail"])

    def test_cli_never_returns_a_green_report_for_incomplete_capture(self):
        script = Path(__file__).with_name("check_candidate_windows_trace.py")
        image = self.package + r"\worker.exe"
        child = event(101, "Process Create", image, "PID: 102")
        start = event(102, "Process Start", image, "Parent PID: 101")
        foreign = event(102, "Process Start", image, "Parent PID: 8")
        end = event(102, "Process Exit")
        load = event(102, "Load Image", r"C:\Users\sample\outside.dll")
        write = event(102, "WriteFile", r"C:\Users\sample\outside.txt")
        cases = {
            "missing start": (self.trace(child, write, end), True, True),
            "early image": (self.trace(child, load, start, end), True, True),
            "conflicting start": (self.trace(child, foreign, start, end), True, True),
            "malformed parent": (self.trace(child, dict(start, Detail="Parent PID: 101a"), end), True, True),
            "reused parent": (self.trace(child, event(101, "Process Exit"),
                                         event(101, "Process Start", image, "Parent PID: 100"),
                                         start, end), True, True),
            "child reused after exit": (self.trace(child, start, end, child, start, end), True, False),
            "start reported first": (self.trace(start, child, end), True, False),
            "unrelated PID before creation": (self.trace(foreign, load, end, child, start, end), True, False),
            "unreviewed": (self.trace(), False, True),
            "reviewed": (self.trace(), True, False),
        }
        with tempfile.TemporaryDirectory() as td:
            trace = Path(td) / "events.csv"
            for label, (rows, reviewed, reject) in cases.items():
                with self.subTest(case=label):
                    with trace.open("w", encoding="utf-8-sig", newline="") as f:
                        writer = csv.DictWriter(f, rows[0].keys())
                        writer.writeheader()
                        writer.writerows(rows)
                    cmd = [sys.executable, "-B", str(script), "--csv", str(trace),
                           "--package", self.package, "--seed-pid", "100",
                           "--trusted-system-image", self.cmd, "--positive-write", self.positive]
                    if reviewed:
                        cmd.append("--capture-completeness-reviewed")
                    run = subprocess.run(cmd, stdout=subprocess.PIPE, timeout=20)
                    report = json.loads(run.stdout)
                    self.assertEqual(run.returncode, int(reject))
                    self.assertEqual(report["fail"], reject)
                    self.assertNotIn(b"outside.", run.stdout)
                    if reviewed:
                        self.assertEqual(report["trace_has_complete_lifetimes"], not reject)
                    if label == "early image":
                        self.assertEqual(report["counts"]["process_order_unproved"], 1)
                        self.assertNotIn("host_image", report["counts"])
                    if label == "missing start":
                        self.assertNotIn("outside_write", report["counts"])

    def test_no_positive_write_or_truncated_lifetime_fails(self):
        complete = self.trace()
        self.assertTrue(self.observe(complete[:-1])["fail"])
        self.assertTrue(self.observe([row for row in complete if row["Operation"] != "WriteFile"])["fail"])


if __name__ == "__main__":
    unittest.main()

