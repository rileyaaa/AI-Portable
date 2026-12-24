"""Guard the Codex config surface emitted by run-codex.ps1, including optional paths."""
import json
import mmap
import re
import os
from pathlib import Path
import subprocess
import tempfile

FIELDS = {
    "root": "approvals_reviewer web_search model_auto_compact_token_limit model_verbosity model_reasoning_summary model model_context_window model_instructions_file developer_instructions model_reasoning_effort service_tier model_catalog_json check_for_update_on_startup cli_auth_credentials_store mcp_oauth_credentials_store log_dir sqlite_home sandbox_mode approval_policy allow_login_shell project_root_markers chatgpt_base_url model_provider openai_base_url",
    "ModelProviderInfo": "name base_url wire_api requires_openai_auth supports_websockets supports_standalone_web_search env_key http_headers env_http_headers query_params",
    "features": "in_app_voice in_app_dictation image_generation fast_mode apps plugins plugin_sharing",
    "Tui": "fullscreen_transcript resume_cwd status_line animations copy_on_select",
    "AgentsToml": "max_concurrent_threads_per_session",
    "MemoriesToml": "use_memories",
    "ImageGenerationToolConfig": "storage",
    "TuiChatKeymap": "toggle_voice toggle_voice_mute",
    "RawMcpServerConfig": "command args env_vars enabled_tools default_tools_approval_mode tools supports_parallel_tool_calls tool_timeout_sec",
    "McpServerToolConfig": "approval_mode",
    "AnalyticsConfigToml": "enabled",
    "History": "persistence",
    "ProjectConfig": "trust_level",
    "WindowsToml": "sandbox",
    "SandboxWorkspaceWrite": "writable_roots network_access",
    "ShellEnvironmentPolicyToml": "inherit experimental_use_profile ignore_default_excludes set",
}
AGY_FLAGS = ("AGY_CLI_FORCE_FILE_TOKEN_STORAGE", "AGY_CLI_DISABLE_AUTO_UPDATE")


def contract(schema):
    result = {}
    def include(x):
        if isinstance(x, dict):
            if "$ref" in x:
                ref = x["$ref"]
                if ref not in result:
                    if not ref.startswith("#/definitions/"):
                        raise ValueError("Unexpected nonlocal reference")
                    result[ref] = schema["definitions"][ref.split("/")[-1]]
                    include(result[ref])
            for v in x.values():
                include(v)
        elif isinstance(x, list):
            for v in x:
                include(v)

    for group, keys in FIELDS.items():
        node = schema if group == "root" else (schema["properties"]["features"] if group == "features"
                                               else schema["definitions"][group])
        for key in keys.split():
            name = group + "." + key
            if key not in node["properties"]:
                raise ValueError("Missing upstream setting: " + name)
            result[name] = node["properties"][key]
            include(result[name])
    # Keep the TOML parent links in scope without locking unrelated sibling fields.
    for group, key in (("root", "agents"), ("root", "memories"), ("root", "tui"),
                       ("root", "tools"), ("ToolsToml", "image_generation")):
        node = schema if group == "root" else schema["definitions"][group]
        if key not in node["properties"]:
            raise ValueError("Missing upstream table: " + key)
        result["table." + group + "." + key] = node["properties"][key]
    return result


def compare(previous, current):
    before, after = contract(previous), contract(current)
    # Documentation-only changes are harmless. Do not hide renamed required keys or enum changes.
    def clean(value):
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if k not in ("description", "examples", "title")}
        return value
    changed = [k for k in sorted(before.keys() | after.keys()) if clean(before.get(k)) != clean(after.get(k))]
    if changed:
        raise ValueError("Review changed upstream settings: " + ", ".join(changed))
    return sum(len(v.split()) for v in FIELDS.values())


def surface(schema):
    """Name every schema property and definition, including opt-in flags.
    Compare leaf constraints separately from documentation and child names.
    """
    out = {}
    def walk(node, name):
        if isinstance(node, dict):
            row = {k: v for k, v in node.items() if k not in
                   ("properties", "definitions", "title", "description", "examples")}
            out[name] = row
            for key, value in node.get("properties", {}).items():
                walk(value, name + "." + key)
        else:
            out[name] = node
    walk(schema, "root")
    for key, value in schema.get("definitions", {}).items():
        walk(value, "definitions." + key)
    return out


def difference(previous, current):
    return {"added": sorted(current.keys() - previous.keys()),
            "removed": sorted(previous.keys() - current.keys()),
            "changed": sorted(k for k in previous.keys() & current.keys() if previous[k] != current[k])}


