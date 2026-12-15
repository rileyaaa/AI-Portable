"""One owner-dispatched, same-tag replacement of the private RC 1 assets."""
from pathlib import Path
import os
import re
import runpy
import subprocess
import time

owner = runpy.run_path(str(Path(__file__).with_name("owner-preview.py")))
request, require = owner["request"], owner["require"]
ZIP, MANIFEST, SUMS = (owner[k] for k in ("ZIP", "MANIFEST", "SUMS"))
TAG, LABEL, REPO = (owner[k] for k in ("TAG", "LABEL", "REPO"))
ROOT = owner["ROOT"]
RELEASE = 482116495
ORIGINAL = "a36fef32c9980bfc9976346c1a491e71f87b14f5"
API = f"/releases/{RELEASE}"
PREVIOUS = {
    ZIP: (881143345, 618247033, "fe61dc260ba2222470d932601525a6e7d008fc91f7fc7aeb7affe4582bf3c35e"),
    MANIFEST: (881150568, 1601468, "6cb98fc49fa31bcda311f846584b137c4d6f71c90e099711e4073f510f1331fb"),
    SUMS: (881150813, 207, "1b72abd7308217ea04dd55ad34f416d695e1a8c53c77070558c5bd72f9ef79a1"),
}


def identity(item):
    require(item["state"] == "uploaded" and item["id"] > 0
            and re.fullmatch(r"sha256:[0-9a-f]{64}", item["digest"]), "Unverified upload")
    return item["id"], item["size"], item["digest"][7:]


def inspect(path):
    data = request(path)
    require(data["id"] == RELEASE and data["tag_name"] == TAG and data["name"] == LABEL
            and data["target_commitish"] == ORIGINAL and data["prerelease"] is True
            and data["immutable"] is False and data["draft"] is False, "RC identity changed")
    items = {item["name"]: identity(item) for item in data["assets"]}
    require(len(items) == len(data["assets"]), "Duplicate asset names")
    return items, data["body"].replace("\r\n", "\n").strip()


def verify(expected, body):
    # Bounded waits for read-after-write visibility. Never retry mutations.
    for delay in (0, 1, 2, 4, 8):
        if delay:
            time.sleep(delay)
        if all(inspect(path) == (expected, body.strip()) for path in (API, "/releases/tags/" + TAG)):
            return
    raise ValueError("RC asset list or release notes differ after readback")


def guard(sha):
    owner["guard"](sha)
    ref = request("/git/ref/tags/" + TAG)["object"]
    require(ref["type"] == "commit" and ref["sha"] == ORIGINAL, "Original RC tag moved")
    require(request("/releases/latest")["id"] != RELEASE, "RC cannot replace Latest")


def rename(record, old, new):
    path = f"/releases/assets/{record[0]}"
    current = request(path)
    require(current["name"] == old and identity(current) == record, "Asset changed before rename")
    result = request(path, method="PATCH", body={"name": new})
    require(result["name"] == new and identity(result) == record, "Rename not confirmed")


def discard(name, record):
    # Only retire a verified backup after a successful swap, or our own
    # verified staging object after the old release has been restored.
    path = f"/releases/assets/{record[0]}"
    asset = request(path)
    require(asset["name"] == name and identity(asset) == record, "Unexpected cleanup target")
    subprocess.run(["gh", "api", "--silent", "--method", "DELETE", f"repos/{REPO}{path}"], check=True)


def descriptions(sha, run, digest):
    old = owner["notes"](ORIGINAL, "49353542751", PREVIOUS[ZIP][2])
    new = owner["notes"](sha, run, digest)
    new = new.replace("- 本次 Windows 測試", "- 原版 Windows 測試")
    new = new.replace("- 原始碼：", f"- 原標籤維持不變：`{ORIGINAL}`\n- 本次 ZIP 原始碼：")
    new = new.replace("Windows 驗收 Run", "清理與隔離定向驗收 Run")
    new = new.replace("## 更新內容\n", "## 更新內容\n"
                      "- 本次修訂：清理前可分別保留工作區、外掛與技能。確認還原會移除其他新增資料（含工作階段與日誌），"
                      "保留登入所需檔案與所有 PS1。更新隔離檢查，並保留 "
                      "`Version_History/AI_API_Get_Models_Cherry_Rules.bat`。\n")
    return old.strip(), new.strip()


