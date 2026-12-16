"""Trace an actual G preference to a new Google process and rejecting loopback."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import runpy
import socket
import tempfile
import threading

HERE = Path(__file__).resolve()
DEFAULT = "http://127.0.0.1:1080"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


@contextmanager
def menu(root, env, harness, shown, cp):
    with harness["Console"](root, env, columns=340, codepage=cp) as t:
        t.need("AI Portable")
        t.send("G")
        t.need("本地代理：" + (shown or "关闭"))
        t.need("保存默认模型")
        yield t
        t.send("0")
        t.need("AI Portable")
        t.send("0")
        t.finish()
        check(b"https://accounts.google.com/" not in t.text, "local settings began sign-in")


def select(t, value):
    t.send("1")
    t.need("本地代理（仅 Google CLI")
    t.send("1" if value is None else "2")
    if value is not None:
        t.need("端口或完整代理地址")
        t.send(value)
    t.need("已保存设置")
    t.need("回车=开始会话")


@contextmanager
def listener(family, ip, port):
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((ip, port))
        sock.listen(4)
        sock.settimeout(0.5)
        yield sock


def route(root, env, google, sock, marker):
    stop, sent, hit = (threading.Event() for _ in range(3))

    def reject():
        # Do not forward or read headers/codes. Reject at one protocol octet.
        while not stop.is_set():
            try:
                with sock.accept()[0] as conn:
                    conn.settimeout(1)
                    if conn.recv(1) == marker and sent.is_set():
                        hit.set()
            except TimeoutError:
                continue
            except OSError:
                break

    worker = threading.Thread(target=reject)
    worker.start()
    saved = os.environ.copy()
    try:
        os.environ.clear()
        os.environ.update(env)
        with google["console"](root, "login") as owned:
            # The preexisting harness submits one known-invalid test string and
            # declines retry. It never retrieves, uses, or prints any real code.
            google["reject_google"](owned, sent, hit)
    finally:
        os.environ.clear()
        os.environ.update(saved)
        stop.set()
        worker.join(3)
    check(hit.is_set() and not worker.is_alive(), "wrong local route or unreleased loopback")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    harness = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    google = runpy.run_path(str(HERE.with_name("google-proxy.py")))
    with tempfile.TemporaryDirectory(prefix="google-saved-proxy-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        archive, root, host = base / "existing-public.zip", base / "便携", base / "unrelated"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = harness["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        # The existing native probe validates AI_ROOT/RUNNER_TEMP before attaching.
        env.update(AI_ROOT=str(root), RUNNER_TEMP=str(base))
        env.update(HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1", NO_PROXY="*")
        pref = root / "antigravity/home/menu.json"
        check(not pref.exists(), "requires a clean portable profile")
        with listener(socket.AF_INET, "127.0.0.1", 1080) as sock:
            with menu(root, env, harness, "", 936) as t:
                select(t, "")
            first = json.loads(pref.read_bytes())
            check(first.get("proxy") == DEFAULT, "Enter did not save HTTP port 1080")
            route(root, env, google, sock, b"C")
        print("GOOGLE_SAVED_PROXY default=127.0.0.1:1080 selected_in=CP936 fresh_process=HTTP_GREETING", flush=True)
        with listener(socket.AF_INET6, "::1", 0) as sock:
            custom = f"socks5://[::1]:{sock.getsockname()[1]}"
            with menu(root, env, harness, DEFAULT, 950) as t:
                select(t, custom)
            check(json.loads(pref.read_bytes()) == {**first, "proxy": custom}, "custom address/other preferences")
            route(root, env, google, sock, b"\x05")
        print("GOOGLE_SAVED_PROXY custom=SOCKS5_IPV6 selected_in=CP950 fresh_process=SOCKS5_GREETING", flush=True)
        with menu(root, env, harness, custom, 950) as t:
            select(t, None)
        check(json.loads(pref.read_bytes()) == {**first, "proxy": "", "proxy_last": custom}, "off did not preserve the dormant address and unrelated preferences")
        with menu(root, env, harness, "", 950) as t:
            t.need("回车=开始会话")
        print("GOOGLE_SAVED_PROXY off=VISIBLE_AFTER_REOPEN no_network_in_off_case=True", flush=True)
        gemini = root / "antigravity/home/.gemini"
        check(not list(gemini.rglob("*oauth-token*")) and not list(host.iterdir())
              and not harness["held"](root / ".antigravity.instance.lock"), "token, host write or retained lock")
        stage["assert_unchanged"](root, files)
        print("RESULT=NATIVE_GOOGLE_SAVED_PROXY_ROUTE; no account, forwarding or private inputs", flush=True)


if __name__ == "__main__":
    main()
