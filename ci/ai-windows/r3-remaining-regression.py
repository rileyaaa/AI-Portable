"""Strict, read-only hosted Windows regression: 33 PASS + one intentional skip."""
from __future__ import annotations

import importlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
GROUPS = (
    ("test_pdf_library", "PdfLibraryTests", None, 21),
    ("test_ai_dispatcher", "Dispatcher", None, 9),
    ("test_socks_upstream_literals", "UpstreamLiteralTests", None, 3),
    ("test_python_runtime_dependencies", "PythonRuntimeDependencyTests",
     "test_bundled_pyinstaller_version_without_compilation", 1),
)
EXPECTED_SKIP = (
    "test_ai_dispatcher.Dispatcher.test_fullwidth_keys_select_the_same_launcher_in_chinese_ime",
    "Windows full-width input is exercised via a real ConPTY, not redirected bytes",
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def preflight(root):
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == "rileyaaa/AI-Portable"
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True) == root,
            "Only the normal disposable Windows Actions checkout is supported.")
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                     text=True, timeout=20).strip()
    dispatch = os.environ["GITHUB_SHA"]
    verified = os.environ.get("AI_VERIFIED_SOURCE", dispatch)
    require(actual == verified and subprocess.run(
        ["git", "merge-base", "--is-ancestor", dispatch, actual], cwd=root,
        stdin=subprocess.DEVNULL, capture_output=True, timeout=20).returncode == 0,
        "Unexpected checkout or verified candidate revision.")
    require(Path(sys.executable).resolve(strict=True) ==
            (root / "tool/python/python.exe").resolve(strict=True),
            "Run with the verified package's Windows Python.")
    site = (root / "tool/python/Lib/site-packages").resolve(strict=True)
    for name in ("pymupdf", "pymupdf4llm", "socks", "PyInstaller"):
        module = importlib.import_module(name)
        require(Path(module.__file__).resolve(strict=True).is_relative_to(site),
                "Dependency did not come from the package: " + name)
    expected = (Path(os.environ["SystemRoot"]) /
                "System32/WindowsPowerShell/v1.0/powershell.exe").resolve(strict=True)
    found = shutil.which("powershell.exe")
    require(found is not None and Path(found).resolve(strict=True) == expected,
            "The native Windows PowerShell 5.1 entry is required.")
    version = subprocess.check_output([str(expected), "-NoProfile", "-NonInteractive",
                                       "-Command", "$PSVersionTable.PSVersion.ToString()"],
                                      cwd=root, text=True, timeout=30).strip()
    require(version.startswith("5.1."), "Unexpected PowerShell host version.")


def collect(root):
    suite = unittest.TestSuite()
    for module_name, class_name, method, count in GROUPS:
        path = root / "tests" / (module_name + ".py")
        spec = importlib.util.spec_from_file_location(module_name, path)
        require(spec is not None and spec.loader is not None, "Missing fixed suite: " + module_name)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        case = getattr(module, class_name)
        chosen = unittest.TestSuite([case(method)]) if method else (
            unittest.defaultTestLoader.loadTestsFromTestCase(case))
        require(chosen.countTestCases() == count,
                "Unexpected suite size; review the fixed regression selection: " + module_name)
        suite.addTests(chosen)
    require(suite.countTestCases() == 34, "Unexpected combined suite count.")
    return suite


def valid_result(result):
    # Exactly one existing platform-specific case is intentionally skipped.
    # Any extra skip (including unavailable NTFS links or IPv6), failure,
    # or missing run makes this targeted verification fail closed.
    skipped = [(case.id(), reason) for case, reason in result.skipped]
    return (result.testsRun == 34 and skipped == [EXPECTED_SKIP]
            and result.wasSuccessful() and not result.expectedFailures
            and not result.unexpectedSuccesses)


def main():
    preflight(ROOT)
    result = unittest.TextTestRunner(verbosity=2).run(collect(ROOT))
    passed = (result.testsRun - len(result.failures) - len(result.errors)
              - len(result.skipped) - len(result.expectedFailures)
              - len(result.unexpectedSuccesses))
    ok = valid_result(result)
    summary = (f"R3_REMAINING_NATIVE={'PASS' if ok else 'FAIL'} selected={result.testsRun} "
               f"passed={passed} skipped={len(result.skipped)} errors={len(result.errors)} "
               f"failures={len(result.failures)}")
    print(summary, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write("### R3 Windows 定向补验（不发版）\n\n")
            out.write(f"- {summary}\n")
            out.write("- 预期：33 项通过，1 项仅适用非 Windows 的重定向全形按键测试跳过。"
                      "Windows 使用独立真 ConPTY 检查。\n")
            out.write("- 任一额外跳过或失败均不能作为通过；PDF 使用合成文件，代理仅本地回环，"
                      "不验证真人账户、物理设备或实际发布。\n")
    require(ok, "Remaining native regression incomplete; see the exact per-case results.")


if __name__ == "__main__":
    main()
