"""Windows standalone npm.cmd proof with two isolated launcher-shaped profiles.

Only disposable projects and tiny self-authored tarballs are used. Registry
access, lifecycle hooks and audit are disabled; no genuine account or tokens.
"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tarfile
import runpy


HERE = Path(__file__).resolve()
PACKAGE = "portable-offline-proof-dep"
OFFLINE = ("--offline", "--ignore-scripts", "--no-audit", "--no-fund", "--silent")


def check(value, label):
    if not value:
        raise AssertionError(label)


def dependency(target, version, marker):
    parts = {
        "package/package.json": json.dumps({"name": PACKAGE, "version": version, "main": "index.cjs"}).encode(),
        "package/index.cjs": ("module.exports = " + json.dumps(marker) + ";\n").encode(),
    }
    with tarfile.open(target, "x:gz") as archive:
        for name, data in parts.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))
    return "sha512-" + base64.b64encode(hashlib.sha512(target.read_bytes()).digest()).decode("ascii")


def digests(folder):
    paths = [file for file in folder.rglob("*") if file.is_file()]
    check(len(paths) <= 150 and sum(file.stat().st_size for file in paths) < 8 << 20, "unexpected size of fixture cache")
    return {file.relative_to(folder).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest() for file in paths}


def install_case(root, host, work, env, who, version, expected_cache):
    work.mkdir(parents=True)
    marker = who + "-fixture"
    archive = work / "fixture.tgz"
    integrity = dependency(archive, version, marker)
    manifest = {
        "name": who + "-portable-offline-work", "version": "1.0.0", "private": True,
        "scripts": {"prove": "node receipt.cjs"},
    }
    (work / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (work / "receipt.cjs").write_text(
        "console.log(JSON.stringify({exe:process.execPath, value:require('" + PACKAGE + "')}));\n",
        encoding="utf-8")
    cmd = Path(env["SYSTEMROOT"]) / "System32/cmd.exe"
    npm = root / "tool/node/npm.cmd"

    def run(*args):
        check(all(re.fullmatch(r"[A-Za-z0-9_.=/:-]+", arg) for arg in args), "test command is not a fixed local argument")
        line = f'"{cmd}" /d /v:off /s /c ""{npm}" {" ".join(args)}"'
        with subprocess.Popen(line, executable=str(cmd), cwd=work, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            try:
                stdout, stderr = p.communicate(timeout=100)
            except subprocess.TimeoutExpired:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/pid", str(p.pid), "/t", "/f"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
                raise AssertionError("disposable offline NPM invocation timed out") from None
        classify = {"guard": b"Safety stop" in stdout + stderr, "npm_error": b"npm error" in stderr.lower(),
                    "no_cache": b"ENOTCACHED" in stderr, "node_error": b"Error: Cannot find module" in stderr,
                    "stdout": bool(stdout)}
        check(p.returncode == 0, f"{who} {args[0]} failed rc={p.returncode}; fixed markers={classify}")
        return stdout.decode("utf-8", errors="strict").strip()

    cache = expected_cache
    run("install", "./fixture.tgz", *OFFLINE)
    lock = work / "package-lock.json"
    locked = lock.read_bytes()
    fields = json.loads(locked)["packages"]["node_modules/" + PACKAGE]
    check(fields["version"] == version and fields["integrity"] == integrity
          and fields["resolved"].startswith("file:"), f"{who} lockfile didn't identify its own exact tarball")

    def receipt():
        # The installed code consists of our single miniature module. Run the
        # owned check directly with the already pinned package executable.
        native = subprocess.run([str(root / "tool/node/node.exe"), "receipt.cjs"], cwd=work, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        check(native.returncode == 0, f"{who} could not load the installed portable fixture")
        output = json.loads(native.stdout.decode("utf-8", errors="strict"))
        check(Path(output["exe"]).resolve() == root / "tool/node/node.exe" and output["value"] == marker,
              f"{who} script used the wrong runtime or dependency content")

    receipt()
    run("ci", *OFFLINE)
    receipt()
    check(lock.read_bytes() == locked and archive.is_file() and cache.is_dir() and bool(digests(cache)),
          f"{who} ci mutated its lock or did not use its own real cache")
    print(f"PASS {who} offline npm install/ci: real local tarball integrity, same lockfile and package Node executed",
          flush=True)
    return lock, locked


def test(root, host, pipeline, original):
    host.mkdir()
    host_config = host / ".npmrc"
    host_text = b"tag=host-decoy\n"
    host_config.write_bytes(host_text)
    expected = {"codex": root / "home-runtime/.npmrc", "google": root / "antigravity/home/.npmrc"}
    settings = {who: f"tag={who}-proof\n".encode() for who in expected}
    for who,path in expected.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(settings[who])

    system = Path(os.environ["SystemRoot"]).resolve()
    safe = {"SYSTEMROOT","SYSTEMDRIVE","COMSPEC","WINDIR","PATHEXT","OS","PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS","LOCALAPPDATA","PROGRAMDATA","APPDATA"}
    base = {key.upper(): value for key,value in os.environ.items() if key.upper() in safe}
    base.update(SYSTEMROOT=str(system), COMSPEC=str(system / "System32/cmd.exe"),
                PATH=str(host) + os.pathsep + str(system / "System32"), NPM_CONFIG_USERCONFIG=str(host_config),
                HOME=str(host), USERPROFILE=str(host), TEMP=str(host), TMP=str(host),
                APPDATA=str(host), LOCALAPPDATA=str(host), PROGRAMDATA=str(host))
    codex_session = root / "tmp" / ("session-state-" + "a"*32)
    codex_cache = codex_session / "npm"
    google_root = root / "antigravity"
    google_cache = google_root / "cache/npm"
    google_session = google_root / "tmp" / ("a"*32)

    def initialized(home, roaming, local, program, session):
        # Normal launcher startup establishes these paths before npm.cmd
        # starts its Windows PowerShell bootstrap. Leave a stale npmrc
        # override to verify npm routes it back to the provider.
        values = {"HOME":home, "USERPROFILE":home, "APPDATA":roaming, "LOCALAPPDATA":local,
                  "PROGRAMDATA":program, "ALLUSERSPROFILE":program, "TEMP":session, "TMP":session, "TMPDIR":session}
        for folder in set(values.values()):
            folder.mkdir(parents=True, exist_ok=True)
        return {**base, **{key:str(folder) for key,folder in values.items()},
                "HOMEDRIVE":home.drive, "HOMEPATH":str(home)[len(home.drive):]}

    codex = dict(initialized(expected["codex"].parent, root/"appdata", root/"localappdata",
                             root/"programdata", codex_session),
                 CODEX_INSTALL_DIR=str(root), CODEX_HOME=str(root/"home"),
                 NPM_CONFIG_CACHE=str(codex_cache), XDG_CACHE_HOME=str(codex_session/"xdg-cache"))
    google = dict(initialized(expected["google"].parent, google_root/"appdata/roaming",
                              google_root/"appdata/local", google_root/"appdata/program", google_session),
                  ANTIGRAVITY_PORTABLE_ROOT=str(root), ANTIGRAVITY_PORTABLE_HOME=str(expected["google"].parent),
                  XDG_CACHE_HOME=str(google_root/"cache/xdg"))

    lock, first = install_case(root, host, root / "work/npm 離線驗收/Codex", codex, "codex", "1.0.1", codex_cache)
    first_cache = digests(codex_cache)
    install_case(root, host, root / "work/npm 離線驗收/Antigravity", google, "google", "1.0.2", google_cache)
    check(digests(codex_cache) == first_cache and lock.read_bytes() == first and
          {who: path.read_bytes() for who,path in expected.items()} == settings,
          "second provider changed the first provider cache, lock or either preference file")
    check(list(host.iterdir()) == [host_config] and host_config.read_bytes() == host_text,
          "package consumed or changed inherited host preferences")
    pipeline["assert_unchanged"](root, original)
    print("PASS both launcher-shaped profiles have genuinely separate cache/project state; "
          "host fixture and all packaged files unchanged", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable hosted Windows required")
    pipeline = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    with tempfile.TemporaryDirectory(prefix="portable-npm-offline-", dir=os.environ["RUNNER_TEMP"]) as folder:
        scratch = Path(folder).resolve()
        baseline, root, host = scratch / "original-public-release.zip", scratch / "AI Portable 離線依賴", scratch / "host"
        pipeline["download_baseline"](baseline)
        original = pipeline["stage_tree"](baseline, root)
        test(root, host, pipeline, original)
    check(not scratch.exists(), "owned dependency fixtures not reclaimed")
    print("PASS offline dependency proof reclaimed; no real project, registry token, candidate zip or artifact", flush=True)


if __name__ == "__main__":
    main()
