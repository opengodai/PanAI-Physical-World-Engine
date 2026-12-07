#!/usr/bin/env python3
"""Capture runtime package versions from explicit local interpreter bindings.

Only distribution metadata and public package URLs enter the portable lock.
Host paths and .pth contents remain in the local binding file.
"""
import argparse
import hashlib
from importlib.metadata import distributions
import json
from pathlib import Path
import re
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

REPO=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bindings",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    bindings=json.loads(args.bindings.read_text())
    roots={name:Path(p).parent.parent for name,p in bindings["runtimeProfiles"].items()}
    primary={name:list(root.glob("lib/python*/site-packages")) for name,root in roots.items()}
    extra={name:[Path(p) for p in value] for name,value in bindings.get("runtimeProfileSites",{}).items()}
    known={p.resolve():name for name,paths in primary.items() for p in paths}
    profiles={}; all_distributions={}; own_distributions={}; sites={}; borrowed={}
    for name,root in roots.items():
        dirs=primary[name]+extra.get(name,[])
        if not dirs:continue
        linked=set()
        for directory in dirs:
            for pth in directory.glob("*.pth"):
                for raw in pth.read_text(errors="ignore").splitlines():
                    line=raw.strip()
                    if not line.startswith("/"):continue
                    candidate=Path(line).resolve()
                    owner=known.get(candidate)
                    if owner and owner!=name:linked.add(owner)
        all_dirs=dirs+[p for owner in sorted(linked) for p in primary[owner]]
        sites[name]=all_dirs
        borrowed[name]=linked
        def get_dists(paths):
            result={}
            for d in distributions(path=list(map(str,paths))):
                if d.metadata.get("Name"):
                    result.setdefault(canonicalize_name(d.metadata["Name"]),d)
            return result
        own_distributions[name]=get_dists(dirs)
        all_distributions[name]=get_dists(all_dirs)
        py=next((p.parent.name.removeprefix("python") for p in primary[name]),None)
        profile={"pythonMajorMinor":py,"kind":"conda" if (root/"conda-meta").is_dir() else "venv",
                 "packages":[],"capturedSharedProfiles":sorted(linked)}
        vendor=bindings.get("runtimeVendorSites",{}).get(name)
        if vendor:profile["vendorSiteKeys"]=list(vendor)
        if profile["kind"]=="conda":
            pkgs=[]
            for f in sorted((root/"conda-meta").glob("*.json")):
                raw=json.loads(f.read_text())
                entry={k:raw[k] for k in ("name","version","build","sha256","md5","size") if raw.get(k) is not None}
                url=raw.get("url","")
                if re.fullmatch(r"https://(?:conda\.anaconda\.org|repo\.anaconda\.com|conda\.software\.inl\.gov)/[^?#]+",url):
                    entry["url"]=url
                pkgs.append(entry)
            profile["condaPackages"]=pkgs
        profiles[name]=profile

    registry=json.loads((REPO/"physical-ai/backends.json").read_text())
    required={name:set(ds) if name!="base" else set() for name,ds in own_distributions.items()}
    mapping={}
    for backend,spec in registry.items():
        modules=spec.get("modules",[])
        dist=spec.get("distribution") or spec.get("condaDistribution")
        possible=[]
        for name,ds in all_distributions.items():
            package_present=(not dist or canonicalize_name(dist) in ds or
               any(p["name"]==dist for p in profiles[name].get("condaPackages",[])))
            module_present=all(any((p/m.split(".")[0]).exists() or (p/(m.split(".")[0]+".py")).exists() for p in sites[name]) for m in modules)
            if package_present and module_present:possible.append(name)
        preferred=bindings.get("preferredBackendBindings",{}).get(backend)
        if preferred:
            if preferred not in possible:raise ValueError(f"Preferred profile {preferred} cannot satisfy {backend}")
            chosen=preferred
        elif not modules and not dist:chosen="base"
        else:chosen=min(possible,key=lambda n:(n=="base",len(all_distributions[n]))) if possible else None
        info={"profile":chosen,"modules":modules,"sourceDistribution":dist,
              "versionConstraint":spec.get("requiredVersion"),
              "externalEnvironmentKeys":sorted({v for k,v in spec.items() if k.endswith("Env") and isinstance(v,str)})}
        if chosen and dist:
            installed=all_distributions[chosen].get(canonicalize_name(dist))
            if installed:info["observedVersion"]=installed.version
            else:
                package=next((p for p in profiles[chosen].get("condaPackages",[]) if p["name"]==dist),None)
                if package:info["observedVersion"]=package["version"]
            required[chosen].add(canonicalize_name(dist))
        if chosen:
            for module in modules:
                top=module.split(".")[0]
                for name,d in all_distributions[chosen].items():
                    top_level=(d.read_text("top_level.txt") or "").splitlines()
                    if top in top_level or name==canonicalize_name(top):required[chosen].add(name)
        mapping[backend]=info
    for name in ("numpy","scipy","ifcopenshell","usd-core","packaging","pillow"):
        required["base"].add(name)

    for profile,selected in required.items():
        ds=all_distributions[profile]
        pending=list(selected)
        unresolved=set()
        while pending:
            name=pending.pop()
            d=ds.get(name)
            if not d:
                if not any(p["name"]==name for p in profiles[profile].get("condaPackages",[])):unresolved.add(name)
                continue
            for raw in d.requires or []:
                try:
                    req=Requirement(raw)
                    if req.marker and not req.marker.evaluate({"extra":"","python_version":profiles[profile]["pythonMajorMinor"] or "3.14"}):continue
                except Exception:continue
                name2=canonicalize_name(req.name)
                if name2 not in selected:selected.add(name2);pending.append(name2)
        for name in sorted(selected):
            d=ds.get(name)
            if not d:continue
            license_text=d.metadata.get("License-Expression") or d.metadata.get("License") or ""
            profiles[profile]["packages"].append({"name":d.metadata["Name"],"version":d.version,
               "license":license_text.splitlines()[0][:160] if license_text else None,
               "metadataSha256":hashlib.sha256((d.read_text("METADATA") or "").encode()).hexdigest()})
        if unresolved:profiles[profile]["unresolvedDependencyMetadata"]=sorted(unresolved)
    profiles.update(bindings.get("hostProfiles",{}))
    for backend,profile in bindings.get("hostBackendBindings",{}).items():
        if profile not in profiles or backend not in mapping:raise ValueError("Invalid explicit host runtime binding")
        mapping[backend]["profile"]=profile
    extras={"isaac-sim":["OMNI_KIT_ACCEPT_EULA"],"cosmos":["PANAI_COSMOS_CHECKPOINT"],
            "carla":["PANAI_CARLA_RPC_PORT"]}
    for backend,keys in extras.items():
        mapping[backend]["externalEnvironmentKeys"]=sorted(set(mapping[backend]["externalEnvironmentKeys"]+keys))
    lock={"schema":2,"note":"Observed package metadata and dependency closure, with no local filesystem paths. Exact original artifact manifests are additionally required for offline installation. Null profiles and vendor keys require explicit acquisition and separate runtime verification.",
          "profiles":profiles,"backends":mapping}
    args.output.write_text(json.dumps(lock,indent=2,ensure_ascii=False)+"\n")
    print("profiles",len(profiles),"backends",len(mapping),"mapped",sum(v["profile"] is not None for v in mapping.values()))
    print("unmapped",[k for k,v in mapping.items() if v["profile"] is None])


if __name__=="__main__":main()
