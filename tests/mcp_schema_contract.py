"""Reviewed MCP tool names, arguments, and actual version-pinned schema readback."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def normalized(value):
    if isinstance(value,dict):
        return {key:normalized(val) for key,val in value.items() if key not in ("description","title","examples")}
    if isinstance(value,list):
        return [normalized(v) for v in value]
    return value


def assert_schema(rows, kind):
    contract=json.loads((ROOT/"ci/ai-release/parameter-contract.json").read_bytes())["mcp"]
    actual={r["name"]:r["inputSchema"] for r in rows}
    expected=set(contract["advertised"]) if kind=="browser" else set(contract["reader"])
    assert len(actual)==len(rows) and set(actual)==expected, (kind,sorted(set(actual)-expected),sorted(expected-set(actual)))
    if kind=="browser":
        for name,schema in actual.items():
            assert normalized(schema)==contract["browser"][name]["native_schema"], ("MCP schema drift",name)
    else:
        for name,schema in actual.items():
            row=contract["reader"][name]
            assert schema["type"]=="object" and schema.get("additionalProperties") is False, name
            assert set(schema["properties"])==set(row["required"]) and set(schema["required"])==set(row["required"]), name
            for key, val in schema["properties"].items():
                assert val["type"]==("integer" if key=="tab" else "string"), (name,key)
                if key=="tab":
                    assert val.get("minimum")==0, name
    print(f"R3_MCP_SCHEMA_CONTRACT=PASS {kind}={len(actual)} (schema only)",flush=True)
