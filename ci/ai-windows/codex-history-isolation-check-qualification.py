"""Prove the Windows offline checker reports damaged pinned resume helpers."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()
PRODUCT = "检查隔离.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "1b707b6d8a0c0da1ce1626bfc094fb6d7e6511a733dbae0bd2af41c8897342a1"
MISSING = "tool/codex-resolve-resume-title.py"
CHANGED = "tool/codex-repair-resume.py"
EXPECTED = {
    MISSING: "f770a66ece4dd21c18bf83a44f0392f526fdf628ea2ccd62660e14d8e3a14a9d",
    CHANGED: "c818bc960d2bc31f152eb6e5ed6d6864b2b203ad554f7667b05531cb95faa8a8",
}
EDITS = (
    ("    $required = $embedded + @(", "    # The launchers require these local Codex history helpers byte-for-byte.\n    # This check only reads the fixed package members; it never runs them.\n    $pinnedHistoryHelpers = @{\n        'tool/codex-repair-resume.py' = 'c818bc960d2bc31f152eb6e5ed6d6864b2b203ad554f7667b05531cb95faa8a8'\n        'tool/codex-resolve-resume-title.py' = 'f770a66ece4dd21c18bf83a44f0392f526fdf628ea2ccd62660e14d8e3a14a9d'\n    }\n    $required = $embedded + @($pinnedHistoryHelpers.Keys) + @("),
    ("                if ($member -cmatch '^tool/bin/(fd|rg|jq)[.]exe$') {", "                if ($pinnedHistoryHelpers.ContainsKey($member)) {\n                    $stream.Position = 0\n                    if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $pinnedHistoryHelpers[$member]) {\n                        throw 'Codex local history helper mismatch'\n                    }\n                }\n                if ($member -cmatch '^tool/bin/(fd|rg|jq)[.]exe$') {"),
)


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def meta(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def updated(data):
    check(blob(data) == "41cdca588de3808320699cc59b26f3fc2ed768a8", "original checker bytes not exact")
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    for text, replacement in EDITS:
        original = text.encode("utf-8").replace(b"\n", nl)
        check(data.count(original) == 1, "checker candidate patch ambiguous")
        data = data.replace(original, replacement.encode("utf-8").replace(b"\n", nl), 1)
    check(blob(data) == "39acce72ec60003308aef71d55a9196e2d1fc662" and
          meta(data)["sha256"] == "1912d8b26cfd669a98e73216b8a61fd9d89903b8b1a1badcac8f45c3750a35d9", "checker candidate digest mismatch")
    print("CANDIDATE checker Git=" + blob(data) + " SHA256=" + meta(data)["sha256"], flush=True)
    return data


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    tools = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="portable-history-helper-check-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携 離線診斷", base / "host-sentinel", base / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: meta(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "not the exact reviewed prior tree")
        payload = {name: (root / name).read_bytes() for name in EXPECTED}
        check(all(meta(payload[k])["sha256"] == v for k, v in EXPECTED.items()),
              "stage did not start with healthy history helpers")
        check(EXPECTED[MISSING].encode("ascii") in (root / "run-codex.ps1").read_bytes() and
              EXPECTED[CHANGED].encode("ascii") in (root / "run-ai.ps1").read_bytes(),
              "checker and actual launcher history pins differ")
        environment = tools["fixture_environment"](host)
        environment.pop("OPENAI_API_KEY", None)

        def inspect():
            result = subprocess.run([str(tools["CMD"]), "/d", "/v:off", "/c", "检查隔离.bat", "-PackageOnly"],
                                    cwd=root, env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=110)
            rows = set((result.stdout + result.stderr).splitlines())
            check(result.returncode == 0 and {
                b"CODEX_CORE=VERIFIED", b"ANTIGRAVITY_CORE=VERIFIED",
                b"HOST_RESIDUE_SCOPE=NOT_SCANNED", b"HOST_WRITE_MONITOR=NOT_RUN",
                b"ANTIGRAVITY_CREDENTIAL_STORE=NOT_INSPECTED",
            } <= rows, "offline check didn't complete in package-only scope")
            prefix = b"SHARED_RUNTIME_MISSING_OR_INVALID="
            bad = {line[len(prefix):].decode("ascii") for line in rows if line.startswith(prefix)}
            return rows, bad

        missing, changed = root / MISSING, root / CHANGED
        backup = base / "owned-original-resolver.py"
        missing.rename(backup)
        # Use only inert test data, same size. Neither helper will be run.
        marker = b"# Inert Windows diagnostic proof; not an executable test.\n"
        inert = marker + b" " * (len(payload[CHANGED]) - len(marker))
        check(len(inert) == len(payload[CHANGED]), "fixture size")
        changed.write_bytes(inert)
        rows, reported = inspect()
        check({b"SHARED_RUNTIME=OK", b"PACKAGE_CHECK=OK"} <= rows and not reported and
              not missing.exists() and changed.read_bytes() == inert,
              "exact previous checker already accounted for these history helpers")
        print("PASS before: complete native Windows isolation entry falsely reports OK with one history "
              "helper missing and the other replaced by an inert same-length file", flush=True)

        q = root / PRODUCT
        fixed = updated(q.read_bytes())
        q.write_bytes(fixed)
        files[PRODUCT] = meta(fixed)
        rows, reported = inspect()
        check({b"SHARED_RUNTIME=UNVERIFIABLE", b"PACKAGE_CHECK=WARN"} <= rows
              and reported == {MISSING, CHANGED} and not missing.exists()
              and changed.read_bytes() == inert, "candidate did not identify just the two damaged local helpers")
        print("PASS after: the real BAT names the two affected package files and warns, "
              "without running or changing them, downloading files, or enabling host scanning", flush=True)

        backup.rename(missing)
        changed.write_bytes(payload[CHANGED])
        rows, reported = inspect()
        check({b"SHARED_RUNTIME=OK", b"PACKAGE_CHECK=OK"} <= rows and not reported
              and not list(host.iterdir()) and all((root / n).read_bytes() == data for n, data in payload.items()),
              "restoring exact original helpers did not recover healthy offline status")
        print("PASS restore: exact helpers recover OK in actual PowerShell 5.1/BAT; both cores remain verified", flush=True)
        cleaner = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                          lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(cleaner)
        files[CLEANER] = meta(cleaner)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"PINS owner={owner()} tree={tree} cleaner={meta(cleaner)['sha256']}", flush=True)
    check(not base.exists(), "runner-owned scratch not reclaimed")
    print("PASS disposable Windows, no account, private host scan, uploaded artifact or new archive", flush=True)


if __name__ == "__main__":
    main()
