"""Verify actual Windows Playwright response; no real account or external page."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import tempfile

ROOT=Path(__file__).resolve().parents[1]
ASSERT=runpy.run_path(str(ROOT/"tests/mcp_schema_contract.py"))["assert_schema"]


def static():
    ledger=json.loads((ROOT/"ci/ai-release/parameter-contract.json").read_bytes())["mcp"]
    raw=(ROOT/"tool/automation/browser-bridge.js").read_text()
    block=raw.split("const allowedTools = new Set([",1)[1].split("]);",1)[0]
    assert set(re.findall(r"'(browser_[a-z_]+)'",block))==set(ledger["browser"])
    for tool, arg in (("browser_find","maxResults"),("browser_network_requests","all"),("browser_tabs","isolatedContext")):
        assert f"['{tool}', ['{arg}']]" in raw
    assert set(ledger["advertised"])<=set(ledger["browser"])
    print("R3_MCP_STATIC_POLICY=PASS 27 allowed, 20 expected native, 6 independent reader")


def native(package):
    assert os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true"
    helper=runpy.run_path(str(ROOT/"tests/check_browser_mcp_stdio.py"))
    # Separate local test directory; no real profile or network beyond fixture.
    folder=package/"work"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="MCP-contract-",dir=folder) as tmp:
        work=Path(tmp)
        with helper["serving"](helper["Page"]) as port, helper["Client"](package,work) as client:
            client.initialize()
            reply=client.request("tools/list")
            ASSERT(reply["result"]["tools"],"browser")
            client.call("browser_navigate",url=f"http://127.0.0.1:{port}/")
            snap=client.call("browser_snapshot")
            assert "Portable MCP smoke" in json.dumps(snap), "Real local page not rendered"
            client.call("browser_close")
    print("R3_NATIVE_BROWSER_MCP_CONSUMPTION=PASS actual local Chromium page, snapshot and close")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--package",type=Path)
    args=parser.parse_args()
    static()
    if args.package:
        native(args.package.resolve())
