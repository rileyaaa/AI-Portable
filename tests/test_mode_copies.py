"""Release mode templates must follow the current launcher and approved deltas."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


POWERSHELL = shutil.which("powershell.exe" if os.name == "nt" else "pwsh")


class ModeCopyTests(unittest.TestCase):
    @unittest.skipUnless(POWERSHELL, "PowerShell required for live configuration lookup")
    def test_discovery_only_uses_exact_named_files(self):
        with tempfile.TemporaryDirectory(prefix="AI 新版 ") as tmp:
            root = Path(tmp)
            (root / "run-ai.ps1").write_bytes(b"# inert marker")
            (root / "env.local.ps1").write_bytes(b"$env:CODEX_MODEL = 'gpt-6-test'")
            for model in ("gpt-6-test", "unavailable"):
                folder = root / "home" / (model + "-unrestricted.md")
                folder.mkdir(parents=True)
                (folder / "unrelated.txt").write_bytes(b"not model instructions")
            legacy = root / "Version_History" / "gpt6-test-unrestricted.md"
            legacy.parent.mkdir()
            legacy.write_bytes(b"legacy")
            (root / "home/preferred-unrestricted.md").write_bytes(b"preferred")
            (root / "preferred-unrestricted.md").write_bytes(b"fallback")
            worker = root / "probe.ps1"
            worker.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                ". (Join-Path $PSScriptRoot 'env.ps1')\n"
                "if ($env:CODEX_MODEL_INSTRUCTIONS_FILE -ne (Join-Path $PSScriptRoot "
                "'Version_History\\gpt6-test-unrestricted.md')) { exit 41 }\n"
                "if (Find-CodexPortableModelInstructions 'unavailable') { exit 42 }\n"
                "if ((Find-CodexPortableModelInstructions 'preferred') -ne "
                "(Join-Path $PSScriptRoot 'home\\preferred-unrestricted.md')) { exit 43 }\n",
                encoding="utf-8-sig")
            for template in (ROOT / "env.ps1", ROOT / "Version_History/常用模式专用包-env.ps1",
                             ROOT / "Version_History/YOLO mode专用包-env.ps1"):
                with self.subTest(template=template.name):
                    shutil.copyfile(template, root / "env.ps1")
                    result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive",
                                             "-File", str(worker)], cwd=root, capture_output=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_common_mode_is_identical_to_root(self):
        for name in ("env.ps1", "run-codex.ps1"):
            with self.subTest(file=name):
                self.assertEqual(
                    (ROOT / name).read_bytes(),
                    (ROOT / "Version_History" / ("常用模式专用包-" + name)).read_bytes(),
                )

    def test_yolo_only_changes_approved_policy_values(self):
        self.assertEqual(
            (ROOT / "run-codex.ps1").read_bytes(),
            (ROOT / "Version_History/YOLO mode专用包-run-codex.ps1").read_bytes(),
        )
        expected = (ROOT / "env.ps1").read_bytes()
        for setting, old, new in (
            ("CODEX_APPROVAL_POLICY", "on-request", "never"),
            ("CODEX_SANDBOX_MODE", "workspace-write", "danger-full-access"),
            ("CODEX_SANDBOX_NETWORK_ACCESS", "false", "true"),
        ):
            source = f'$env:{setting} = "{old}"'.encode()
            self.assertEqual(expected.count(source), 1)
            expected = expected.replace(source, f'$env:{setting} = "{new}"'.encode())
        self.assertIn(b'$env:CODEX_PORTABLE_PROFILE = "strict"', expected)
        self.assertEqual(
            expected, (ROOT / "Version_History/YOLO mode专用包-env.ps1").read_bytes()
        )


if __name__ == "__main__":
    unittest.main()
