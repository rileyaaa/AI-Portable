"""Change Google proxy while a real Codex TUI holds the same portable package."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

HERE = Path(__file__).resolve()
MODEL = "isolated-codex-loopback-model"


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def wait_unlock(helpers, path):
    end = time.monotonic() + 18
    while helpers["held"](path) and time.monotonic() < end:
        time.sleep(.18)
    check(not helpers["held"](path), "only the closed provider should release its lock")


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "disposable Windows runner only")
    stage = runpy.run_path(str(HERE.with_name("public-full-tree.py")))
    helpers = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    servers = runpy.run_path(str(HERE.with_name("codex-interactive-api.py")))
    auth = runpy.run_path(str(HERE.with_name("login-probe.py")))
    with tempfile.TemporaryDirectory(prefix="portable-provider-live-proxy-", dir=os.environ["RUNNER_TEMP"]) as temp:
        base = Path(temp).resolve()
        root, host, archive = base / "便携", base / "unrelated", base / "existing-public.zip"
        host.mkdir()
        stage["download_baseline"](archive)
        files = stage["stage_tree"](archive, root)
        archive.unlink()
        native_proxy = servers["closed_model_service"]
        with native_proxy() as (model_url, model_posts), native_proxy() as (proxy_a, proxy_a_posts), \
                native_proxy() as (proxy_b, proxy_b_posts):
            a_port, b_port = urlsplit(proxy_a).port, urlsplit(proxy_b).port
            a, b = f"http://127.0.0.1:{a_port}", f"http://127.0.0.1:{b_port}"
            check(a != b, "fixture requires isolated provider addresses")
            local = root / "env.local.ps1"
            local_config = {
                "OPENAI_API_KEY": "test-only-inert-marker-dual-proxy", "CODEX_AUTH_MODE": "api",
                "CODEX_MODEL": MODEL, "CODEX_PROVIDER_MODE": "custom_provider", "CODEX_BASE_URL": model_url,
                "CODEX_STARTUP_INTERACTIVE": "false", "CODEX_DISABLE_WEBSOCKET": "true",
                "CODEX_PROXY_ENABLED": "true", "CODEX_PROXY_PROTOCOL": "http",
                "CODEX_PROXY_HOST": "127.0.0.1", "CODEX_PROXY_PORT": str(a_port),
                "CODEX_ENABLE_PLUGINS": "false", "CODEX_DISABLE_APPS": "true",
            }
            local_bytes = "".join(f'$env:{n}="{v}"\n' for n, v in local_config.items()).encode()
            local.write_bytes(local_bytes)
            cfg = root / "home/config.toml"
            google_prefs = root / "antigravity/home/menu.json"
            codex_lock = root / ".codex-portable.instance.lock"
            google_lock = root / ".antigravity.instance.lock"
            check(not google_prefs.exists(), "the fixture doesn't have a pre-existing Google configuration")
            env = helpers["fixture_environment"](host)
            env.pop("OPENAI_API_KEY", None)
            env.update(HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                       ALL_PROXY="http://127.0.0.1:1", NO_PROXY="*")
            with helpers["Console"](root, env, columns=440, codepage=950) as codex:
                codex.need("AI Portable")
                codex.send("1")
                codex.need("Codex Portable 严格便携模式已启动", timeout=70)
                codex.need(a)
                codex.need("0.177.3", timeout=45)
                original = cfg.read_bytes()
                expected = tomllib.loads(original.decode("utf-8-sig"))
                live = expected["model_providers"][expected["model_provider"]]
                check(expected["model"] == MODEL and live["base_url"] == model_url
                      and not helpers["held"](google_lock) and helpers["held"](codex_lock),
                      "original Codex TUI/configuration is not active")
                def snapshot(label):
                    current = cfg.read_bytes()
                    parsed = tomllib.loads(current.decode("utf-8-sig"))
                    provider = parsed.get("model_providers", {}).get(parsed.get("model_provider"), {})
                    keys = ("model", "model_provider", "model_reasoning_effort", "sandbox_workspace_write",
                            "shell_environment_policy", "features", "chatgpt_base_url")
                    watched = [k for k in keys if parsed.get(k) != expected.get(k)]
                    other_changes = len({k for k in set(parsed) | set(expected)
                                         if k not in keys and parsed.get(k) != expected.get(k)})
                    state = {
                        "bytes_equal": current == original, "changed_relevant_keys": watched,
                        "other_top_level_change_count": other_changes, "provider_config_correct": provider == live,
                        "caller_env_unchanged": local.read_bytes() == local_bytes,
                        "codex_lock": helpers["held"](codex_lock), "google_lock": helpers["held"](google_lock),
                    }
                    markers = ("Session ended with exit code", "could not", "failed to")
                    state["codex_exit_banner"] = any(m.encode() in codex.text for m in markers[:1])
                    print(f"DUAL_PROXY_DIAGNOSTIC phase={label} state={state}", flush=True)
                    return state

                # The genuine Codex TUI writes one piece of its own startup
                # metadata after its native banner. Establish a baseline only
                # after it settles, before creating a Google console at all.
                snapshot("first_native_banner")
                stable = cfg.read_bytes()
                repeats = 0
                for _ in range(20):
                    time.sleep(.25)
                    current = cfg.read_bytes()
                    repeats = repeats + 1 if current == stable else 0
                    stable = current
                    if repeats >= 4:
                        break
                check(repeats >= 4, "Codex never settled before any Google process was started")
                settled = tomllib.loads(stable.decode("utf-8-sig"))
                keys = {"model", "model_provider", "model_reasoning_effort", "sandbox_workspace_write",
                        "shell_environment_policy", "features", "chatgpt_base_url", "model_providers"}
                check(all(settled.get(k) == expected.get(k) for k in keys)
                      and helpers["held"](codex_lock) and not helpers["held"](google_lock),
                      "Codex changed its own network/model preferences before Google was opened")
                change_names = [k for k in set(settled) | set(expected) if k not in keys
                                and settled.get(k) != expected.get(k)]
                print("DUAL_PROXY_DIAGNOSTIC autonomous_Codex_startup_metadata_changes="
                      + str(len(change_names)) + "; Google process not started", flush=True)
                original = stable
                expected = settled
                snapshot("settled_before_opening_Google")
                with helpers["Console"](root, env, columns=512, codepage=936) as google:
                    google.need("AI Portable")
                    google.send("G")
                    google.need("本地代理：关闭")
                    snapshot("opened_G_not_saved")
                    google.send("1")
                    google.need("本地代理（仅 Google CLI")
                    google.send("2")
                    google.need("端口或完整代理地址")
                    google.send(str(b_port))
                    google.need("本地代理：" + b)
                    google.need("回车=开始会话")
                    saved = google_prefs.read_bytes()
                    accepted = json.loads(saved)["proxy"] == b
                    observed = snapshot("Google_proxy_saved")
                    print(f"DUAL_PROXY_DIAGNOSTIC Google_proxy_matched={accepted}", flush=True)
                    check(accepted and observed["bytes_equal"] and observed["caller_env_unchanged"] and
                          observed["codex_lock"] and observed["google_lock"],
                          "unexpected dual-provider state; see fixed diagnostic categories")
                    google.send("")
                    google.need("粘贴时此窗口不回显字符")
                    google.need_google_link(auth["has_google_signin_url"])
                    check(cfg.read_bytes() == original and google_prefs.read_bytes() == saved
                          and helpers["held"](codex_lock) and helpers["held"](google_lock),
                          "Google manual sign-in transition changed the other client")
                    print("DUAL_PROXY enabled_one=Codex_API_TUI; saved_other=Google_proxy; config_and_locks=isolated",
                          flush=True)
                    # Close only this disposable Google console. Never copy, open or submit the URL.
                wait_unlock(helpers, google_lock)
                check(helpers["held"](codex_lock) and cfg.read_bytes() == original,
                      "closing Google ended Codex or changed its config")
                with helpers["Console"](root, env, columns=440, codepage=936) as again:
                    again.need("AI Portable")
                    again.send("G")
                    again.need("本地代理：" + b)
                    again.send("0")
                    again.need("AI Portable")
                    again.send("0")
                    again.finish()
                check(helpers["held"](codex_lock) and not helpers["held"](google_lock)
                      and google_prefs.read_bytes() == saved and cfg.read_bytes() == original
                      and local.read_bytes() == local_bytes and not list(google_prefs.parent.rglob("*oauth-token*")),
                      "Google repeat save/load affected Codex or authenticated")
                print("DUAL_PROXY second_G=reused_saved_Google_proxy; Codex_session=still_open_and_unchanged", flush=True)
            wait_unlock(helpers, codex_lock)
            check(not (root / "home/auth-browser.json").exists()
                  and not (root / "home/auth-account-json.json").exists()
                  and not any(flag.is_set() for flag in (model_posts, proxy_a_posts, proxy_b_posts))
                  and not list(host.iterdir()), "owned isolation test left unrelated state or made a model turn")
        stage["assert_unchanged"](root, files)
    print("RESULT=WINDOWS_DUAL_PROXY_PREFS_PASS; real native cores; no account exchange, no model turn", flush=True)


if __name__ == "__main__":
    main()
