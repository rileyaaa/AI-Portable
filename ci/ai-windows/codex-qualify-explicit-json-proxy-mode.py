"""Real Windows, normal explicit JSON-account startup, test-owned inert snapshots."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import socketserver
import subprocess
import tempfile
import threading


HERE = Path(__file__).resolve()
PRODUCT = "run-codex.ps1"
CLEANER = "清理缓存.ps1"
CHERRY = "Version_History/AI_API_Get_Models_Cherry_Rules.bat"
OLD_OWNER = "8169cb12d2e5d9ee21f8c7c042c28f7d83849bd4ec047a22e2c03c719a828e2d"
OLD = "b963bae75f34b2da0e38b27853619b581d4e4c1f"
NEW = "8005db9c92649b1007a3fb4319e39da3728b0e57"
EDITS = json.loads(r'''[["        \"account_json\" {\r\n            if ((Test-CodexLogoutBlocked 'account_json') -or -not (Test-CodexAuthFile $AccountJsonAuthPath -RequireChatGpt)) {\r\n                Write-Host \"命令行账号 JSON 模式缺少有效凭证：$AccountJsonAuthPath\" -ForegroundColor Red\r\n                exit 1\r\n            }\r\n            Start-CodexAuthTransition","        \"account_json\" {\r\n            if ((Test-CodexLogoutBlocked 'account_json') -or -not (Test-CodexAuthFile $AccountJsonAuthPath -RequireChatGpt)) {\r\n                Write-Host \"命令行账号 JSON 模式缺少有效凭证：$AccountJsonAuthPath\" -ForegroundColor Red\r\n                exit 1\r\n            }\r\n            # Bad network settings must not select a different local account\r\n            # or leave a recovery marker when no Codex process will start.\r\n            $loginJsonProxyMode = ([string]$env:CODEX_LOGIN_JSON_PROXY_MODE).Trim().ToLowerInvariant()\r\n            if ($loginJsonProxyMode -notin @('', 'auto', 'direct', 'proxy')) {\r\n                Write-Host 'CODEX_LOGIN_JSON_PROXY_MODE 只支持 auto / direct / proxy；本次未切换账号。[CODEX-JSON-PROXY-MODE]' -ForegroundColor Red\r\n                exit 1\r\n            }\r\n            Start-CodexAuthTransition"],["            $loginJsonProxyMode = [string]$env:CODEX_LOGIN_JSON_PROXY_MODE\r\n            if (-not [string]::IsNullOrWhiteSpace($loginJsonProxyMode)) {\r\n                $loginJsonProxyMode = $loginJsonProxyMode.Trim().ToLowerInvariant()\r\n                if ($loginJsonProxyMode -eq \"proxy\") { $env:CODEX_PROXY_ENABLED = \"true\" }\r\n                elseif ($loginJsonProxyMode -eq \"direct\") { $env:CODEX_PROXY_ENABLED = \"false\" }\r\n                elseif ($loginJsonProxyMode -ne \"auto\") { Write-Host \"CODEX_LOGIN_JSON_PROXY_MODE 只支持 auto / direct / proxy：$loginJsonProxyMode\" -ForegroundColor Red; exit 1 }\r\n            }","            if ($loginJsonProxyMode -eq \"proxy\") { $env:CODEX_PROXY_ENABLED = \"true\" }\r\n            elseif ($loginJsonProxyMode -eq \"direct\") { $env:CODEX_PROXY_ENABLED = \"false\" }"]]''')
PENDING = "auth-transition.block"
MARKER = "invalid-setting-fixture"


def check(ok, note):
    if not ok:
        raise AssertionError(note)


def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def item(raw):
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def scratch_auth(label):
    return json.dumps({"auth_mode": "chatgpt", "tokens": {"access_token": "inert-only-" + label,
                       "refresh_token": "inert-fixture-" + label}}).encode("ascii")


class BlockEverything(socketserver.BaseRequestHandler):
    def handle(self):
        # Never forward, resolve or archive credentials/body; a closed loopback
        # endpoint is enough for the test of this offline native command.
        self.server.attempted.set()
        self.request.close()


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    packer = runpy.run_path(str(HERE.parents[2] / "tool/package-release.py"))
    template = stage["public_source"](CLEANER, stage["TEMPLATE_BLOB"])
    with (tempfile.TemporaryDirectory(prefix="codex-json-network-setting-before-auth-", dir=os.environ["RUNNER_TEMP"]) as temp,
          socketserver.TCPServer(("127.0.0.1", 0), BlockEverything) as reject):
        base = Path(temp).resolve()
        root, host, archive = base / "便携包", base / "unrelated", base / "public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        env = helpers["fixture_environment"](host)
        env.pop("OPENAI_API_KEY", None)
        home = root / "home"
        launcher = root / PRODUCT
        prefs = root / "env.local.ps1"
        prior = {"auth.json": scratch_auth("browser"), "auth-browser.json": scratch_auth("browser"),
                 "auth-account-json.json": scratch_auth("imported"), "mode": b"browser"}
        check(not any((home / name).exists() for name in (*prior, PENDING)) and not prefs.exists(),
              "fixture unexpectedly has account state")
        old = launcher.read_bytes()
        check(blob(old) == OLD, "previous root launcher is not the exact public object")

        def owner():
            return packer["owner_inventory"]({**files, CLEANER: item(template), CHERRY: {"git_blob": "HEAD:" + CHERRY}})

        check(owner() == OLD_OWNER, "initial pre-test inventory differs")

        def write_state(state):
            for name, data in state.items():
                (home / name).write_bytes(data)

        def same_state(state):
            return all((home / name).read_bytes() == raw for name, raw in state.items())

        def options(value):
            # Existing public environment knobs; only allow the test-owned
            # loopback proxy where any accidental transport cannot leave.
            config = dict(OPENAI_API_KEY="inert-api-key-fixture", CODEX_PROVIDER_MODE="custom_provider",
                          CODEX_BASE_URL="http://127.0.0.1:1/v1", CODEX_AUTH_MODE="menu",
                          CODEX_MODEL="gpt-6.2-sol", CODEX_PROXY_ENABLED="true", CODEX_PROXY_PROTOCOL="http",
                          CODEX_PROXY_HOST="127.0.0.1", CODEX_PROXY_PORT=str(reject.server_address[1]),
                          CODEX_LOGIN_JSON_PROXY_MODE=value, CODEX_DISABLE_APPS="true",
                          CODEX_ENABLE_PLUGINS="false", CODEX_STARTUP_INTERACTIVE="false")
            prefs.write_bytes("".join(f'$env:{k}="{v}"\r\n' for k, v in config.items()).encode("ascii"))

        def invoke(mode, *argv):
            child = subprocess.run([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--codex",
                                    "--portable-auth=" + mode, *argv], cwd=root, env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=95)
            return child.returncode, child.stdout

        reject.attempted = threading.Event()
        job = threading.Thread(target=reject.serve_forever, daemon=True)
        job.start()
        try:
            write_state(prior)
            options(MARKER)
            rc, output = invoke("account_json", "completion", "powershell")
            check(rc == 1 and b"CODEX_LOGIN_JSON_PROXY_MODE" in output and
                  (home / PENDING).is_file() and (home / "auth.json").read_bytes() == prior["auth-account-json.json"] and
                  (home / "mode").read_bytes() == prior["mode"] and not reject.attempted.is_set(),
                  f"before startup did not reach proxy validation and active switch: rc={rc}, "
                  f"diagnostic={b'CODEX_LOGIN_JSON_PROXY_MODE' in output}, pending={(home / PENDING).is_file()}")
            print("CODEX_BAD_JSON_PROXY before=reject_after_swap pending_auth=True previous_mode_stale=True", flush=True)
            (home / PENDING).unlink()  # only our own disruption in the disposable public copy
            write_state(prior)

            text = old.decode("utf-8")
            for before, after in EDITS:
                check(text.count(before) == 1, "reviewed anchor changed")
                text = text.replace(before, after, 1)
            data = text.encode("utf-8")
            check(blob(data) == NEW, "candidate hash differs")
            launcher.write_bytes(data)
            files[PRODUCT] = item(data)

            for mode, state in (
                ("account_json", prior),
                ("last", {**prior, "auth.json": prior["auth-account-json.json"], "mode": b"account_json"}),
            ):
                write_state(state)
                rc, output = invoke(mode, "completion", "powershell")
                check(rc == 1 and b"[CODEX-JSON-PROXY-MODE]" in output and MARKER.encode() not in output and
                      same_state(state) and not (home / PENDING).exists() and
                      not list(home.glob("auth.json.invalid-transition-*")) and not reject.attempted.is_set(),
                      f"invalid JSON proxy must preserve active and saved state: {mode}")
                print(f"CODEX_BAD_JSON_PROXY after={mode} reject_before_swap active_and_snapshots=unchanged no_pending=True", flush=True)

            write_state(prior)
            options("PrOxY")
            rc, output = invoke("account_json", "completion", "powershell")
            completion_seen = b"Register-ArgumentCompleter" in output
            check(rc == 0 and completion_seen and (home / "mode").read_bytes() == b"account_json" and
                  (home / "auth.json").read_bytes() == prior["auth-account-json.json"] and
                  (home / "auth-account-json.json").read_bytes() == prior["auth-account-json.json"] and
                  (home / "auth-browser.json").read_bytes() == prior["auth-browser.json"] and
                  not (home / PENDING).exists() and not list(home.glob("auth.json.invalid-transition-*")) and
                  not reject.attempted.is_set() and not list(host.iterdir()),
                  f"correcting mode did not reach official offline completion without account/transport side effects: rc={rc}, "
                  f"completion_seen={completion_seen}, proxy_hits={reject.attempted.is_set()}")
            print("CODEX_BAD_JSON_PROXY corrected=proxy native_powershell_completion=True account_switch_completed=True network=none "
                  "other_snapshot_unchanged=True host_unchanged=True", flush=True)
        finally:
            reject.shutdown()
            job.join(timeout=10)

        rendered = packer["render_cleaner"]({n: v for n, v in files.items() if n != CLEANER},
                                           lambda n: template if n == CLEANER else (root / n).read_bytes())
        (root / CLEANER).write_bytes(rendered)
        files[CLEANER] = item(rendered)
        tree = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        stage["assert_unchanged"](root, files)
        print(f"CANDIDATE member={PRODUCT} git={blob(data)} sha256={item(data)['sha256']}", flush=True)
        print(f"PINS owner={owner()} tree={tree} cleaner={item(rendered)['sha256']}", flush=True)
        print("RESULT=CODEX_JSON_PROXY_PREFLIGHT; native Windows offline completion, inert snapshots only")


if __name__ == "__main__":
    main()
