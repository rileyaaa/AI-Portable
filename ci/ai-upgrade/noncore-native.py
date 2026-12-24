"""Verify the exact Windows bundled Python dependency closure and safe consumers."""
from __future__ import annotations
import argparse
import importlib
import importlib.metadata as metadata
import io
from pathlib import Path
import os
import runpy
import sys


SOURCE = Path(__file__).resolve().parents[2]


def packaged_pins(root):
    # Maintenance code is checkout-only. The signed-off package provides
    # the actual lock, runtime, and dependency files, never verifier code.
    if (root / "tool/python-lock.py").exists():
        raise RuntimeError("Unexpected maintenance script inside the ZIP")
    lock = runpy.run_path(str(SOURCE / "tool/python-lock.py"))
    requirements = lock["checked_path"](root, root / "tool/python-packages.in.txt").read_bytes()
    data = lock["checked_path"](root, root / "tool/python-packages.lock.txt").read_bytes()
    lock["validate_lock"](data, requirements)
    reviewed = runpy.run_path(str(SOURCE / "ci/ai-upgrade/noncore-metadata.py"))
    if reviewed["locked"](root) != reviewed["release_pins"]():
        raise RuntimeError("Packaged wheel pins differ from the reviewed release inputs")
    lock["validate_runtime"](root, requirements)
    return lock["requirements_pins"](requirements)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--package",type=Path,required=True)
    a=p.parse_args()
    root=a.package.resolve()
    if os.name!="nt" or os.environ.get("GITHUB_ACTIONS")!="true":
        raise SystemExit("Native Windows package-owned interpreter required")
    if Path(sys.executable).resolve()!=root/"tool/python/python.exe" or not sys.flags.isolated:
        raise SystemExit("Refusing host Python or unisolated runtime")
    pins = packaged_pins(root)
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    from packaging.markers import default_environment
    site=root/"tool/python/Lib/site-packages"
    distributions={}
    for distribution in metadata.distributions(path=[str(site)]):
        name=str(canonicalize_name(distribution.metadata["Name"]))
        if name in distributions:
            raise RuntimeError("Ambiguous distribution: "+name)
        distributions[name]=distribution
    if set(distributions)!=set(pins):
        raise RuntimeError("Native installed distribution names differ from the lock")
    edges=0; env=default_environment();env["extra"]=""
    for name,dist in distributions.items():
        if dist.version!=pins[name]:
            raise RuntimeError("Native installed distribution version mismatch: "+name)
        for raw in dist.requires or ():
            req=Requirement(raw)
            if req.marker is not None and not (req.marker.evaluate(env) or
                    (name == "httpx" and req.marker.evaluate(dict(env, extra="cli")))):
                continue
            target=str(canonicalize_name(req.name))
            if target not in distributions or not req.specifier.contains(distributions[target].version,prereleases=False):
                raise RuntimeError("Native dependency edge not satisfied: "+name+" -> "+target)
            edges+=1
    # Native imports and harmless local consumption, no real network/account,
    # not every optional feature of every distribution.
    modules=("requests","httpx","click","bs4","lxml","numpy","pandas","openpyxl","docx","pptx",
             "PIL","xlsxwriter","yaml","pymupdf","pymupdf4llm","cryptography","paramiko",
             "socks","defusedxml","PyInstaller","rich","dateutil","bcrypt","nacl")
    for name in modules:
        module=importlib.import_module(name)
        if not Path(module.__file__).resolve().is_relative_to(site):
            raise RuntimeError("Bundled module escaped package: "+name)
    import numpy,openpyxl,pymupdf,yaml
    from cryptography.hazmat.primitives import hashes
    assert numpy.arange(4).sum()==6 and yaml.safe_load("value: 42")["value"]==42
    workbook=openpyxl.Workbook();workbook.active["A1"]=42
    buf=io.BytesIO();workbook.save(buf)
    assert openpyxl.load_workbook(buf).active["A1"].value==42
    document=pymupdf.open();document.new_page()
    assert pymupdf.open(stream=document.tobytes()).page_count==1
    h=hashes.Hash(hashes.SHA256());h.update(b"native-local-fixture");assert len(h.finalize())==32
    print(f"R3_NATIVE_NONCORE_PYTHON=PASS {len(distributions)} installed wheel versions, {edges} active dependency edges, {len(modules)} native imports, local XLSX/PDF/YAML/NumPy/crypto consumers")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(f"### Windows 解压包 Python 依赖\n\n实际核对 {len(distributions)} 个安装版本和 "
                          f"{edges} 条生效依赖，导入了 {len(modules)} 个模块。"
                          "已执行本地表格、PDF、YAML、数组与摘要运算。\n")
    print("Physical devices, external SSH/session/account services and optional library feature paths are separate.")


if __name__=="__main__":
    main()
