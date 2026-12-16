"""The Antigravity proxy switch should not make users retype a custom address."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import socket
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve()
PRODUCT = "tool/antigravity/menu.py"
OLD = "2b85a03105c020b0c6fa1bbe0252251e78bd62e3"
NEW = "71d536e46735377c25f564923e821d6d08df5fd4"
PATCHES = [["    screen: str = \"always\"\n\n    def validate(self):","    screen: str = \"always\"\n    proxy_last: str = \"\"\n\n    def validate(self):"],["        if self.proxy:\n            try:\n                valid = re.fullmatch(r\"(?:https?|socks5)://(?:\\[[0-9a-fA-F:]+\\]|[a-zA-Z0-9.-]+):[0-9]+\",\n                                     self.proxy) and urlsplit(self.proxy).port\n            except ValueError:\n                valid = False\n            if not valid:\n                raise PortableError(\"代理应为 http、https 或 socks5 的 主机:端口。\")\n        return self\n","        for proxy in (self.proxy, self.proxy_last):\n            if not proxy:\n                continue\n            try:\n                valid = re.fullmatch(r\"(?:https?|socks5)://(?:\\[[0-9a-fA-F:]+\\]|[a-zA-Z0-9.-]+):[0-9]+\",\n                                     proxy) and urlsplit(proxy).port\n            except ValueError:\n                valid = False\n            if not valid:\n                raise PortableError(\"代理应为 http、https 或 socks5 的 主机:端口。\")\n        return self\n\n    def with_proxy(self, value):\n        # An inactive address is only a menu convenience, never native routing.\n        return replace(self, proxy=value, proxy_last=\"\" if value else self.proxy or self.proxy_last)\n"],["(set(asdict(prefs)) - {\"screen\"}) <= content.keys()","(set(asdict(prefs)) - {\"screen\", \"proxy_last\"}) <= content.keys()"],["                json.dump(asdict(self), stream, ensure_ascii=False, indent=2)\n","                fields = asdict(self)\n                if not self.proxy_last:\n                    fields.pop(\"proxy_last\")\n                json.dump(fields, stream, ensure_ascii=False, indent=2)\n"],["        old = self.prefs.proxy\n        labels = [\"关闭\", \"开启本机代理（默认 127.0.0.1:1080，可修改）\"]\n        if old:\n            labels.append(\"使用上次的代理：\" + old)\n        choice = numbered(\"本地代理（仅 Google CLI 和支持代理的子进程）\", labels,\n                          default=3 if old else 1)\n","        old = self.prefs.proxy or self.prefs.proxy_last\n        labels = [\"关闭\", \"开启本机代理（默认 127.0.0.1:1080，可修改）\"]\n        if old:\n            labels.append(\"使用上次的代理：\" + old)\n        choice = numbered(\"本地代理（仅 Google CLI 和支持代理的子进程）\", labels,\n                          default=3 if self.prefs.proxy else 1)\n"],["                                          screen=self.prefs.screen))\n","                                          screen=self.prefs.screen, proxy_last=self.prefs.proxy_last))\n"],["                    self.save(replace(self.prefs, proxy=self.proxy_choice()))\n","                    self.save(self.prefs.with_proxy(self.proxy_choice()))\n"],["                    self.save(replace(prefs, proxy=self.proxy_choice()))\n","                    self.save(prefs.with_proxy(self.proxy_choice()))\n"]]
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def item(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def disable(ui):
    ui.send("1")
    ui.need("本地代理（仅 Google CLI")
    ui.send("1")
    ui.need("已保存设置")
    ui.need("回车=开始会话")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    harness = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    proxy = runpy.run_path(str(HERE.with_name("google-saved-proxy-native-route.py")))
    google = runpy.run_path(str(HERE.with_name("google-proxy.py")))
    pack = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with tempfile.TemporaryDirectory(prefix="google-remember-proxy-", dir=os.environ["RUNNER_TEMP"]) as d:
        base = Path(d).resolve()
        root, archive, host = base / "候選", base / "existing-public.zip", base / "unrelated"
        host.mkdir()
        env = harness["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        env.update(AI_ROOT=str(root), RUNNER_TEMP=str(base), HTTPS_PROXY="http://127.0.0.1:1",
                   ALL_PROXY="http://127.0.0.1:1", NO_PROXY="*")
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        home = root / "antigravity/home"
        prefs = home / "menu.json"
        home.mkdir(parents=True, exist_ok=True)
        with proxy["listener"](socket.AF_INET6, "::1", 0) as sock:
            custom = f"socks5://[::1]:{sock.getsockname()[1]}"
            original = {"model": "", "effort": "", "mode": "plan", "workspace": ".", "screen": "default",
                        "proxy": custom}
            original_raw = json.dumps(original).encode("utf-8")
            prefs.write_bytes(original_raw)
            with proxy["menu"](root, env, harness, custom, 936) as ui:
                disable(ui)
            check(json.loads(prefs.read_bytes()) == {**original, "proxy": ""}, "baseline should lose custom proxy")
            with proxy["menu"](root, env, harness, "", 936) as ui:
                ui.send("1")
                ui.need("请选择（回车=1，0=返回）")
                check("使用上次的代理".encode() not in ui.text, "old picker unexpectedly remembered a disabled address")
                ui.send("0")
                ui.need("回车=开始会话")
            print("AGY_REUSE_PROXY baseline=CP936 disabled_custom_address_lost_on_reopen", flush=True)

            product = root / PRODUCT
            data = product.read_bytes()
            check(blob(data) == OLD, "wrong baseline adapter")
            for a, b in PATCHES:
                a, b = a.encode(), b.encode()
                check(data.count(a) == 1, "candidate source anchor differs")
                data = data.replace(a, b, 1)
            check(blob(data) == NEW, "wrong candidate adapter")
            product.write_bytes(data)
            files[PRODUCT] = item(data)
            prefs.write_bytes(original_raw)
            inactive = {**original, "proxy": "", "proxy_last": custom}
            with proxy["menu"](root, env, harness, custom, 950) as ui:
                disable(ui)
            check(json.loads(prefs.read_bytes()) == inactive, "off selection did not preserve dormant address")
            source = runpy.run_path(str(product))
            with patch.dict(os.environ, env, clear=True):
                shadow = source["Session"](root, home, root / "work")
                child = shadow.environment()
            check(shadow.saved and not any("proxy" in key.casefold() for key in child),
                  "remembered address or inherited proxy was applied to a disabled session")
            with proxy["menu"](root, env, harness, "", 950) as ui:
                ui.send("D")
                ui.need("已保存设置")
                ui.need("回车=开始会话")
            inactive["mode"] = ""
            check(json.loads(prefs.read_bytes()) == inactive, "restore defaults changed dormant proxy or unrelated prefs")
            print("AGY_REUSE_PROXY candidate=CP950 off_after_restart_and_reset_does_not_export_any_proxy", flush=True)

            with proxy["menu"](root, env, harness, "", 936) as ui:
                ui.send("1")
                ui.need("3) 使用上次的代理：")
                ui.need("请选择（回车=1，0=返回）")
                ui.send("")
                ui.need("已保存设置")
                ui.need("回车=开始会话")
                check(json.loads(prefs.read_bytes()) == inactive, "Enter enabled the remembered proxy")
                ui.send("1")
                ui.need("3) 使用上次的代理：")
                ui.send("3")
                ui.need("已保存设置")
                ui.need("回车=开始会话")
            active = {**original, "mode": ""}
            check(json.loads(prefs.read_bytes()) == active, "explicit selection did not reactivate the same custom address")
            # New condition: a fresh pinned Google process obtains the address
            # from the restored slot, not from new entry or ambient variables.
            # Accept only a SOCKS greeting from the official program and never forward.
            proxy["route"](root, env, google, sock, b"\x05")
            print("AGY_REUSE_PROXY candidate=CP936 explicit_restore_no_retyping_native_SOCKS5_greeting", flush=True)
        check(not list(host.iterdir()) and not list(home.rglob("*oauth-token*"))
              and not harness["held"](root / ".antigravity.instance.lock"),
              "unexpected writes, credentials or retained lock")
        owner = pack["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})
        rendered = pack["render_cleaner"]({k: v for k, v in files.items() if k != CLEANER},
                                          lambda k: template if k == CLEANER else (root / k).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={NEW} sha256={files[PRODUCT]['sha256']}", flush=True)
        print(f"PINS owner={owner} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
    print("RESULT=GOOGLE_RESTORE_PROXY_AFTER_OFF; Windows BAT and official agy observing private nonforwarding loopback only",
          flush=True)


if __name__ == "__main__":
    main()
