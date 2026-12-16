"""Real Windows launcher with a synthetic headless Google task and catalog."""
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
OLD_OWNER = "b6424b3b1994d26167f9744ae4a5687565da4e533f5f4b3d09a64cb3e3fa6bc1"
OLD = "bd3a3aaebcb2fa7db8107f8b48f0b8b5d6d3e55c"
NEW = "a815ea1002a531938e997d7f164826357e517864"
NEW_SHA = "12dea44c1d3502f51d5c567cd588e3907e62969e04da2f19ec2ceb11b47e0b03"
FIXTURE = "a831c727169b57edfc5ef8005019beeab7828e98"
CHANGES = json.loads(r'''[["            # A direct interactive resume should follow the same saved-model\n            # rules as the menu. Never query for a user-supplied override.\n            if interactive and not flags & {\"--model\", \"--effort\"}:","            # Every direct task that inherits a saved model follows the same\n            # catalog rules as the menu, including redirected/print tasks.\n            # Never query for a user-supplied model or effort override.\n            if position is None and not flags & {\"--model\", \"--effort\"}:"]]''')


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def candidate(raw):
    check(blob(raw) == OLD, "unexpected original dispatch adapter")
    text = raw.decode("utf-8")
    for before, after in CHANGES:
        check(text.count(before) == 1, "headless dispatcher anchor changed")
        text = text.replace(before, after, 1)
    data = text.encode("utf-8")
    check(blob(data) == NEW and item(data)["sha256"] == NEW_SHA, "exact candidate dispatch differs")
    return data


def trial(root, env, cmd, case, expected, *, extra=(), queries):
    profile = root / "antigravity/home"
    query_counter = profile / "synthetic-print-catalog.fixture"
    query_counter.unlink(missing_ok=True)
    prefs = profile / "menu.json"
    before = prefs.read_bytes()
    proc = subprocess.run([str(cmd), "/d", "/v:off", "/c", "启动AI.bat", "--antigravity",
                           *extra, "--print", "fixture-text"],
                          cwd=root, env=env, input=b"fixture-stdin\n",
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=85)
    read = query_counter.read_bytes() if query_counter.is_file() else b""
    check(proc.returncode == 0 and read == b"1" * queries and prefs.read_bytes() == before and
          b"FIXTURE_MANUAL_AUTH_READY" not in proc.stdout + proc.stderr and
          b"https://accounts.google.com/" not in proc.stdout + proc.stderr,
          f"headless BAT result/lookup/profile mismatch in {case}: rc={proc.returncode}, catalog_calls={len(read)}")
    counts = proc.stdout.count(b'{"model":')
    check(counts == 1 and json.loads(proc.stdout.strip()) == expected,
          f"headless stdout was not solely the stub result or reported mismatched launch flags in {case}")
    print(f"GOOGLE_HEADLESS {case} model={expected['model']!r} effort={expected['effort']!r} "
          f"catalog_calls={queries} stdin=preserved stdout=json settings=unchanged", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    repo = HERE.parents[2]
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(repo / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    stage["public_source"]("ci/ai-windows/fixture-agy.cs", FIXTURE)
    with tempfile.TemporaryDirectory(prefix="google-headless-saved-model-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        base = Path(tmp).resolve()
        stock, fixture, host = base / "原始包", base / "测试启动", base / "untouched-host"
        fixture.mkdir()
        host.mkdir()
        archive = base / "existing-public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, stock)
        archive.unlink()

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template),
                                             CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        product = stock / PRODUCT
        raw = product.read_bytes()
        check(owner() == OLD_OWNER and blob(raw) == OLD, "original source or inventory does not match")
        helpers["fixture"](fixture, host, official=False)
        target = fixture / PRODUCT
        target.write_bytes(raw)
        profile = fixture / "antigravity/home"
        profile.mkdir(parents=True, exist_ok=True)
        sentinel = profile / "synthetic-login.fixture"
        sentinel.write_bytes(b"fixture profile state, no credential")
        (profile / "synthetic-print-selector.fixture").touch()
        prefs = profile / "menu.json"
        opts = dict(model="fixture", effort="high", proxy="http://127.0.0.1:1080",
                    mode="", workspace=".", screen="default")
        prefs.write_bytes(json.dumps(opts).encode("utf-8"))
        cmd, env = helpers["CMD"], helpers["fixture_environment"](host)

        trial(fixture, env, cmd, "original_raw_legacy", {"model": "fixture", "effort": "high"}, queries=0)
        data = candidate(raw)
        target.write_bytes(data)
        product.write_bytes(data)
        files[PRODUCT] = item(data)
        trial(fixture, env, cmd, "verified_saved_tier", {"model": "fixture-high", "effort": ""}, queries=1)
        trial(fixture, env, cmd, "explicit_model", {"model": "fixture-explicit", "effort": ""}, queries=0,
              extra=("--model", "fixture-explicit"))
        trial(fixture, env, cmd, "explicit_effort", {"model": "", "effort": "low"}, queries=0,
              extra=("--effort", "low"))
        (profile / "synthetic-catalog-unavailable.fixture").touch()
        trial(fixture, env, cmd, "catalog_unavailable", {"model": "", "effort": ""}, queries=1)
        check(sentinel.read_bytes() == b"fixture profile state, no credential" and not list(host.iterdir()),
              "headless preferences test touched synthetic account or host")
        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (stock / n).read_bytes())
        (stock / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](stock, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=PRODUCT_FIX; true Windows dispatcher/runtime and synthetic headless account/catalog", flush=True)


if __name__ == "__main__":
    main()
