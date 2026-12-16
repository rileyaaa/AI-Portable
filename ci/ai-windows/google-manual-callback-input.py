"""Observe manual input of two inert redirect-shaped strings in real Google CLI."""
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve()
# Not a Google URL, issued code, real OAuth state, or authorization response.
# Neither URI is opened. The only network fixture rejects loopback CONNECT.
ORIGIN = "http://127.0.0.1:1/portable-test-callback"
MISSING = "portable-test-input-marker-missing"
PRESENT = "portable-test-input-marker-present"
CASES = (
    (936, "callback-without-code", ORIGIN + "?scratch=" + MISSING),
    (950, "callback-with-inert-code", ORIGIN + "?code=" + PRESENT + "&state=inert-test-state"),
)


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def test(root, host, launcher, auth, source, cp, label, synthetic_uri):
    conf = root / "antigravity/home/menu.json"
    lock = root / ".antigravity.instance.lock"
    env = launcher["fixture_environment"](host)
    env.pop("OPENAI_API_KEY", None)
    with auth["rejecting_proxy"]() as (proxy, sent, hit):
        state = {"model": "", "effort": "", "mode": "", "proxy": proxy, "workspace": ".", "screen": "always"}
        conf.write_bytes(json.dumps(state).encode())
        with launcher["Console"](root, env, columns=512, codepage=cp) as console:
            console.need("AI Portable")
            console.send("2")
            console.need("复制下方完整网址")
            console.need("不回显字符")
            auth["wait_current_attempt"](console, launcher, source)
            check(launcher["held"](lock), "expected native manual login to own the lock")
            sent.set()
            console.send(synthetic_uri)
            console.need("[AGY-AUTH-EXIT]", timeout=65)
            console.need("重新获取授权网址")
            with console.cv:
                captured = bytes(console.text[console.mark:])
            hidden = all(marker.encode() not in captured for marker in (MISSING, PRESENT))
            check("复制下方完整网址".encode() not in captured, "failed input started a second authorization unprompted")
            observed = hit.is_set()
            console.send("")  # decline another authorization
            console.need("需要代理才能登录")
            console.need("回车=开始会话")
            console.send("0")
            console.need("AI Portable")
            console.send("0")
            console.finish()
            check(all(marker.encode() not in console.text for marker in (MISSING, PRESENT)) == hidden,
                  "late console output changed the masking classification")
        check(json.loads(conf.read_bytes()) == state and not launcher["held"](lock)
              and not list(conf.parent.rglob("*oauth-token*")),
              "an inert redirect unexpectedly changed saved account state")
        print(f"AGY_CALLBACK_FIXTURE cp={cp} case={label} rejecting_proxy_reached={observed} "
              f"input_hidden={hidden} explicit_retry_only=True remained_signed_out=True", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    launcher = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    auth = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    source = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="portable-google-callback-masking-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive = base / "便携", base / "existing-public.zip"
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        conf = root / "antigravity/home/menu.json"
        conf.parent.mkdir(parents=True, exist_ok=True)
        check(not conf.exists(), "initial clean Google profile required")
        for cp, label, uri in CASES:
            host = base / str(cp)
            host.mkdir()
            test(root, host, launcher, auth, source, cp, label, uri)
            check(not list(host.iterdir()), "the tested auth path wrote into the fixture host home")
        stage["assert_unchanged"](root, files)
    print("RESULT=REAL_GOOGLE_MANUAL_REDIRECT_OBSERVATION; no real auth or forwarding", flush=True)


if __name__ == "__main__":
    main()
