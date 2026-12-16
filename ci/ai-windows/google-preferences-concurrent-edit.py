"""Windows G settings: a newly edited saved profile must not be overwritten by a stale menu."""
import json
import os
from pathlib import Path
import runpy
import tempfile


HERE = Path(__file__).resolve()
PROXY = "http://127.0.0.1:1080"
STALE = "[AGY-PREFS-CHANGED]"
DEFAULT = {"model": "", "effort": "", "mode": "", "proxy": "", "workspace": ".", "screen": "always"}
EXTERNAL = dict(DEFAULT, workspace="另一專案", screen="default")


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def open_g(console, saved):
    console.need("AI Portable")
    console.send("G")
    console.need("回车=开始会话" if saved else "请先保存设置（D=保存默认）")


def choose_proxy(console):
    console.send("1")
    console.need("本地代理（仅")
    console.send("2")
    console.need("端口或完整代理地址")
    console.send("")


def close_g(console):
    console.send("0")
    console.need("AI Portable")
    console.send("0")
    console.finish()
    check(b"accounts.google.com/" not in console.text and b"FIXTURE_MANUAL_AUTH" not in console.text
          and b"FIXTURE_SESSION" not in console.text, "editing settings unexpectedly reached the account or CLI")


def verify(root, host, h, *, before=False):
    env = h["fixture_environment"](host)
    profile = root / "antigravity/home"
    profile.mkdir(parents=True, exist_ok=True)
    project = root / "work" / EXTERNAL["workspace"]
    project.mkdir(parents=True, exist_ok=True)
    prefs = profile / "menu.json"
    default = json.dumps(DEFAULT, ensure_ascii=False, indent=1).encode()
    external = json.dumps(EXTERNAL, ensure_ascii=False, indent=1).encode()

    def assert_released():
        check(not h["held"](root / ".antigravity.instance.lock"),
              "closing the settings window did not release its package lock")
        check(not list(profile.glob(".menu-*.tmp")) and not any((root / "antigravity/tmp").iterdir()),
              "settings close left a temporary write or session directory")
        check(not any(p.is_file() for p in host.rglob("*")) and not (root / "home/auth-browser.json").exists()
              and not (root / "home/auth-account-json.json").exists(),
              "editing Google settings wrote a file into host or Codex account state")

    def concurrent(which):
        if which == "saved":
            prefs.write_bytes(default)
        else:
            prefs.unlink(missing_ok=True)
        with h["Console"](root, env, columns=120, codepage=950) as terminal:
            open_g(terminal, which == "saved")
            # The second writer owns only this fixture and writes an ordinary
            # file while G is waiting for input, not through another launcher.
            prefs.write_bytes(external)
            choose_proxy(terminal)
            name, _ = terminal.need_one(("已保存设置。", STALE))
            observed = prefs.read_bytes()
            if before:
                check(name == "已保存设置。" and json.loads(observed) == dict(DEFAULT, proxy=PROXY),
                      "the original stale-write behavior was not reproduced")
            else:
                check(name == STALE and observed == external, "stale menu overwrote newer Google settings")
            terminal.need("回车=开始会话" if which == "saved" or before else "请先保存设置（D=保存默认）")
            close_g(terminal)
        assert_released()
        print(f"PREF_WRITE {which} stale_overwrite={before} outside_settings_byte_exact={not before}", flush=True)

    concurrent("saved")
    if before:
        return
    concurrent("first-open")
    with h["Console"](root, env, columns=120, codepage=950) as terminal:
        open_g(terminal, True)
        choose_proxy(terminal)
        terminal.need("已保存设置。")
        terminal.need("回车=开始会话")
        close_g(terminal)
    check(json.loads(prefs.read_bytes()) == dict(EXTERNAL, proxy=PROXY), "reopen did not preserve the new project's other fields")
    assert_released()

    # A deliberately damaged synthetic settings file already offers explicit
    # recovery through G. The new check must not block that deliberate save.
    prefs.write_bytes(b'{"model":')
    with h["Console"](root, env, columns=120, codepage=950) as terminal:
        open_g(terminal, False)
        terminal.send("D")
        terminal.need("已保存设置。")
        terminal.need("回车=开始会话")
        close_g(terminal)
    check(json.loads(prefs.read_bytes()) == DEFAULT, "explicit repair of an unchanged malformed profile failed")
    assert_released()
    print("PASS reopen saves just the requested proxy; explicit bad-file recovery still saves defaults", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    h = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    with tempfile.TemporaryDirectory(prefix="ai-agy-pref-conflict-", dir=os.environ["RUNNER_TEMP"]) as tmp:
        parent = Path(tmp).resolve()
        root, host = parent / "AI Portable", parent / "fake-host"
        root.mkdir()
        host.mkdir()
        h["fixture"](root, host, official=False)
        verify(root, host, h)


if __name__ == "__main__":
    main()