def native_names(root, scratch):
    """Only record public option names and possible env markers, never values or raw output."""
    result = {}
    with tempfile.TemporaryDirectory(dir=scratch) as directory:
        tmp = Path(directory)
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "PATH", "PATHEXT",
                                         "PROCESSOR_ARCHITECTURE", "OS") if k in os.environ}
        for key in ("HOME", "USERPROFILE", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA",
                    "CODEX_HOME", "GEMINI_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
            (tmp / key).mkdir()
            env[key] = str(tmp / key)
        env.update(AGY_CLI_DISABLE_AUTO_UPDATE="true", AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", NO_COLOR="1")
        for cli, path, commands in (
            ("google", "cores/antigravity/agy.exe", ("",)),
            ("codex", "cores/codex/codex.exe", ("", "exec", "review", "resume", "fork", "login", "mcp")),
        ):
            exe = root / path
            with exe.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
                result[cli + ".possible_env"] = sorted({
                    m[0].decode() for m in re.finditer(
                        rb"(?:AGY_|ANTIGRAVITY_|GEMINI_|CODEX_|OPENAI_)[A-Z][A-Z0-9_]{1,75}(?![A-Z0-9_])", data)
                    if not re.search(rb"[A-Z0-9]{24}", m[0])})
            for command in commands:
                try:
                    proc = subprocess.run([str(exe), *command.split(), "--help"], env=env, cwd=tmp,
                                          stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                except subprocess.TimeoutExpired:
                    print("::warning::Help timed out for " + cli + " " + command)
                    result[cli + "." + (command or "main")] = []
                    continue
                options = sorted(set(re.findall(r"(?m)^\s*(?:-\w,\s+)?(--[a-z][a-z0-9-]*)\b",
                                     (proc.stdout + proc.stderr).decode("utf-8", "replace"))))
                if proc.returncode or not options:
                    print("::warning::Cannot enumerate help for " + cli + " " + command)
                    options = []
                result[cli + "." + (command or "main")] = options
    return result


def native_delta(previous, current):
    return {group: difference(dict.fromkeys(previous[group]), dict.fromkeys(current[group]))
            for group in current}


# Known launcher-emitted options. Only formerly observed public help
# declarations are compared, and every used option is still covered by the
# native parser/launcher tests. New options are reported, never auto-enabled.
MANAGED_HELP = {
    "google.main": {"--no-server","--settings","--sandbox","--model","--effort","--mode","--project",
                    "--add-dir","--log-file","--input-format","--output-format","--continue","--conversation",
                    "--dangerously-skip-permissions","--remote-control","--server","--json-schema","--print"},
    "codex.main": {"--no-daemon","--sandbox","--config","--model","--ask-for-approval","--no-alt-screen","--cd"},
    "codex.exec": {"--output-last-message","--output-schema","--json","--skip-git-repo-check","--config",
                   "--model","--sandbox","--effort","--verbosity","--reasoning-summary","--no-read-memories"},
    "codex.resume": {"--last","--no-daemon","--model","--config"},
    "codex.fork": {"--last","--no-daemon","--model","--config"},
    "codex.login": {"--device-auth","--with-api-key","--with-access-token","--config"},
}


def require_native_compatible(before, after):
    # A missing help response is an unverified condition, not proof that
    # the old controls survived. A rename/removal of an observed used flag
    # must be reviewed before candidate promotion.
    for group, managed in MANAGED_HELP.items():
        old, new = set(before.get(group, ())), set(after.get(group, ()))
        if not old or not new:
            raise ValueError("Cannot compare native option catalogue: " + group)
        missing = sorted((old & managed) - new)
        if missing:
            raise ValueError("Review removed portable CLI options: " + group + " " + ", ".join(missing))


def audit(root, plan, updates, codex):
    cache = {}
    def schema(version):
        if not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", version):
            raise ValueError("Expected stable Codex version")
        if version not in cache:
            url = "https://raw.githubusercontent.com/openai/codex/rust-v" + version + "/codex-rs/core/config.schema.json"
            cache[version] = json.loads(codex.github_request(url))
        return cache[version]
    old, new = plan["codex"]["old_version"], plan["codex"]["version"]
    count = compare(schema(old), schema(new))
    print("CODEX_UPSTREAM_SCHEMA_OK", old, new, count)
    # A missing previously present marker deserves review. Presence alone is not proof of behavior.
    path = "cores/antigravity/agy.exe"
    flags = {}
    with (root / path).open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as previous:
        current = updates.get(path, previous)
        for name in AGY_FLAGS:
            present = current.find(name.encode()) >= 0
            if previous.find(name.encode()) >= 0 and not present:
                raise ValueError("Google CLI dropped an environment marker: " + name)
            flags[name] = present
    print("GOOGLE_STATIC_ENV_MARKERS", flags)
    return {"codex_schema_fields": count, "google_static_markers": flags,
            "codex_surface": difference(surface(schema(old)), surface(schema(new)))}
