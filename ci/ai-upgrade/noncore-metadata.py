"""Read-only official Windows wheel discovery and reviewed component ledger check."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.request

ROOT=Path(__file__).resolve().parents[2]
LEDGER=ROOT/"ci/ai-upgrade/noncore-review.json"
STATE={"已升级","无需升级","暂缓升级","无法验证"}


def locked(root=ROOT):
    rows={}
    for line in (root/"tool/python-packages.lock.txt").read_text(encoding="utf8").splitlines():
        match=re.fullmatch(r"([A-Za-z0-9_.-]+)==([^ ]+) --hash=sha256:([a-f0-9]{64})",line)
        if match:
            n,v,d=match.groups()
            n=re.sub(r"[-_.]+","-",n).lower()
            if n in rows:
                raise ValueError("Duplicate locked Python wheel")
            rows[n]=(v,d)
    if not rows:
        raise ValueError("Missing locked wheel snapshot")
    return rows


def release_pins(root=ROOT):
    """Mirror the fixed HTTPX CLI wheel selection without running the builder."""
    pins = locked(root)
    overlay = json.loads((root / "tool/httpx-build-inputs.json").read_bytes())
    wheels = overlay["wheels"]
    if (overlay["mode"] != "fixed-wheel-build-inputs" or len(wheels) != 3 or
            {row["name"] for row in wheels} != {"httpx", "rich", "click"}):
        raise ValueError("Review changed release wheel selection")
    for row in wheels:
        pins[row["name"]] = (row["version"], row["sha256"])
    return pins


def pack_tags(python):
    # Use the project's already installed, pure-Python packaging package.
    # No host pip install and no insertion of user directories.
    location=ROOT/"tool/python/Lib/site-packages"
    sys.path.insert(0,str(location))
    from packaging.tags import cpython_tags,compatible_tags
    major,minor=map(int,python.split(".")[:2])
    abi=f"cp{major}{minor}"
    return (set(cpython_tags((major,minor),abis=[abi],platforms=["win_amd64"])) |
            set(compatible_tags((major,minor),interpreter=abi,platforms=["win_amd64"])))


def read_compatible(name,current,digest,python,tags,fetch=None):
    from packaging.version import Version,InvalidVersion
    from packaging.specifiers import SpecifierSet
    from packaging.utils import parse_wheel_filename
    url=f"https://pypi.org/pypi/{name}/json"
    result={"component":name,"current":current,"current_lock_sha256":digest,"source":url}
    try:
        if fetch:
            raw=fetch(url)
        else:
            request=urllib.request.Request(url,headers={"User-Agent":"AI Portable official wheel metadata checker"})
            with urllib.request.urlopen(request,timeout=20) as response:
                if response.status!=200 or not response.url.startswith("https://pypi.org/"):
                    raise ValueError("Official metadata required")
                raw=response.read(28*1024*1024+1)
        if len(raw)>28*1024*1024:
            raise ValueError("Official metadata exceeds bound")
        meta=json.loads(raw)
        result["metadata_sha256"]=hashlib.sha256(raw).hexdigest()
        matches=[]
        for version,files in meta["releases"].items():
            try:
                parsed=Version(version)
            except InvalidVersion:
                continue
            if parsed.is_prerelease or parsed.is_devrelease:
                continue
            for file in files:
                if file.get("yanked") or file.get("packagetype")!="bdist_wheel" or not file["url"].startswith("https://files.pythonhosted.org/"):
                    continue
                if file.get("requires_python") and not SpecifierSet(file["requires_python"]).contains(python):
                    continue
                try:
                    pkg,wv,_,wt=parse_wheel_filename(file["filename"])
                except ValueError:
                    continue
                if pkg!=name or parsed!=wv or not tags.intersection(wt):
                    continue
                if not re.fullmatch("[a-f0-9]{64}",file["digests"]["sha256"]):
                    raise ValueError("Invalid official wheel digest")
                matches.append((parsed,file))
        result["current_official_pin_found"]=any(str(v)==current and f["digests"]["sha256"]==digest for v,f in matches)
        if not matches:
            raise ValueError("No compatible stable metadata")
        latest=max(v for v,_ in matches)
        candidates=sorted([f for v,f in matches if v==latest],key=lambda f:f["filename"])
        result.update(latest_compatible=str(latest),
                      candidate_wheels=[{"file":f["filename"],"size":f["size"],"sha256":f["digests"]["sha256"],"url":f["url"]} for f in candidates])
        result["state"]=("无需升级" if Version(current)==latest and result["current_official_pin_found"] else
                         "暂缓升级" if Version(current)<latest and result["current_official_pin_found"] else "无法验证")
        result["reason"]=("current exact official wheel is latest compatible stable" if result["state"]=="无需升级" else
                          "official candidate metadata only; review dependency/ABI/license and native effects" if result["state"]=="暂缓升级" else
                          "existing selection requires independent verification")
    except (OSError,ValueError,KeyError,TypeError) as error:
        result.update(state="无法验证",reason="official compatible metadata unavailable: "+type(error).__name__)
    return result


def review_wheels():
    python=json.loads((ROOT/"tool/cli-versions.json").read_bytes())["runtime_versions"]["python"]
    tags=pack_tags(python)
    def one(item):
        name,(version,digest)=item
        return name,read_compatible(name,version,digest,python,tags)
    with ThreadPoolExecutor(max_workers=4) as ex:
        return dict(ex.map(one,release_pins().items()))


def validate(root=ROOT):
    data=json.loads((root/"ci/ai-upgrade/noncore-review.json").read_bytes())
    actual=locked(root)
    wheels=data["python_wheels"]
    if set(actual)!=set(wheels):
        raise ValueError("Independent Python component review is incomplete")
    for name,(version,digest) in actual.items():
        row=wheels[name]
        if row["current"]!=version or row["current_lock_sha256"]!=digest or row["state"] not in STATE or not row["reason"]:
            raise ValueError("Stale reviewed wheel or missing decision: "+name)
    runtime=json.loads((root/"tool/cli-versions.json").read_bytes())["runtime_versions"]
    for key,pin in data["runtime_versions"].items():
        if runtime[key]!=pin:
            raise ValueError("Stale non-core version decision: "+key)
    browser=json.loads((root/"tool/automation/versions.json").read_bytes())
    if (data["components"]["chromium"]["current"]!=browser["browser"]["version"] or
            data["components"]["playwright"]["current"]!=browser["playwright"]):
        raise ValueError("Stale browser/driver paired decision")
    # The authored skill set is explicitly selected by the packager.
    for name,pin in data.get("authored_skill_sources",{}).items():
        skill=root/name
        if hashlib.sha256(skill.read_bytes()).hexdigest()!=pin:
            raise ValueError("Authored portable skill changed since review: "+name)
    if len(data.get("authored_skill_sources",{}))!=10:
        raise ValueError("Incomplete authored skill review")
    for item in data["components"].values():
        if item["state"] not in STATE or not item["reason"] or not item["evidence"]:
            raise ValueError("Missing non-core component status/proof")
    if not set(x["state"] for x in data["components"].values())<=STATE:
        raise ValueError("Unexpected component status")
    print("R3_NONCORE_REVIEW_LEDGER=PASS",len(wheels),"locked Python wheels",len(data["components"]),"component decisions")
    return data


def wheel_summary(result):
    lines = ["### 发行包 Python 依赖版本查询", "",
             f"核对 {len(result)} 项依赖的官方元数据与 Windows 兼容标记。没有安装候选。", ""]
    for state in ("无需升级", "暂缓升级", "无法验证"):
        names = sorted(name for name, row in result.items() if row["state"] == state)
        detail = "（" + "、".join(names) + "）" if names and state != "无需升级" else ""
        lines.append(f"- {state} {len(names)} 项{detail}")
    return "\n".join(lines) + "\n"


def main():
    from collections import Counter
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--discover",action="store_true")
    a=p.parse_args()
    record = validate()
    pins = release_pins()
    print("R3_PYTHON_LOCK_SCOPE source=%d release=%d" % (len(record["python_wheels"]), len(pins)))
    if a.discover:
        result=review_wheels()
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
                stream.write(wheel_summary(result))
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))
        print("R3_NONCORE_WHEEL_DISCOVERY",dict(Counter(x["state"] for x in result.values())))
        if any(x["state"]=="无法验证" for x in result.values()):
            raise SystemExit("Some official metadata is unverified; no automatic upgrade")


if __name__=="__main__":
    main()
