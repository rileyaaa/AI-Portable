"""Private Windows native config effects; bounded local synthetic Responses only."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import runpy
import subprocess
import threading
import tomllib
from urllib.parse import parse_qs, urlsplit

def proof(ok, variable):
    if not ok:
        raise AssertionError("No observed effect: " + variable)
    print("ENV_EFFECT_PASS " + variable, flush=True)

if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("Disposable Windows only")
tmp = Path(os.environ["RUNNER_TEMP"]).resolve()
root = Path(os.environ["AI_ROOT"]).resolve()
if tmp not in root.parents or (root / "env.local.ps1").exists() or (root / "home/auth.json").exists():
    raise SystemExit("A pristine verified portable package is required")
source = Path.cwd().resolve() / "ci/ai-windows"
wire = runpy.run_path(str(source / "codex-responses-loopback.py"))
helpers = runpy.run_path(str(source / "public-launchers.py"))
settings = root / "env.local.ps1"
work = root / "work"
work.mkdir(exist_ok=True)
host = root / "tmp" / "unused-native-profile"
host.mkdir(parents=True)
env = helpers["fixture_environment"](host)
env.update({"HOME": str(host), "USERPROFILE": str(host), "APPDATA": str(host), "LOCALAPPDATA": str(host),
            "OPENAI_API_KEY": "never-send-this-host-fixture", "QA_PORTABLE_HEADER": "not-the-package-value",
            "HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1"})
cfg_path = root / "home/config.toml"
expect_queue = queue.Queue()
prompt = "Portable environment verification, local fixed reply; do not run tools."
instr = "Portable model instructions fixture 0421."

class Responses(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.connection.settimeout(5)
        url = urlsplit(self.path)
        if url.path != "/v1/responses":
            self.send_error(400)
            return
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 1024 * 1024:
            self.send_error(400)
            return
        body = json.loads(self.rfile.read(size))
        model = body.get("model")
        # Log only boolean observations about fixture values; not headers or bodies.
        expect_queue.put({
            "model": model,
            "stream": body.get("stream") is True and prompt in tuple(wire["user_messages"](body)),
            "instructions": instr in (body.get("instructions") or ""),
            "literal": self.headers.get("X-Portable-Static") == "static-marker",
            "dynamic": self.headers.get("X-Portable-Dynamic") == "local-header-marker",
            "query": parse_qs(url.query).get("portable_audit") == ["query-marker"],
            "authorization": self.headers.get("Authorization") == "Bearer synthetic-api-test-key",
            "authorization_absent": "Authorization" not in self.headers,
            "effort": (body.get("reasoning") or {}).get("effort"),
        })
        events = wire["event_stream"](model)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(sum(len(event) for event in events)))
        self.end_headers()
        for event in events:
            self.wfile.write(event)
            self.wfile.flush()

@contextmanager
def listener():
    with ThreadingHTTPServer(("127.0.0.1", 0), Responses) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join(5)

def assignment(key, value):
    return "$env:" + key + " = '" + value.replace("'", "''") + "'\n"

def turn(values, result):
    settings.write_text("".join(assignment(k,v) for k,v in values.items()), encoding="utf-8")
    with subprocess.Popen([str(helpers["CMD"]), "/d", "/v:off", "/c", "启动AI.bat", "--codex", "exec",
                           "--skip-git-repo-check", "--json", "--output-last-message", result, prompt],
                          cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        try:
            output = child.communicate(timeout=100)[0]
        except subprocess.TimeoutExpired:
            subprocess.run([str(helpers["CMD"].with_name("taskkill.exe")), "/pid", str(child.pid), "/t", "/f"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=12)
            raise AssertionError("Bounded Windows BAT turn timed out") from None
    if child.returncode != 0:
        raise AssertionError("Portable BAT did not complete; exit=" + str(child.returncode))
    wire["assert_receipts"](output, work / result, want_success=True)
    receipt = expect_queue.get_nowait()
    if not expect_queue.empty():
        raise AssertionError("Unexpected repeated request")
    return tomllib.loads(cfg_path.read_text(encoding="utf-8-sig")), receipt

(root / "home/qa-instructions.md").write_text(instr, encoding="utf-8")
with listener() as base:
    common = {"CODEX_AUTH_MODE":"api","CODEX_STARTUP_INTERACTIVE":"false",
              "CODEX_BASE_URL":base,"CODEX_WIRE_API":"responses","CODEX_DISABLE_WEBSOCKET":"true",
              "CODEX_PROXY_ENABLED":"false","CODEX_DISABLE_APPS":"true","CODEX_ENABLE_PLUGINS":"false"}
    explicit = {**common,"OPENAI_API_KEY":"synthetic-api-test-key","CODEX_PROVIDER_MODE":"custom_provider",
                "CODEX_PROVIDER_ID":"portable_fixture","CODEX_PROVIDER_NAME":"Portable fixture provider",
                "CODEX_MODEL":"gpt-5.2-portable-probe","CODEX_MODEL_MODALITIES":"text",
                "CODEX_MODEL_CONTEXT_WINDOW":"65536","CODEX_MODEL_INSTRUCTIONS_FILE":"qa-instructions.md",
                "CODEX_MODEL_CATALOG_JSON":r"home\qa-catalog.json","CODEX_REASONING_EFFORT":"low",
                "CODEX_TUI_FULLSCREEN_TRANSCRIPT":"true","CODEX_STATUS_LINE_DIR_ITEM":"current-dir",
                "CODEX_HTTP_HEADERS_TOML":'{ "X-Portable-Static" = "static-marker" }',
                "CODEX_ENV_HTTP_HEADERS_TOML":'{ "X-Portable-Dynamic" = "QA_PORTABLE_HEADER" }',
                "CODEX_QUERY_PARAMS_TOML":'{ portable_audit = "query-marker" }',
                "QA_PORTABLE_HEADER":"local-header-marker"}
    a, first = turn(explicit, "qa-literal.txt")
    provider = a["model_providers"]["portable_fixture"]
    proof(a["approval_policy"] == "on-request" and a["sandbox_mode"] == "workspace-write"
          and a["sandbox_workspace_write"]["network_access"] is False, "Default authority, sandbox and network values in native config")
    proof(a["features"]["fast_mode"] is False and a["service_tier"] == "default" and
          a["features"]["apps"] is False and a["features"]["plugins"] is False and
          a["features"]["plugin_sharing"] is False, "Default fast/apps/plugins/sharing values in native config")
    proof(a["model_provider"] == "portable_fixture", "CODEX_PROVIDER_ID named native config")
    proof(provider["name"] == "Portable fixture provider", "CODEX_PROVIDER_NAME generated TOML")
    proof(provider["wire_api"] == "responses" and first["stream"], "CODEX_WIRE_API native Responses stream")
    proof(not provider["supports_websockets"] and first["stream"], "CODEX_DISABLE_WEBSOCKET forced HTTP on this custom provider")
    proof(first["model"] == explicit["CODEX_MODEL"] and first["authorization"], "CODEX_MODEL and OPENAI_API_KEY native HTTP request")
    for key, field in (("CODEX_HTTP_HEADERS_TOML","literal"),("CODEX_ENV_HTTP_HEADERS_TOML","dynamic"),("CODEX_QUERY_PARAMS_TOML","query")):
        proof(first[field], key + " real transmitted effect")
    proof(a.get("model_reasoning_effort") == "low", "CODEX_REASONING_EFFORT generated TOML")
    if first["effort"] == "low":
        print("ENV_EFFECT_PASS CODEX_REASONING_EFFORT on native wire", flush=True)
    else:
        print("ENV_CONSUMPTION_UNVERIFIED CODEX_REASONING_EFFORT generated only; request lacked the expected field", flush=True)
    if first["instructions"]:
        print("ENV_EFFECT_PASS CODEX_MODEL_INSTRUCTIONS_FILE on native wire", flush=True)
    else:
        generated_instruction = Path(a["model_instructions_file"])
        proof(root in generated_instruction.resolve().parents and instr in generated_instruction.read_text(encoding="utf-8"),
              "CODEX_MODEL_INSTRUCTIONS_FILE merged inside generated package file (wire not proved)")
    selected = Path(a["model_catalog_json"]).resolve()
    proof(selected == (root / "home/qa-catalog.json").resolve(), "CODEX_MODEL_CATALOG_JSON selected generated catalogue")
    catalog = json.loads(selected.read_text(encoding="utf-8-sig"))
    model = next(m for m in catalog["models"] if m["slug"] == explicit["CODEX_MODEL"])
    proof(a["model_context_window"] == 65536 and model["max_context_window"] == 65536, "CODEX_MODEL_CONTEXT_WINDOW generated catalogue and setting")
    proof(model["input_modalities"] == ["text"], "CODEX_MODEL_MODALITIES generated catalogue")
    proof(a["tui"]["fullscreen_transcript"] is True, "CODEX_TUI_FULLSCREEN_TRANSCRIPT configured (visible TUI not measured)")
    proof(a["tui"]["status_line"] == ["current-dir","model-with-reasoning"], "CODEX_STATUS_LINE_DIR_ITEM configured (visible TUI not measured)")

    fallback = {**common,"CODEX_PROVIDER_MODE":"local_ollama","OPENAI_API_KEY":"",
                "CODEX_MODEL":"portable-ollama-fixture","CODEX_TUI_FULLSCREEN_TRANSCRIPT":"",
                "CODEX_STATUS_LINE_DIR_ITEM":"","CODEX_REASONING_EFFORT":""}
    # Change only the normal approved preset controls in the disposable package.
    # They are deliberately not accepted through env.local.ps1.
    preset = root / "env.ps1"
    original = preset.read_bytes()
    overrides = {
        b'$env:CODEX_APPROVAL_POLICY = "on-request"': b'$env:CODEX_APPROVAL_POLICY = "never"',
        b'$env:CODEX_SANDBOX_MODE = "workspace-write"': b'$env:CODEX_SANDBOX_MODE = "read-only"',
        b'$env:CODEX_FAST_MODE = "false"': b'$env:CODEX_FAST_MODE = "true"',
    }
    altered = original
    for before, after in overrides.items():
        if altered.count(before) != 1:
            raise AssertionError("Unexpected preset format")
        altered = altered.replace(before, after)
    try:
        preset.write_bytes(altered)
        b, second = turn(fallback, "qa-blank.txt")
    finally:
        preset.write_bytes(original)
    proof(b["approval_policy"] == "never", "CODEX_APPROVAL_POLICY explicit preset updates config")
    proof(b["sandbox_mode"] == "read-only", "CODEX_SANDBOX_MODE explicit preset updates config; did not run a shell")
    proof(b["features"]["fast_mode"] is True and b["service_tier"] == "priority",
          "CODEX_FAST_MODE explicit preset updates config; service prioritization not tested")
    proof(b["model_provider"] == "local_ollama" and second["model"] == fallback["CODEX_MODEL"]
          and second["authorization_absent"] and not (second["literal"] or second["dynamic"] or second["query"]),
          "CODEX_PROVIDER_MODE keyless local route and no stale custom provider values")
    proof(b["tui"]["fullscreen_transcript"] is False and b["tui"]["status_line"] == ["model-with-reasoning"]
          and "model_reasoning_effort" not in b, "Empty UI and reasoning overrides restore defaults, not previous values")
    proof(not list(host.iterdir()), "No inherited test profile writes")
