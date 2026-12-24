"""Check official stable versions without downloading executables or accepting a candidate."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
import urllib.request
import xml.etree.ElementTree as xml

GITHUB = {
    "7zip": ("ip7z/7zip", ""),
    "rg": ("BurntSushi/ripgrep", ""),
    "fd": ("sharkdp/fd", "v"),
    "jq": ("jqlang/jq", "jq-"),
    "git": ("git-for-windows/git", "v"),
    "uv": ("astral-sh/uv", ""),
    "tesseract": ("tesseract-ocr/tesseract", ""),
}
META = {
    "node": "https://nodejs.org/dist/index.json",
    "python": "https://www.python.org/downloads/windows/",
    "chrome": "https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json",
    "adb-official-repo": "https://dl.google.com/android/repository/repository2-1.xml",
    "npm": "https://registry.npmjs.org/npm/latest",
    "corepack": "https://registry.npmjs.org/corepack/latest",
    "playwright": "https://registry.npmjs.org/playwright-core/latest",
    **{n: f"https://api.github.com/repos/{repo}/releases/latest" for n, (repo, _) in GITHUB.items()},
}


def numeric(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise ValueError("Expected a stable decimal version")
    return tuple(int(x) for x in version.split("."))


def stable_adb(raw):
    for prohibited in (b"<!DOCTYPE", b"<!ENTITY"):
        if prohibited in raw.upper():
            raise ValueError("External XML definitions are not supported")
    root = xml.fromstring(raw)
    rows = []
    for p in root.iter("remotePackage"):
        if p.get("path") != "platform-tools":
            continue
        ch = p.find("channelRef")
        if ch is None or ch.get("ref") != "channel-0" or p.find("revision/preview") is not None:
            continue
        v = ".".join(p.findtext("revision/" + field, "0") for field in ("major", "minor", "micro"))
        for arch in p.findall("archives/archive"):
            if arch.findtext("host-os") != "windows":
                continue
            asset = arch.findtext("complete/url")
            sha = arch.findtext("complete/checksum")
            if asset != f"platform-tools_r{v}-win.zip" or not re.fullmatch(r"[a-f0-9]{40}", sha or ""):
                raise ValueError("Unexpected Windows Android stable asset")
            rows.append({"version": v, "url": "https://dl.google.com/android/repository/" + asset,
                         "upstream_sha1": sha})
    return max(rows, key=lambda row: numeric(row["version"]))


def inspect(fetch, abi, errors=None):
    result = {}

    def attempt(name, inspect):
        try:
            changes = inspect(fetch(name))
        except (ValueError, KeyError, TypeError, OSError, xml.ParseError) as error:
            if errors is None:
                raise
            errors[name] = (f"HTTP_{error.code}" if isinstance(error, HTTPError) else
                            "NO_RESPONSE" if isinstance(error, (URLError, TimeoutError)) else
                            "UNEXPECTED_METADATA")
        else:
            assert not changes.keys() & result.keys()
            result.update(changes)

    def node_versions(raw):
        values = [x["version"][1:] for x in json.loads(raw)
                  if x.get("lts") and "win-x64-zip" in x.get("files", [])
                  and re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+", x["version"])]
        return {"node_lts": {"version": max(values, key=numeric)}}

    def python_versions(raw):
        py = set(re.findall(rb'https://www[.]python[.]org/ftp/python/([0-9]+[.][0-9]+[.][0-9]+)/'
                            rb'python-\1-embed-amd64[.]zip', raw))
        stable = [v.decode("ascii") for v in py]
        return {"python_next_patch": {"version": max((p for p in stable if p.startswith(abi + ".")), key=numeric)},
                "python_latest_line": {"version": max(stable, key=numeric)}}

    def chromium(raw):
        c = json.loads(raw)["channels"]["Stable"]
        numeric(c["version"])
        url = f"https://storage.googleapis.com/chrome-for-testing-public/{c['version']}/win64/chrome-win64.zip"
        if (c["channel"] != "Stable" or not re.fullmatch(r"[0-9]+", c["revision"]) or
                {"platform": "win64", "url": url} not in c["downloads"]["chrome"]):
            raise ValueError("Missing official stable Chrome for Testing")
        return {"chrome": {"version": c["version"], "revision": c["revision"], "url": url}}

    def package(raw, tool):
        meta = json.loads(raw)
        version = meta["version"]
        numeric(version)
        catalog = "playwright-core" if tool == "playwright" else tool
        upstream = f"https://registry.npmjs.org/{catalog}/-/{catalog}-{version}.tgz"
        if (meta["name"] != catalog or meta["dist"]["tarball"] != upstream or
                not re.fullmatch(r"sha512-[A-Za-z0-9+/]+={0,2}", meta["dist"]["integrity"])):
            raise ValueError("Unexpected package registry record: " + tool)
        return {tool: {"version": version, "url": upstream, "integrity": meta["dist"]["integrity"]}}

    def release(raw, tool, repository, prefix):
        meta = json.loads(raw)
        tag = meta["tag_name"]
        version = tag.removeprefix(prefix)
        if (not tag.startswith(prefix) or meta["draft"] or meta["prerelease"] or
                meta["html_url"] != f"https://github.com/{repository}/releases/tag/{tag}"):
            raise ValueError("Expected an official stable GitHub release: " + tool)
        if tool != "git":
            numeric(version)
        elif not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+[.]windows[.][0-9]+", version):
            raise ValueError("Unexpected stable Git for Windows release tag")
        return {tool: {"version": version, "url": meta["html_url"]}}

    attempt("node", node_versions)
    attempt("python", python_versions)
    attempt("chrome", chromium)
    attempt("adb-official-repo", lambda raw: {"adb": stable_adb(raw)})
    for tool in ("npm", "corepack", "playwright"):
        attempt(tool, lambda raw: package(raw, tool))
    for tool, (repository, prefix) in GITHUB.items():
        attempt(tool, lambda raw: release(raw, tool, repository, prefix))
    for tool in result:
        origin = {"node_lts": "node", "python_next_patch": "python", "python_latest_line": "python",
                  "adb": "adb-official-repo"}.get(tool, tool)
        result[tool]["version_catalog"] = META[origin]
    return result


def fetch(name):
    request = urllib.request.Request(META[name], headers={"User-Agent": "AI-Portable-stable-tools"})
    with urllib.request.urlopen(request, timeout=25) as fd:
        if fd.geturl() != META[name]:
            raise ValueError("Official metadata redirected: " + name)
        raw = fd.read((2 * 1024**2) + 1)
    if len(raw) > 2 * 1024**2:
        raise ValueError("Metadata exceeds the bounded catalog: " + name)
    return raw


def installed_versions(root):
    cli = json.loads((root / "tool/cli-versions.json").read_bytes())
    pins = cli["runtime_versions"]
    web = json.loads((root / "tool/automation/versions.json").read_bytes())
    ocr = json.loads((root / "tool/automation/course/ocr-native-lock.json").read_bytes())
    if web["playwrightMcp"] != web["playwright"] or not ocr["engine"].startswith("tesseract-"):
        raise ValueError("Review browser MCP or OCR identity")
    versions = {"node_lts": pins["node"], "python_next_patch": pins["python"],
                "python_latest_line": pins["python"], "chrome": web["browser"]["version"],
                "playwright": web["playwright"], "adb": pins["platform_tools"],
                "tesseract": ocr["engine"].removeprefix("tesseract-"),
                **{name: pins[name] for name in ("7zip", "npm", "corepack")},
                **{tool["name"]: tool["version"] for tool in cli["tools"]}}
    for value in versions.values():
        numeric(value)
    return versions


def comparison(pins, stable):
    rows = {}
    for key in sorted(pins.keys() | stable.keys() | {"git", "uv"}):
        current = pins.get(key)
        upstream = stable.get(key, {}).get("version")
        if upstream is None:
            state = "未核实"
        elif current is None:
            state = "未随包提供"
        elif numeric(upstream) == numeric(current):
            state = "版本一致"
        elif numeric(upstream) < numeric(current):
            state = "上游较旧，人工复核"
        elif key == "python_latest_line":
            state = "跨版本候选，需复核依赖"
        elif key in ("chrome", "playwright"):
            state = "候选，需联测浏览器与 MCP"
        else:
            state = "候选，尚未验收"
        rows[key] = {"bundled": current, "upstream": upstream, "status": state}
    return rows


def summary(rows, offline):
    source = "离线回放" if offline else "上游版本查询"
    lines = [f"### 工具版本对照（{source}）", "",
             "本步骤只比较版本，未下载或采用候选，也未执行兼容性验收。", "",
             "| 组件 | 仓库锁定 | 上游 | 状态 |", "|---|---|---|---|"]
    labels = {"python_next_patch": "Python 同系列", "python_latest_line": "Python 最新系列",
              "node_lts": "Node LTS", "adb": "Android Platform Tools"}
    for key, row in rows.items():
        lines.append(f"| {labels.get(key, key)} | {row['bundled'] or '—'} | "
                     f"{row['upstream'] or '—'} | {row['status']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--metadata", type=Path, help="Offline replay of reviewed provider metadata")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[2]
    pins = installed_versions(root)
    abi = ".".join(pins["python_next_patch"].split(".")[:2])
    errors = {}
    if args.metadata:
        output = inspect(lambda name: (args.metadata / (name + ".raw")).read_bytes(), abi, errors)
    else:
        # Each official source is fetched at most once. Bound concurrency
        # and keep the other providers' results if one does not answer.
        with ThreadPoolExecutor(max_workers=3) as pool:
            pending = {name: pool.submit(fetch, name) for name in META}
            output = inspect(lambda name: pending[name].result(), abi, errors)
    rows = comparison(pins, output)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary(rows, bool(args.metadata)))
    print(json.dumps({"comparison": rows, "evidence": "offline-metadata" if args.metadata else "official-live-metadata",
                      "policy": "Review only; no source, candidate or release is changed.",
                      "stable": output, "unverified": errors}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
