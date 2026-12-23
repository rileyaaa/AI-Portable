"""Guard the Codex config surface emitted by run-codex.ps1, including optional paths."""
import json
import mmap
import re

FIELDS = {
    "root": "model model_context_window model_instructions_file developer_instructions model_reasoning_effort service_tier model_catalog_json check_for_update_on_startup cli_auth_credentials_store mcp_oauth_credentials_store log_dir sqlite_home sandbox_mode approval_policy allow_login_shell project_root_markers chatgpt_base_url model_provider openai_base_url",
    "ModelProviderInfo": "name base_url wire_api requires_openai_auth supports_websockets supports_standalone_web_search env_key http_headers env_http_headers query_params",
    "features": "in_app_voice in_app_dictation image_generation fast_mode apps plugins plugin_sharing",
    "Tui": "fullscreen_transcript resume_cwd status_line",
    "TuiChatKeymap": "toggle_voice toggle_voice_mute",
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
    return {"codex_schema_fields": count, "google_static_markers": flags}
