"""Identify exact safe official diagnostics for an ordinary Windows EOF vs a denied exchange."""
import json
import os
from pathlib import Path
import re
import runpy
import tempfile

HERE = Path(__file__).resolve()


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def diagnose(ui, probe, kind):
    with ui.cv:
        tail = bytes(ui.text[ui.mark:])
    clean = probe["visible_bytes"](tail).replace(b"\r", b"\n")
    words = clean.lower()
    # The slot contained no credential; nevertheless expose only an ASCII
    # EOF diagnostic of limited character shape, never the transcript or URLs.
    lines = [line.strip() for line in clean.splitlines()
             if re.fullmatch(rb"[a-zA-Z .,'():!_-]{3,120}", line.strip())
             and b"eof" in line.lower() and b"http" not in line.lower()]
    print(f"AGY_AUTH_DIAGNOSTIC kind={kind} eof_word={bool(re.search(rb'\beof\b', words))} "
          f"rejected_hint={b'403' in words or b'forbidden' in words} safe_eof_count={len(lines)}", flush=True)
    for line in lines:
        print("AGY_AUTH_FIXED_EOF " + line.decode("ascii"), flush=True)
    # EOF was the only key of the first attempt, and the second attempt used a
    # fixture marker with a no-forward proxy. Print only bounded English error
    # prose, not a typed value, retry URL, callback path, or other transcript.
    allowed = re.compile(rb"[a-zA-Z ,.'():!?_\[\]-]{3,110}")
    suspects = re.compile(rb"auth|cancel|failure|failed|error|code|input|read|closed|unexpected|signin|sign in", re.I)
    for index, line in enumerate(clean.splitlines()):
        line = line.strip()
        if index >= 12:
            break
        if allowed.fullmatch(line) and suspects.search(line) and not re.search(rb"http|token|password|credential|fixture", line, re.I):
            print(f"AGY_AUTH_OBSERVED_REASON {kind} {line.decode('ascii')}", flush=True)
    reason = re.search("代码 (-?[0-9]+)".encode("utf-8"), clean)
    print(f"AGY_AUTH_EXIT_CODE {kind} {reason.group(1).decode('ascii') if reason else 'not_read'}", flush=True)
    return bool(lines)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "owned Windows runner only")
    win = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    retry = runpy.run_path(str(HERE.with_name("google-retry-rejected.py")))
    probe = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="agy-auth-diagnostic-shape-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, host = base / "負例", base / "unrelated"
        root.mkdir()
        host.mkdir()
        win["fixture"](root, host, official=True)
        env = win["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        with retry["rejecting_proxy"]() as (proxy, sent, hit):
            prefs = root / "antigravity/home/menu.json"
            prefs.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps({"model": "", "effort": "", "mode": "", "proxy": proxy,
                              "workspace": ".", "screen": "default"}).encode()
            prefs.write_bytes(raw)
            with win["Console"](root, env, columns=512, codepage=950) as ui:
                ui.need("AI Portable")
                ui.send("2")
                ui.need("复制下方完整网址")
                retry["wait_current_attempt"](ui, win, probe)
                sent.set()
                ui.send("\x1a")
                ui.need("[AGY-AUTH-EXIT]")
                ui.need("重新获取授权网址")
                eof = diagnose(ui, probe, "EOF")
                check(not hit.is_set(), "ordinary EOF submitted an exchange")
                ui.send("R")
                ui.need("复制下方完整网址")
                retry["wait_current_attempt"](ui, win, probe)
                ui.send(retry["MARKER"])
                check(hit.wait(35), "no bounded local rejection for invalid placeholder")
                ui.need("[AGY-AUTH-EXIT]")
                ui.need("重新获取授权网址")
                denied = diagnose(ui, probe, "LOCAL_REJECT")
                ui.send("")
                ui.need("Google 设置")
                ui.send("0")
                ui.need("AI Portable")
                ui.send("0")
                ui.finish()
            check(not win["held"](root / ".antigravity.instance.lock") and prefs.read_bytes() == raw
                  and not list(prefs.parent.rglob("*oauth-token*")) and not list(host.iterdir()),
                  "profile or outside host changed unexpectedly")
            print(f"RESULT=AGY_AUTH_DIAGNOSTIC_SHAPE exact_eof_only={eof and not denied}; no usable credential or proxy forwarding",
                  flush=True)


if __name__ == "__main__":
    main()