def staged_readback(item, expected):
    # A newly uploaded asset may take a moment to appear at its download URL.
    # Retry the read only; never create the same asset a second time.
    for delay in (1, 2, 4):
        try:
            owner["readback"](item, expected)
            return
        except ValueError:
            time.sleep(delay)
    owner["readback"](item, expected)


def swap(sha, run, files, hashes):
    original, revised = descriptions(sha, run, hashes[ZIP])
    guard(sha)
    verify(PREVIOUS, original)
    stage = {n: f"pending-{run}-{n}" for n in PREVIOUS}
    backup = {n: f"original-{run}-{n}" for n in PREVIOUS}
    fresh = {}
    try:
        for n in PREVIOUS:
            guard(sha)
            with files[n].open("rb") as f:
                item = request(API + "/assets?name=" + stage[n], method="POST", upload=f)
            rec = identity(item)
            require(item["name"] == stage[n] and rec[1:] == (files[n].stat().st_size, hashes[n])
                    and rec[0] not in {x[0] for x in [*PREVIOUS.values(), *fresh.values()]}, "Staged asset differs")
            fresh[n] = rec
            staged_readback(item, hashes[n])
        guard(sha)
        verify({**PREVIOUS, **{stage[n]: fresh[n] for n in fresh}}, original)
        # GitHub has no multi-file transaction. Keep all old asset IDs
        # recoverable until the entire replacement and its notes are verified.
        for n in PREVIOUS:
            rename(PREVIOUS[n], n, backup[n])
            rename(fresh[n], stage[n], n)
        paired = {**fresh, **{backup[n]: PREVIOUS[n] for n in PREVIOUS}}
        verify(paired, original)
        guard(sha)
        request(API, method="PATCH", body={"body": revised, "make_latest": "false"})
        verify(paired, revised)
        guard(sha)
    except Exception:
        # Read canonical asset IDs even if a PATCH response was lost. Do not
        # overwrite any unrecognised change or delete anything if uncertain.
        guard(sha)
        for n in reversed(list(fresh)):
            for record, names in ((fresh[n], (n, stage[n])), (PREVIOUS[n], (backup[n], n))):
                item = request(f"/releases/assets/{record[0]}")
                require(identity(item) == record and item["name"] in names, "Manual recovery required")
                if item["name"] == names[0]:
                    rename(record, *names)
        _, text = inspect(API)
        if text == revised:
            request(API, method="PATCH", body={"body": original, "make_latest": "false"})
        verify({**PREVIOUS, **{stage[n]: fresh[n] for n in fresh}}, original)
        for n, rec in fresh.items():
            discard(stage[n], rec)
        verify(PREVIOUS, original)
        raise
    # Cleanup failure here leaves verified replacements intact (and some
    # recoverable originals); never roll back after retiring any original.
    for n in PREVIOUS:
        guard(sha)
        discard(backup[n], PREVIOUS[n])
    verify(fresh, revised)
    guard(sha)
    print("Verified existing private RC1; original tag retained; ZIP SHA256=" + hashes[ZIP])


if __name__ == "__main__":
    sha = owner["context"](os.environ)
    require(os.environ["GITHUB_WORKFLOW_REF"] ==
            REPO + "/.github/workflows/owner-refresh-rc1.yml@refs/heads/main", "Unexpected workflow")
    files, hashes = owner["inputs"](ROOT, Path(os.environ["BUILD_FOLDER"]), sha, os.environ["RECEIPT_DIGEST"])
    swap(sha, os.environ["VERIFIED_RUN"], files, hashes)
