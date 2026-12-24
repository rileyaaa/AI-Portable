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


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--package",type=Path,required=True)
    a=p.parse_args()
    root=a.package.resolve()
    if os.name!="nt" or os.environ.get("GITHUB_ACTIONS")!="true":
        raise SystemExit("Native Windows package-owned interpreter required")
    if Path(sys.executable).resolve()!=root/"tool/python/python.exe" or not sys.flags.isolated:
        raise SystemExit("Refusing host Python or unisolated runtime")
    lock=runpy.run_path(str(root/"tool/python-lock.py"))
    requirements=(root/"tool/python-packages.in.txt").read_bytes()
    lock["validate_lock"]((root/"tool/python-packages.lock.txt").read_bytes(),requirements)
    lock["validate_runtime"](root,requirements)
    pins=lock["requirements_pins"](requirements)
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
            if req.marker is not None and not req.marker.evaluate(env):
                continue
            target=str(canonicalize_name(req.name))
            if target not in distributions or not req.specifier.contains(distributions[target].version,prereleases=False):
                raise RuntimeError("Native dependency edge not satisfied: "+name+" -> "+target)
            edges+=1
    # Native imports and harmless local consumption, no real network/account,
    # not every optional feature of every distribution.
    modules=("requests","httpx","bs4","lxml","numpy","pandas","openpyxl","docx","pptx",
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
    print("Physical devices, external SSH/session/account services and optional library feature paths are separate.")


if __name__=="__main__":
    main()
