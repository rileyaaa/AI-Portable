"""Manual refresh of exactly one existing, mutable, private AI Portable RC."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys


HERE = Path(__file__).resolve()
P = runpy.run_path(str(HERE.with_name("owner-preview.py")))
require, request, guard, readback = (P[n] for n in ("require", "request", "guard", "readback"))
REPO, OWNER, OWNER_ID, REPO_ID, TAG, ZIP, MANIFEST, SUMS = (
    P[n] for n in ("REPO", "OWNER", "OWNER_ID", "REPO_ID", "TAG", "ZIP", "MANIFEST", "SUMS"))
SOURCE = "bdd2b0e685f4caac5d25f821d8877d13ba0641de"
ACCEPTANCE_RUN = 50251555883
ACCEPTANCE_JOB = 154987908246
ACCEPTANCE_WORKFLOW = 451182084
ACCEPTANCE_STEPS = {
    "Verify exact LFS inputs and build the owner's ZIP locally only",
    "Compare real Windows BAT paths against the already-published RC (no upload)",
    "Native Windows DPAPI (synthetic login files only) and focused regressions",
}
TAG_COMMIT = "ef5c9a4ac61e630b03c69add299993efc2192e55"
RELEASE_ID = 487513976
TITLE = "AI Portable 0.179.0 - Portable r2"
POLICY_PIN = "9988bb1dafba73a432a9567d9612b625cf662800ba8ded29bf0a4ce9426a9992"
MEMBER_DIGEST = "404dc2664e2df811b7fb160cb43c400c2e49d9246cd91d0e7c33b91d968cbd72"
OLD_NOTES = "03b61f400d29f29eeb07ea7cb3815b2eabdbd5a56fc848a21098cc16d732dc19"
OLD = {
    ZIP: (899838702, 634478602, "91638db1c13e467a47eaca00b97585907438fe87ba37491a55e2a9b5ee5b8f3f"),
    MANIFEST: (899842105, 1602086, "08372a6e5a1d928c99e05c43c14a2c2b231efd0916b79fceaa6f48a1c3862964"),
    SUMS: (899842264, 207, "3a4e29086809dfb01edfc61cc95157fa88bf00b737412648c20465abb72569ee"),
}
CANON = (ZIP, MANIFEST, SUMS)
PATH = f"/releases/{RELEASE_ID}"
OLD_SUFFIX = ".previous-91638db1"
NEW_SUFFIX = ".staged-bdd2b0e6"
MARK = "<!-- AI_PORTABLE_RC_REFRESH_1 "
SEPARATOR = "\n\n## 原始發佈存檔\n\n"
CONTROL_ONLY = {
    ".github/maintenance/owner-refresh.py", ".github/workflows/owner-refresh.yml",
    "tests/test_owner_refresh.py", "tests/test_google_backup_original_gone.py", "docs/development.md",
    "README.md",
    "docs/releases/README.md",
    "docs/maintenance.md",
    "docs/usage.md",
    "docs/actions-history.md",
    ".github/maintenance/02-compatibility.py",
    ".github/maintenance/archive-action-runs.py",
    ".github/workflows/archive-actions-history.yml",
    ".github/workflows/ai-windows.yml",
    "tests/test_archive_action_runs.py",
    "tests/test_release_package.py",
}
RETIRED_CONTROLS = {
    "ci/ai-windows/codex-startup-binary-choice-candidate.py",
    "ci/ai-windows/google-native-auth-failure-handoff-candidate.py",
    "ci/ai-windows/google-native-auth-repeat-enter-candidate.py",
    "ci/ai-windows/google-native-provider-preference-candidate.py",
    "ci/ai-windows/google-windows-alternate-handoff-candidate.py",
}


def hex64(s):
    return isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s) is not None


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def local_input(root):
    require(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() == SOURCE,
            "Source checkout differs from accepted Windows run")
    require(not ({"GH_TOKEN", "GITHUB_TOKEN"} & set(os.environ)),
            "No write credential allowed during local build")
    for mode in ("--pointers", "--objects"):
        subprocess.run(["git", "lfs", "fsck", mode, "HEAD"], cwd=root, check=True)
    env = dict(os.environ, GITHUB_SHA=SOURCE)
    p = json.loads(subprocess.check_output(
        [sys.executable, "-I", "-B", "-X", "utf8", "tool/package-release.py",
         "--ai-development", "--version", "r2", "--owner-only"], cwd=root, env=env))
    checked_files(root, Path(p["output_dir"]))
    return Path(p["output_dir"])


def checked_files(root, folder):
    require(folder.parent == root / "tmp" and re.fullmatch(r"release-[a-z0-9_]+", folder.name),
            "Release input must be in the owned build directory")
    pkg = runpy.run_path(str(root / "tool/package-release.py"))
    pkg["check_root"](folder)
    paths = {n: pkg["package_file"](folder, n) for n in CANON}
    require({p.name for p in folder.iterdir()} == set(CANON), "Unexpected files in release directory")
    hashes = {n: P["digest"](f) for n, f in paths.items()}
    require(paths[SUMS].read_bytes() ==
            "".join(f"{hashes[n]}  {n}\n" for n in (ZIP, MANIFEST)).encode("ascii"), "Incorrect checksums")
    rec = json.loads(paths[MANIFEST].read_bytes())
    files = rec["files"]
    mapped = sha_bytes(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii"))
    require(rec["source_commit"] == SOURCE and rec["release_version"] == TAG
            and rec["package_kind"] == "owner-local" and rec["archive"] == ZIP
            and rec["inventory_sha256"] == mapped == MEMBER_DIGEST and len(files) == rec["file_count"] == 8726
            and rec["codex_version"] == "0.179.0" and rec["antigravity"]["version"] == "1.6.0"
            and rec["antigravity"] == {**pkg["AGY_PIN"], "delivery": "bundled"}
            and rec["google_input"] == "git-lfs" and rec["target"] == "x86_64-pc-windows-msvc"
            and "tool/antigravity/backup.py" in files and hashes[ZIP] != OLD[ZIP][2], "Unverified member inventory")
    require(pkg["package_file"](root, "ci/ai-release/inventory.sha256").read_text(encoding="ascii").strip()
            == POLICY_PIN, "Unexpected approved owner inventory policy")
    prior_sha = os.environ.get("GITHUB_SHA")
    os.environ["GITHUB_SHA"] = SOURCE
    try:
        require(pkg["verify_owner"](root, files) == mapped, "Recomputed package members differ")
    finally:
        if prior_sha is None:
            del os.environ["GITHUB_SHA"]
        else:
            os.environ["GITHUB_SHA"] = prior_sha
    return paths, hashes


def verify_prior(api=None):
    api = api or request
    run = api(f"/actions/runs/{ACCEPTANCE_RUN}")
    require(run["id"] == ACCEPTANCE_RUN and run["workflow_id"] == ACCEPTANCE_WORKFLOW
            and run["head_sha"] == SOURCE and run["head_branch"] == "main"
            and run["path"] == ".github/workflows/ai-windows.yml" and run["event"] == "workflow_dispatch"
            and run["conclusion"] == "success" and run["status"] == "completed" and run["run_attempt"] == 1
            and run["actor"]["id"] == run["triggering_actor"]["id"] == OWNER_ID
            and run["repository"]["id"] == run["head_repository"]["id"] == REPO_ID
            and run["repository"]["private"] and run["head_repository"]["private"],
            "Original Windows acceptance is missing")
    jobs = api(f"/actions/runs/{ACCEPTANCE_RUN}/jobs?filter=latest&per_page=100")["jobs"]
    recovery = [j for j in jobs if j["id"] == ACCEPTANCE_JOB]
    require(len(recovery) == 1, "Exact original Windows recovery job is missing")
    job, = recovery
    require(job["run_id"] == ACCEPTANCE_RUN and job["name"] == "windows-agy-recovery"
            and job["status"] == "completed" and job["conclusion"] == "success",
            "Original Windows recovery job identity or outcome differs")
    successful = {s["name"] for s in job["steps"] if s["status"] == "completed" and s["conclusion"] == "success"}
    require(ACCEPTANCE_STEPS <= successful, "An exact original Windows recovery step receipt is missing")


def verify_context(read_only=False):
    e = os.environ
    sha = e["GITHUB_SHA"]
    require(e["GITHUB_EVENT_NAME"] == "workflow_dispatch" and e["GITHUB_REPOSITORY"] == REPO
            and e["GITHUB_REPOSITORY_ID"] == str(REPO_ID) and e["GITHUB_REF"] == "refs/heads/main"
            and e["GITHUB_ACTOR"] == e["GITHUB_TRIGGERING_ACTOR"] == OWNER
            and e["GITHUB_ACTOR_ID"] == str(OWNER_ID) and e["REQUESTED_TAG"] == TAG
            and e["OWNER_CONFIRM"] == "true" and re.fullmatch("[0-9a-f]{40}", sha)
            and re.fullmatch("[1-9][0-9]*", e["GITHUB_RUN_ID"]), "Owner / exact RC confirmation missing")
    if read_only:
        repo = request("")
        require(repo["id"] == REPO_ID and repo["full_name"] == REPO and repo["private"] is True
                and repo["visibility"] == "private" and not repo["archived"] and not repo["fork"]
                and repo["owner"]["type"] == "User" and repo["owner"]["id"] == OWNER_ID
                and repo["default_branch"] == "main" and request("/git/ref/heads/main")["object"]["sha"] == sha,
                "Expected exact private repository and main")
        # The collaborator list needs write-level rights. Keep preflight truly read-only;
        # the unchanged prior sole-owner check is mandatory in each write mode.
    else:
        guard(sha)
    diff = request(f"/compare/{SOURCE}...{sha}")
    require(diff["merge_base_commit"]["sha"] == SOURCE and diff["behind_by"] == 0 and diff["status"] == "ahead"
            and diff.get("files") and all(
                (f["filename"] in CONTROL_ONLY and f["status"] in ("added", "modified"))
                or (f["filename"] in RETIRED_CONTROLS and f["status"] == "removed")
                for f in diff["files"]), "Unreviewed changes since accepted product")
    return sha


def ident(asset):
    require(asset["state"] == "uploaded" and isinstance(asset["digest"], str)
            and asset["digest"].startswith("sha256:"), "Asset upload incomplete")
    return asset["id"], asset["size"], asset["digest"][7:]


def release_note(original, record, final):
    payload = base64.urlsafe_b64encode(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).decode()
    assert hex64(record["files"][ZIP][2])
    head = (f"## 同 Tag 修正版\n\n目前三件標準名稱資產是 Windows 8,726 檔修正版。"
            f"ZIP SHA-256：\x60{record['files'][ZIP][2]}\x60。\n\n"
            f"- ZIP 實際來源：\x60{SOURCE}\x60；固定 Tag 仍指向 \x60{TAG_COMMIT}\x60。"
            f"[Windows 驗收 #{ACCEPTANCE_RUN}](https://github.com/{REPO}/actions/runs/{ACCEPTANCE_RUN})，"
            f"[替換預檢與回讀 #{record['run']}](https://github.com/{REPO}/actions/runs/{record['run']})。\n"
            "- Codex 0.179.0、Google Antigravity CLI 1.6.0 不變。修正正常成對日誌攔住清理，"
            "Google 登入備份用同一 Windows 帳號的 DPAPI。綁定檔請勿分享。\n"
            "- 先下載三個標準名稱資產並核對 SHA256SUMS；「.previous-」三件是舊版備份，勿混用。"
            "原包已不在的合成備份驗收不代表真人 Google 授權、跨機還原或重影驗收。") if final else (
                "## 正在替換 Windows 便攜包\n\nGitHub 資產依序切換。**請暫勿下載或混用此頁的三件檔案**；"
                "本提示消失後才是核驗完成的組合。若流程中斷，擁有者可從同一手動流程選 rollback。")
    return f"{MARK}{payload} -->\n{head}{SEPARATOR}{original}"


def parse_note(body):
    body = body.replace("\r\n", "\n").rstrip()
    if not body.startswith(MARK):
        require(sha_bytes(body.encode()) == OLD_NOTES, "Original release notes were changed; no asset mutation")
        return body, None, None
    ln, rest = body.split("\n", 1)
    require(ln.endswith(" -->") and SEPARATOR in rest and len(ln) < 1024, "Invalid transaction note")
    value = json.loads(base64.b64decode(ln[len(MARK):-4], altchars=b"-_", validate=True))
    require(set(value) == {"source", "run", "files"} and value["source"] == SOURCE
            and re.fullmatch("[1-9][0-9]*", value["run"]) and set(value["files"]) == set(CANON),
            "Foreign transaction note")
    ids = set()
    for triple in value["files"].values():
        require(isinstance(triple, list) and len(triple) == 3 and type(triple[0]) is int and triple[0] > 0
                and type(triple[1]) is int and triple[1] > 0 and hex64(triple[2]), "Invalid staged receipt")
        ids.add(triple[0])
    require(len(ids) == 3 and not ids & {i[0] for i in OLD.values()}, "Invalid replacement asset identities")
    head, original = rest.split(SEPARATOR, 1)
    require(sha_bytes(original.encode()) == OLD_NOTES, "Original archived body does not match")
    final = head.startswith("## 同 Tag 修正版")
    require(body == release_note(original, value, final), "Transaction note was edited; no automatic mutation")
    return original, value, final


class Session:
    def __init__(self, api, check_guard, stream_verify):
        self.api, self.guard, self.stream_verify = api, check_guard, stream_verify

    def get(self):
        d = self.api(PATH)
        require(d["id"] == RELEASE_ID and d["tag_name"] == TAG and d["name"] == TITLE
                and d["target_commitish"] == TAG_COMMIT and d["draft"] is False and d["immutable"] is False,
                "Expected existing mutable published RC only")
        ref = self.api("/git/ref/tags/" + TAG)["object"]
        require(ref["type"] == "commit" and ref["sha"] == TAG_COMMIT, "Existing Tag has changed")
        original, record, final = parse_note(d["body"])
        by_id = {a["id"]: a for a in d["assets"]}
        names = {a["name"]: a for a in d["assets"]}
        require(len(by_id) == len(names) == len(d["assets"]), "Duplicate asset identity")
        for n, row in OLD.items():
            a = by_id.get(row[0])
            require(a and ident(a) == row and a["name"] in (n, n + OLD_SUFFIX), "Old asset missing or changed")
            if record is None:
                require(a["name"] == n, "Existing release is not in original state")
        expected = set(CANON) | {n + NEW_SUFFIX for n in CANON} | {n + OLD_SUFFIX for n in CANON}
        require(set(names) <= expected, "Unexpected asset; no automatic mutation")
        if record is None:
            require(set(names) <= set(CANON) | {n + NEW_SUFFIX for n in CANON},
                    "Unexpected staged name on the original release")
        if record:
            require(len(by_id) == 6, "Both complete asset sets are required")
            for n, item in record["files"].items():
                a = by_id.get(item[0])
                require(a and ident(a) == tuple(item) and a["name"] in (n, n + NEW_SUFFIX),
                        "Staged asset missing or changed")
        return original, record, final, by_id, names

    def mutate(self, path, **args):
        self.guard()
        ref = self.api("/git/ref/tags/" + TAG)["object"]
        require(ref["type"] == "commit" and ref["sha"] == TAG_COMMIT, "Tag changed before owner mutation")
        return self.api(path, **args)

    def rename(self, asset, name):
        a = self.mutate(f"/releases/assets/{asset['id']}", method="PATCH", body={"name": name})
        require(ident(a) == ident(asset) and a["name"] == name, "Asset rename readback differs")

    def set_body(self, body):
        d = self.mutate(PATH, method="PATCH", body={"body": body})
        require(d["id"] == RELEASE_ID and d["body"].replace("\r\n", "\n").rstrip() == body, "Notes readback differs")

    def rollback(self):
        original, record, final, by_id, _ = self.get()
        if not record:
            print("Existing original canonical trio never switched; rollback unnecessary.")
            return
        if final:
            self.set_body(release_note(original, record, False))
        # Checksum first out, checksum last back, no delete. Every call may be resumed by ID.
        for n in reversed(CANON):
            a = by_id[record["files"][n][0]]
            if a["name"] == n:
                self.rename(a, n + NEW_SUFFIX)
        for n in CANON:
            a = by_id[OLD[n][0]]
            if a["name"] != n:
                self.rename(a, n)
        _, _, _, by_id, _ = self.get()
        for n in CANON:
            a = by_id[OLD[n][0]]
            require(a["name"] == n, "Old canonical set not restored")
            self.stream_verify(a, OLD[n][2])
        self.set_body(original)
        self.get()
        print("OWNER_RC_ROLLBACK verified all three old IDs and retained staged files; Tag unchanged.")

    def replace(self, paths, hashes, run):
        original, existing, __, by_id, names = self.get()
        require(not existing, "There is an in-progress or finished refresh; use explicit rollback if needed")
        for n in CANON:
            self.stream_verify(by_id[OLD[n][0]], OLD[n][2])
        record = {"source": SOURCE, "run": run, "files": {}}
        for n in CANON:
            stage = n + NEW_SUFFIX
            local = paths[n]
            a = names.get(stage)
            if a is None:
                with local.open("rb") as stream:
                    a = self.mutate(PATH + "/assets?name=" + stage, method="POST", upload=stream)
            asset = ident(a)
            require(a["name"] == stage and asset[1:] == (local.stat().st_size, hashes[n]),
                    "Staged asset differs (original files untouched)")
            self.stream_verify(a, hashes[n])
            record["files"][n] = list(asset)
        try:
            self.set_body(release_note(original, record, False))
            _, _, _, by_id, _ = self.get()
            for n in reversed(CANON):
                self.rename(by_id[OLD[n][0]], n + OLD_SUFFIX)
            for n in CANON:
                self.rename(by_id[record["files"][n][0]], n)
            _, _, _, by_id, _ = self.get()
            for n in CANON:
                a = by_id[record["files"][n][0]]
                require(a["name"] == n, "Canonical asset not switched")
                self.stream_verify(a, hashes[n])
            self.set_body(release_note(original, record, True))
            self.get()
        except (Exception, KeyboardInterrupt):
            print("Asset switch interrupted; attempting old trio restore. If this job is killed, use explicit rollback.",
                  file=sys.stderr)
            self.rollback()
            raise
        print(f"OWNER_RC_REPLACEMENT verified same Release {RELEASE_ID} / Tag {TAG}; "
              f"source={SOURCE} files=8726 zip={hashes[ZIP]}; previous asset IDs retained.")


def main():
    args = sys.argv[1:]
    base = Path(os.environ["GITHUB_WORKSPACE"])
    root = base / "refresh-source"
    if args == ["build"]:
        folder = local_input(root)
        _, hashes = checked_files(root, folder)
        require(not any(c in str(folder) for c in "\r\n"), "Invalid folder output")
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print(f"folder={folder}", file=output)
            for f, h in (("zip", ZIP), ("manifest", MANIFEST), ("sums", SUMS)):
                print(f"{f}={hashes[h]}", file=output)
        print(f"PRIVATE_RC_REFRESH_BUILD source={SOURCE} files=8726 zip={hashes[ZIP]} (no release write)")
        return
    require(args in (["preflight"], ["replace"], ["rollback"]), "Unknown mode")
    dispatch = verify_context(read_only=args == ["preflight"])
    s = Session(request, lambda: guard(dispatch), readback)
    if args == ["rollback"]:
        s.rollback()
        return
    verify_prior()
    _, marker, _, _, _ = s.get()
    require(marker is None, "There is already a replacement marker; inspect first")
    if args == ["preflight"]:
        print(f"PRIVATE_RC_IDENTITIES=PASS existing release={RELEASE_ID}, fixed Tag, previous asset digest trio")
        return
    paths, hashes = checked_files(root, Path(os.environ["BUILT_FOLDER"]))
    read_only = dict(zip(CANON, (os.environ[k] for k in ("TESTED_ZIP", "TESTED_MANIFEST", "TESTED_SUMS"))))
    require(hashes == read_only, "Write-stage build differs from read-only Windows-tested files")
    s.replace(paths, hashes, os.environ["GITHUB_RUN_ID"])


if __name__ == "__main__":
    main()
