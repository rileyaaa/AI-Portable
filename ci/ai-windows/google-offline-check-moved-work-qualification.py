"""Check real bundled Windows diagnostics when the saved Google work project moves."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "f96fa2adbed8a5c3624b16cb84d93c6e44802d50d1042e3b437746c3b1aa4581"
OLD = "ff4eb2d8f643ac53d2acb4b9e69f7271b68d2300"
NEW = "de5a7f9df197d8035f9026eb99a49134e95a1d88"
NEW_SHA = "6d1b632d372bfa9316442e9aca7b416defc13916b1e70434d618f04b969092f6"
OK = "ANTIGRAVITY_OFFLINE_CHECK=OK"
PARTIAL = "ANTIGRAVITY_OFFLINE_CHECK=WORKSPACE_UNAVAILABLE"
CORE = "官方摘要已校验"
HELP = "按 W"
MISSING_CORE = "缺少内置 cores/antigravity/agy.exe"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected existing adapter")
    edits = (
        ("    def prepare(self):\n", "    def prepare(self, *, env=None):\n"),
        ("            result = subprocess.run(command, env=self.environment(), cwd=self.root,\n",
         "            result = subprocess.run(command, env=self.environment() if env is None else env, cwd=self.root,\n"),
        ("""        self.verified = False
        self.require_workspace()
        env = self.environment()
        if any(key.upper().startswith("CODEX_") for key in env):""",
         """        self.verified = False
        workspace_ok = True
        try:
            self.require_workspace()
        except (PortableError, OSError):
            workspace_ok = False
            say("保存的项目不可用，请在菜单按 W 重新选择。本次仅检查便携组件。")
        # The offline check has no project I/O. Use the verified package
        # work root for all verifier subprocesses even when the project moves.
        ordinary(self.base)
        if not self.base.is_dir():
            raise PortableError("便携包 work 目录不可用，无法安全检查。")
        env = self.environment()
        env["ANTIGRAVITY_PORTABLE_WORK"] = str(self.base)
        if any(key.upper().startswith("CODEX_") for key in env):"""),
        ("""            "GIT_CEILING_DIRECTORIES": str(self.root), "ANTIGRAVITY_PORTABLE_ROOT": str(self.root),
            "ANTIGRAVITY_PORTABLE_WORK": str(self.work),""",
         """            "GIT_CEILING_DIRECTORIES": str(self.root), "ANTIGRAVITY_PORTABLE_ROOT": str(self.root),
            "ANTIGRAVITY_PORTABLE_WORK": str(self.base),"""),
        ("""        self.prepare()
        print("cores/antigravity/agy.exe 官方摘要已校验。")
        print("Antigravity 专属目录、工具变量、共享资源及 Python 和 Node 离线检查通过。")
        print("ANTIGRAVITY_OFFLINE_CHECK=OK", flush=True)
        return 0""",
         """        self.prepare(env=env)
        print("cores/antigravity/agy.exe 官方摘要已校验。")
        print("Antigravity 专属目录、工具变量、共享资源及 Python 和 Node 离线检查通过。")
        if not workspace_ok:
            print("ANTIGRAVITY_OFFLINE_CHECK=WORKSPACE_UNAVAILABLE", flush=True)
            return 2
        print("ANTIGRAVITY_OFFLINE_CHECK=OK", flush=True)
        return 0"""),
    )
    s = raw.decode("utf-8")
    for old, new in edits:
        check(s.count(old) == 1, "diagnostic source anchor changed")
        s = s.replace(old, new, 1)
    data = s.encode("utf-8")
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "exact candidate differs")
    return data


def drive(root, env, cmd, name, argument):
    output = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity", argument],
                            cwd=root, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    visible = (output.stdout + b"\n" + output.stderr).decode("utf-8", "replace")
    evidence = {"rc": output.returncode}
    for label, receipt in (("ok", OK), ("partial", PARTIAL), ("core", CORE), ("workspace", HELP),
                           ("missing_core", MISSING_CORE), ("auth", "https://accounts.google.com/")):
        evidence[label] = receipt in visible
    print(f"GOOGLE_OFFLINE {name} " + json.dumps(evidence, sort_keys=True), flush=True)
    check(not evidence["auth"], "offline diagnostic or invalid resume attempted authorization")
    return evidence


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="google-offline-moved-work-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        root, host, archive = base / "便携检查", base / "unrelated", base / "public-existing.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        media, product = root / "cores/antigravity/agy.exe", root / PRODUCT
        old_bytes = product.read_bytes()
        check(owner() == OLD_OWNER and blob(old_bytes) == OLD, "old package mismatch")
        saved, moved = root / "work/原项目", root / "work/已移动项目"
        saved.mkdir(parents=True, exist_ok=False)
        (saved / "project-note.txt").write_bytes(b"owned unchanged project")
        saved.rename(moved)
        prefs = root / "antigravity/home/menu.json"
        prefs.parent.mkdir(parents=True, exist_ok=True)
        pref = json.dumps(dict(model="", effort="", mode="plan", workspace=saved.name,
                               proxy="http://127.0.0.1:1", screen="default"), ensure_ascii=False).encode("utf-8")
        prefs.write_bytes(pref)
        cmd, env = helpers["CMD"], helpers["fixture_environment"](host)
        flag = "--antigravity-check"

        old = drive(root, env, cmd, "original_moved", flag)
        check(old["rc"] == 2 and old["workspace"] and not old["core"] and not old["partial"],
              "old offline launcher did not reproduce a project-only stop")
        changed = candidate(old_bytes)
        product.write_bytes(changed)
        files[PRODUCT] = item(changed)
        result = drive(root, env, cmd, "checked_components_moved", flag)
        check(result["rc"] == 2 and result["workspace"] and result["partial"] and result["core"] and not result["ok"],
              "new check failed to report verified components separately and keep partial status")
        parked = base / "untouched-stock-core.exe"
        media.rename(parked)
        try:
            bad = drive(root, env, cmd, "missing_core_moved", flag)
            check(bad["rc"] == 2 and bad["workspace"] and bad["missing_core"] and not bad["ok"]
                  and not bad["partial"], "damaged core was not distinguished from verified partial check")
        finally:
            parked.rename(media)
        stopped = drive(root, env, cmd, "resume_still_blocked", "--continue")
        check(stopped["rc"] == 2 and stopped["workspace"] and not stopped["ok"],
              "a resume borrowed the diagnostic-only workspace fallback")
        check(not saved.exists() and (moved / "project-note.txt").read_bytes() == b"owned unchanged project",
              "diagnostics wrote to or silently re-created the saved work project")
        moved.rename(saved)
        restored = drive(root, env, cmd, "restored_project", flag)
        check(restored["rc"] == 0 and restored["ok"] and restored["core"] and not restored["workspace"],
              "a normal original package did not return complete check success")
        check(prefs.read_bytes() == pref and not list(prefs.parent.rglob("*oauth-token*"))
              and not list(host.iterdir()) and not helpers["held"](root / ".antigravity.instance.lock"),
              "offline tests altered preferences, host, auth or lock")

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(changed)} sha256={item(changed)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; original Windows package diagnostics, no login or published artifact", flush=True)


if __name__ == "__main__":
    main()
