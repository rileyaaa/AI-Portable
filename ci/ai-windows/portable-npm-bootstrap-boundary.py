"""Locate the actual package/host boundary observed in the offline npm matrix.

Never use a real profile. Compare the package's Windows bootstrap against the
same unmodified Node/npm code and against the initialized provider contexts.
"""
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import tempfile


HERE = Path(__file__).resolve()
NPM_PROOF = runpy.run_path(str(HERE.with_name("portable-offline-npm.py")))


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def profile_delta(host):
    # The entire directory is created by this test. Inspect only names and
    # types of newly created objects, not contents or any real host path.
    result = []
    for p in sorted(host.rglob("*")):
        if p.name == ".npmrc" and p.parent == host:
            continue
        entry = p.lstat()
        kind = "dir" if stat.S_ISDIR(entry.st_mode) else "file" if stat.S_ISREG(entry.st_mode) else "other"
        result.append([p.relative_to(host).as_posix(), kind])
    check(len(result) <= 30, f"unexpectedly large fixture-only residue count {len(result)}")
    check((host / ".npmrc").read_bytes() == b"tag=host-decoy\n", "fixture host preferences were rewritten")
    return result


def run_case(root, fixture_root, label, provider, use_cmd, install):
    host, work = fixture_root / "fake-host", root / "work" / ("npm bound " + label)
    host.mkdir(parents=True)
    work.mkdir(parents=True)
    (host / ".npmrc").write_bytes(b"tag=host-decoy\n")
    (work / "package.json").write_text('{"name":"portable-boundary-proof","version":"1.0.0","private":true}\n',
                                      encoding="utf-8")

    windows = Path(os.environ["SystemRoot"]).resolve()
    winps_env = {"SYSTEMROOT":str(windows), "WINDIR":str(windows), "SYSTEMDRIVE":windows.drive,
                 "COMSPEC":str(windows / "System32/cmd.exe"), "PATHEXT":".COM;.EXE;.BAT;.CMD"}
    base = dict(winps_env, PATH=str(windows/"System32"), NPM_CONFIG_USERCONFIG=str(host/".npmrc"))
    base.update({key: str(host) for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA",
                                             "ALLUSERSPROFILE","TEMP","TMP","TMPDIR","XDG_CACHE_HOME")})
    if provider == "codex":
        session = root / "tmp" / ("session-state-" + "b"*32)
        session.mkdir(parents=True, exist_ok=True)
        local = {"HOME":root/"home-runtime","USERPROFILE":root/"home-runtime","APPDATA":root/"appdata",
                 "LOCALAPPDATA":root/"localappdata","PROGRAMDATA":root/"programdata","ALLUSERSPROFILE":root/"programdata",
                 "TEMP":session,"TMP":session,"TMPDIR":session,"XDG_CACHE_HOME":session/"xdg-cache",
                 "NPM_CONFIG_CACHE":session/"npm","CODEX_INSTALL_DIR":root,"CODEX_HOME":root/"home"}
    elif provider == "google":
        prefix = root / "antigravity"
        session = prefix / "tmp" / ("b"*32)
        session.mkdir(parents=True, exist_ok=True)
        local = {"HOME":prefix/"home","USERPROFILE":prefix/"home","APPDATA":prefix/"appdata/roaming",
                 "LOCALAPPDATA":prefix/"appdata/local","PROGRAMDATA":prefix/"appdata/program",
                 "ALLUSERSPROFILE":prefix/"appdata/program","TEMP":session,"TMP":session,"TMPDIR":session,
                 "XDG_CACHE_HOME":prefix/"cache/xdg","ANTIGRAVITY_PORTABLE_ROOT":root,
                 "ANTIGRAVITY_PORTABLE_HOME":prefix/"home"}
    else:
        local = {}
    base.update({key:str(val) for key,val in local.items()})
    if local:
        for key,val in local.items():
            if key in ("HOME","APPDATA","LOCALAPPDATA","PROGRAMDATA","XDG_CACHE_HOME"):
                val.mkdir(parents=True, exist_ok=True)
        base["HOMEDRIVE"] = local["USERPROFILE"].drive
        base["HOMEPATH"] = str(local["USERPROFILE"])[len(base["HOMEDRIVE"]):]

    args = ("config", "get", "cache")
    if install:
        NPM_PROOF["dependency"](work/"fixture.tgz", "1.0.0", "boundary-proof")
        args = ("install", "./fixture.tgz", *NPM_PROOF["OFFLINE"])
    pinned = root / "tool/node"
    cmd = Path(base["COMSPEC"])
    if use_cmd:
        argv = f'"{cmd}" /d /v:off /s /c ""{pinned/"npm.cmd"}" {" ".join(args)}"'
        executable = str(cmd)
    else:
        # Differential diagnostic only: exact already-pinned package inputs,
        # inside the work directory; never substitute this for production.
        argv = [str(pinned/"node.exe"), str(pinned/"portable-npm.js"), "npm", *args]
        executable = str(pinned/"node.exe")
    out = subprocess.run(argv, executable=executable, cwd=work, env=base,
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=100)
    delta = profile_delta(host)
    print(f"BOUNDARY {label}: native rc={out.returncode}; fixture-only paths={json.dumps(delta,ensure_ascii=True)}",
          flush=True)
    check(out.returncode == 0, f"{label} native command failed")
    if not install:
        result = Path(out.stdout.decode("utf-8").strip())
        check(result.is_relative_to(root) and not result.is_relative_to(host), f"{label} misroutes npm cache")
    return delta


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    pipeline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-npm-bootstrap-", dir=os.environ["RUNNER_TEMP"]) as folder:
        scratch = Path(folder).resolve()
        baseline, root = scratch / "original-public.zip", scratch / "AI Portable npm 邊界"
        pipeline["download_baseline"](baseline)
        original = pipeline["stage_tree"](baseline, root)
        results = {}
        for label, provider, use_cmd in (("ambient-bat","ambient",True), ("ambient-node","ambient",False),
                                         ("initialized-codex","codex",True), ("initialized-google","google",True)):
            results[label] = run_case(root, scratch/label, label, provider, use_cmd, False)
        if not results["ambient-bat"] and not results["ambient-node"]:
            for label, provider, use_cmd in (("install-ambient-bat","ambient",True), ("install-ambient-node","ambient",False),
                                             ("install-codex","codex",True), ("install-google","google",True)):
                results[label] = run_case(root, scratch/label, label, provider, use_cmd, True)
        pipeline["assert_unchanged"](root, original)
        observed = [label for label, delta in results.items() if delta]
        print(f"OBSERVED footprint classification: {json.dumps(observed)}", flush=True)
        check(not any(results.get(label) for label in
                      ("initialized-codex","initialized-google","install-codex","install-google")),
              "observed footprint remained under the initialized provider context")
        if any(results.values()):
            print("PASS initialized provider contexts keep this diagnostic's writes in-package; "
                  "distinct ambient footprint located without overriding Windows behavior", flush=True)
        else:
            print("OBSERVED simplified stage did not reproduce the initial footprint", flush=True)
    check(not scratch.exists(), "test-owned files were not reclaimed")
    print("PASS disposable diagnostic reclaimed; no candidate archive or uploaded artifacts", flush=True)


if __name__ == "__main__":
    main()
