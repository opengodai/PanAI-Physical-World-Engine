#!/usr/bin/env python3
"""Recreate PanAI developer builds from explicit, relocatable dependency bindings."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import posixpath
import stat
import shutil
import shlex
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from types import SimpleNamespace
from urllib.parse import urlparse, unquote

REPO = Path(__file__).resolve().parents[1]
NATIVE = json.loads((REPO / "development/native-lock.json").read_text())
RUNTIMES = json.loads((REPO / "development/runtime-lock.json").read_text())
TOOLCHAIN = json.loads((REPO / "development/toolchain-lock.json").read_text())
OVERRIDES = json.loads((REPO / "development/runtime-artifact-overrides.json").read_text())


def run(argv, *, env=None, cwd=None, timeout=600):
    print("+", " ".join(map(str, argv)), flush=True)
    subprocess.run(list(map(str, argv)), env=env, cwd=cwd, check=True, timeout=timeout)


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def load_bindings(root, bindings):
    supplied=json.loads(bindings.read_text()) if bindings else {}
    components={name:(root/"components"/name).resolve() for name in NATIVE["components"]}
    components.update({name:Path(value).resolve() for name,value in supplied.get("components",{}).items()})
    unknown=set(components)-set(NATIVE["components"])
    if unknown: raise ValueError(f"Unknown component bindings: {sorted(unknown)}")
    return components,supplied


def resolve(ref, components):
    base=components[ref["component"]]
    relative=Path(ref["relative"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Invalid relative dependency path")
    return base/relative


def native_preflight(components):
    missing=[]
    for key,ref in NATIVE["cmakePaths"].items():
        target=resolve(ref,components)
        if not target.exists(): missing.append({"key":key,"component":ref["component"],"path":str(target)})
    for key,value in NATIVE["runtimeEnvironment"].items():
        for ref in value if isinstance(value,list) else [value]:
            if isinstance(ref,dict) and not resolve(ref,components).exists():
                missing.append({"key":key,"component":ref["component"],"path":str(resolve(ref,components))})
    for name,spec in NATIVE["components"].items():
        for relative in spec.get("requiredFiles",[]):
            path=components[name]/relative
            if not path.is_file():
                missing.append({"key":"required-file","component":name,"path":str(path)})
    return missing


def clean_environment(tmp):
    env=os.environ.copy()
    for key in list(env):
        if key in ("PYTHONPATH","PYTHONHOME","LD_LIBRARY_PATH","WARP_CACHE_PATH") or key.startswith("PANAI_"):
            env.pop(key,None)
    env.update(TMPDIR=str(tmp),PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1")
    return env


def build(args):
    root=args.root.resolve()
    root.mkdir(parents=True,exist_ok=True)
    components,bindings=load_bindings(root,args.bindings)
    missing=native_preflight(components) if args.full else []
    if missing:
        print(json.dumps({"missing":missing},indent=2))
        raise SystemExit("Full build requires all locked native component bindings")
    tmp=root/"tmp"
    tmp.mkdir(exist_ok=True)
    env=clean_environment(tmp)
    python=Path(args.python or bindings.get("python") or sys.executable).absolute()
    if not python.is_file():raise ValueError("Host Python interpreter missing")
    options=["-DCMAKE_BUILD_TYPE=Release","-DBUILD_TESTING=ON",f"-DPython3_EXECUTABLE={python}"]
    if args.full:
        flags=dict(NATIVE["cmakeFlags"])
        flags["CMAKE_CUDA_ARCHITECTURES"]=args.cuda_arch or flags["CMAKE_CUDA_ARCHITECTURES"]
        options += [f"-D{k}={v}" for k,v in flags.items()]
        paths={k:resolve(v,components) for k,v in NATIVE["cmakePaths"].items()}
        # The historical USD CMake config did not export the headers needed
        # by current USD consumers. Generate a portable wrapper.
        usd_wrapper=root/"generated/usd-config"
        usd_wrapper.mkdir(parents=True,exist_ok=True)
        original=paths["pxr_DIR"]/"pxrConfig.cmake"
        tbb_include=components["tbb"]/"include"
        if not (tbb_include/"tbb/concurrent_queue.h").is_file():
            raise ValueError("Recovered TBB headers are missing")
        (usd_wrapper/"pxrConfig.cmake").write_text(
            f'include("{original.as_posix()}")\n'
            f'set_property(TARGET usd APPEND PROPERTY INTERFACE_INCLUDE_DIRECTORIES "{tbb_include.as_posix()}")\n')
        paths["pxr_DIR"]=usd_wrapper
        options += [f"-D{k}={v}" for k,v in paths.items()]
        # Only the configuration-time COLMAP probe needs the CUDA 12 and Python paths.
        for key,value in NATIVE["runtimeEnvironment"].items():
            if isinstance(value,list): env[key]=os.pathsep.join(str(resolve(v,components)) for v in value)
            elif isinstance(value,dict): env[key]=str(resolve(value,components))
            else: env[key]=str(value)
        env["PATH"]=env["FOAM_APPBIN"]+os.pathsep+env.get("PATH","/usr/bin:/bin")
    else:
        options += ["-DARCHGPT_BUILD_OPEN3D=OFF","-DARCHGPT_BUILD_OPENUSD=OFF",
                    "-DPANAI_BUILD_PLATFORM=ON","-DPANAI_BUILD_PHYSICAL_AI=ON",
                    "-DPANAI_BUILD_VCS=OFF","-DPANAI_BUILD_HDL=OFF"]
    build_dir=root/"build"
    run(["cmake","-S",REPO,"-B",build_dir,*options],env=env,timeout=60)
    build_env=clean_environment(tmp)
    run(["cmake","--build",build_dir,"--parallel",args.jobs],env=build_env)
    if args.test:
        # Keep old vendor libstdc++ from shadowing the host C++ runtime.
        test_env=env.copy()
        test_env.pop("PYTHONPATH",None)
        if args.full:
            test_env["LD_LIBRARY_PATH"]=os.pathsep.join(
                str(resolve(v,components)) for v in NATIVE["runtimeEnvironment"]["LD_LIBRARY_PATH"]
                if v["component"]!="cuda12")
        run(["ctest","--test-dir",build_dir,"--output-on-failure","-j",args.jobs],env=test_env,timeout=240)
    for component,directory in (("EngineRuntime","runtime"),("EngineSDK","cpp-sdk")):
        run(["cmake","--install",build_dir,"--component",component,"--prefix",root/directory],env=build_env,timeout=90)
    print(json.dumps({"build":str(build_dir),"full":args.full,"testsRequested":args.test,"status":"built-and-installed"}))


def restore_vendor_site(root,profile,artifacts):
    spec=OVERRIDES.get("vendorRuntimeArchives",{}).get(profile)
    if not spec:return {}
    archive=artifacts.parent.parent/"vendor-runtime-archives"/spec["file"]
    if not archive.is_file():return {}
    if digest(archive)!=spec["sha256"]:raise ValueError("Vendor runtime archive checksum mismatch")
    target=root/"vendor-runtimes"/profile
    if target.exists():raise FileExistsError(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    excluded=[]
    with tempfile.TemporaryDirectory(dir=target.parent,prefix=profile+"-") as directory:
        stage=Path(directory)
        with zipfile.ZipFile(archive) as stream:
            links=[]
            for entry in stream.infolist():
                name=Path(entry.filename)
                if name.is_absolute() or ".." in name.parts or not name.parts:raise ValueError("Invalid vendor archive path")
                dest=stage/name
                mode=entry.external_attr>>16
                if stat.S_ISLNK(mode):
                    link=stream.read(entry).decode()
                    resolved=posixpath.normpath(posixpath.join(posixpath.dirname(entry.filename),link))
                    if link.startswith("/") or not resolved.startswith(name.parts[0]+"/"):
                        if entry.filename!="SOFA_v26.06.00_Linux/plugins/CImgPlugin/lib/libz.so":
                            raise ValueError("Vendor archive contains an external symlink")
                        excluded.append(entry.filename)
                        continue
                    links.append((dest,link));continue
                if entry.is_dir():dest.mkdir(parents=True,exist_ok=True);continue
                dest.parent.mkdir(parents=True,exist_ok=True)
                with stream.open(entry) as src,dest.open("xb") as dst:shutil.copyfileobj(src,dst)
                if mode:dest.chmod(mode&0o777)
            for dest,link in links:
                if any(p.is_symlink() for p in dest.parents if p!=stage):
                    raise ValueError("Nested vendor archive symlink")
                dest.parent.mkdir(parents=True,exist_ok=True);dest.symlink_to(link)
        site=stage/spec["site"]
        if not site.is_dir():raise ValueError("Locked vendor Python site absent")
        stage.rename(target)
    (target/".PANAI-VENDOR.json").write_text(json.dumps({"archiveSha256":spec["sha256"],"excludedExternalSymlinks":excluded},indent=2)+"\n")
    return {"SOFA_PLUGIN_SITE":str(target/spec["site"])}


def create_sofa_launcher(target,site,python):
    libdirs=json.loads(subprocess.check_output([python,"-B","-c","import json,sys,sysconfig; print(json.dumps([sys.base_prefix+'/lib',sysconfig.get_config_var('LIBDIR')]))"],text=True,timeout=30))
    libdir=next((d for d in libdirs if d and (Path(d)/"libpython3.12.so.1.0").is_file()),None)
    if not libdir:raise ValueError("Missing portable Python shared library")
    sofa_root=site.parents[4]
    libraries=":".join((libdir,str(sofa_root/"lib"),str(sofa_root/"plugins/SofaPython3/lib")))
    launcher=target/"bin/panai-python"
    launcher.write_text("#!/bin/sh\nexport SOFA_ROOT="+shlex.quote(str(sofa_root))+"\nexport LD_LIBRARY_PATH="+shlex.quote(libraries)+'"${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\nexec "$(dirname "$0")/python" "$@"\n')
    launcher.chmod(0o755)
    return launcher


def restore_python(args):
    profile=RUNTIMES["profiles"][args.profile]
    if profile["kind"]=="host-python":
        raise ValueError("This profile requires explicitly provisioned host packages and a host Python binding")
    if profile.get("unresolvedDependencyMetadata"):
        raise ValueError(f"Profile has unresolved dependency metadata: {profile['unresolvedDependencyMetadata']}")
    vendor_keys=profile.get("vendorSiteKeys",[])
    supplied={}
    if getattr(args,"bindings",None):
        supplied=json.loads(args.bindings.read_text()).get("runtimeVendorSites",{}).get(args.profile,{})
    if vendor_keys:
        restored_vendor=restore_vendor_site(args.root.resolve(),args.profile,args.artifacts.resolve())
        supplied.update(restored_vendor)
    if any(key not in supplied or not Path(supplied[key]).is_dir() for key in vendor_keys):
        raise ValueError(f"Vendor Python site bindings required: {vendor_keys}")
    target=args.root.resolve()/"runtimes"/args.profile
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists(): raise FileExistsError(target)
    artifacts=args.artifacts.resolve()
    manifest=json.loads((artifacts/"ARTIFACTS.json").read_text())
    files=manifest["files"]
    archive_names={f.name for f in artifacts.iterdir()
                   if f.is_file() and (f.suffix in (".whl",".conda") or f.name.endswith(".tar.bz2"))}
    if archive_names!=set(files):
        raise ValueError("Unlisted or missing dependency artifacts")
    for name,sha in files.items():
        p=artifacts/name
        if Path(name).name!=name or p.is_symlink() or digest(p)!=sha:
            raise ValueError(f"Artifact integrity failure: {name}")
    tmp=args.root.resolve()/"tmp"
    tmp.mkdir(parents=True,exist_ok=True)
    env=clean_environment(tmp)
    env["UV_CACHE_DIR"]=str(tmp/"uv-cache")
    env["MAMBA_ROOT_PREFIX"]=str(tmp/"mamba")
    if profile["kind"]=="conda":
        explicit=[]
        for package in profile["condaPackages"]:
            url=package.get("url")
            if not url: raise ValueError(f"Missing locked origin for {package['name']}")
            name=unquote(Path(urlparse(url).path).name)
            if Path(name).name!=name:raise ValueError("Invalid Conda filename")
            p=artifacts/name
            algorithm="sha256" if package.get("sha256") else "md5"
            if name not in files or digest(p,algorithm)!=package[algorithm]:
                raise ValueError(f"Missing or incorrect conda package: {name}")
            explicit.append(p.as_uri().replace("%21","!")+"#"+package[algorithm])
        lock=target.parent/(args.profile+".explicit")
        lock.write_text("@EXPLICIT\n"+"\n".join(explicit)+"\n")
        run([args.manager,"create","--offline","--yes","--prefix",target,"--file",lock],env=env)
    else:
        if not args.python: raise ValueError("Supply a compatible host Python for venv profiles")
        host_python=Path(args.python).absolute()
        actual=subprocess.check_output([host_python,"-c","import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],text=True).strip()
        if actual!=profile["pythonMajorMinor"]: raise ValueError(f"Expected Python {profile['pythonMajorMinor']}, got {actual}")
        run(["uv","venv","--python",host_python,target,"--offline"],env=env)
        lock=target.parent/(args.profile+".requirements.txt")
        lock.write_text("".join(f"{p['name']}=={p['version']}\n" for p in profile["packages"]))
        run(["uv","pip","sync","--python",target/"bin/python","--offline","--no-index","--find-links",artifacts,lock],env=env)
    if vendor_keys:
        site_dirs=list(target.glob("lib/python*/site-packages"))
        if len(site_dirs)!=1:raise ValueError("Cannot locate the restored Python site directory")
        (site_dirs[0]/"panai-vendor-sites.pth").write_text("".join(str(Path(supplied[k]).absolute())+"\n" for k in vendor_keys))
    if profile["kind"]=="venv":
        run(["uv","pip","check","--python",target/"bin/python"],env=env)
    if args.profile=="sofa":
        launcher=create_sofa_launcher(target,Path(supplied["SOFA_PLUGIN_SITE"]).absolute(),host_python)
        run([launcher,"-B","-c","import Sofa.Core, Sofa.Simulation, SofaRuntime"],env=env,timeout=30)
    probe="import importlib.metadata as m,json; print(json.dumps({d.metadata['Name'].lower().replace('_','-'):d.version for d in m.distributions() if d.metadata.get('Name')}))"
    actual=json.loads(subprocess.check_output([target/"bin/python","-B","-c",probe],env=env,text=True))
    expected={p["name"].lower().replace("_","-"):p["version"] for p in profile["packages"]}
    mismatch={k:{"expected":v,"actual":actual.get(k)} for k,v in expected.items() if actual.get(k)!=v}
    if mismatch:raise ValueError(f"Restored Python version mismatch: {mismatch}")
    (target/".PANAI-RESTORE.json").write_text(json.dumps({"profile":args.profile,"artifacts":files,"verifiedPackages":len(expected)},indent=2)+"\n")
    print(f"Restored {args.profile} at {target}")


def validate_host_profile(profile,python):
    spec=RUNTIMES["profiles"][profile]
    if spec["kind"]!="host-python":return
    for name,version in spec["hostPackages"].items():
        actual=subprocess.check_output(["dpkg-query","-W","-f=${Version}",name],text=True).strip()
        if actual!=version:raise ValueError(f"Host package version mismatch: {name}")
    probe="import json,sys,numpy; from osgeo import gdal; print(json.dumps({'python':sys.version.split()[0],'numpy':numpy.__version__,'osgeo.gdal':gdal.VersionInfo('RELEASE_NAME')}))"
    actual=json.loads(subprocess.check_output([python,"-B","-c",probe],text=True,timeout=30))
    if actual.get("python")!=spec["pythonVersion"] or any(actual.get(k)!=v for k,v in spec["observedModuleVersions"].items()):
        raise ValueError("Host interpreter or GDAL module version mismatch")


def environment(args):
    root=args.root.resolve()
    components,supplied=load_bindings(root,args.bindings)
    env={}
    for backend,spec in RUNTIMES["backends"].items():
        profile=spec.get("profile")
        if profile is None: continue
        restored=root/"runtimes"/profile
        if (restored/".PANAI-RESTORE.json").is_file():
            launcher=restored/"bin/panai-python"
            python=launcher if launcher.is_file() else restored/"bin/python"
        else:
            value=supplied.get("runtimeProfiles",{}).get(profile)
            if not value:continue
            python=Path(value)
        if python.is_file():
            if RUNTIMES["profiles"][profile]["kind"]=="host-python":validate_host_profile(profile,python)
            name="myohub-elbow" if backend=="myohub-elbow-inverse" else backend
            env["PANAI_"+name.upper().replace("-","_")+"_PYTHON"]=str(python.absolute())
    env.update(supplied.get("runtimeEnvironment",{}))
    print(json.dumps({"environment":env,"unmappedBackends":[k for k,v in RUNTIMES["backends"].items() if v.get("profile") is None],
                      "requiredExternalEnvironment":sorted({k for v in RUNTIMES["backends"].values() for k in v["externalEnvironmentKeys"]})},indent=2))


def import_published_sdk(root, archive):
    spec=NATIVE["publishedDependencyArchive"]
    if digest(archive)!=spec["sha256"]:
        raise ValueError("Published SDK archive SHA-256 mismatch")
    root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root,prefix="sdk-") as temporary:
        staging=Path(temporary)
        with tarfile.open(archive,"r:zst") as stream:
            prefixes=list(spec["subtrees"].values())
            selected=[m for m in stream.getmembers()
                      if any(m.name.removeprefix("./")==p or
                             m.name.removeprefix("./").startswith(p+"/") for p in prefixes)]
            stream.extractall(staging,members=selected,filter="data")
        for name,relative in spec["subtrees"].items():
            target=root/"components"/name
            if target.exists(): raise FileExistsError(target)
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.move(staging/relative,target)
            print(f"Reused published dependency: {name}")


def import_published_runtime(root, archive):
    spec=NATIVE["publishedRuntimeArchive"]
    if digest(archive)!=spec["sha256"]:raise ValueError("Published runtime SHA-256 mismatch")
    root.mkdir(parents=True,exist_ok=True)
    libnames={"libusd_ms-ec1c02c4.so","libtbb-3000da1e.so.2","libtbb.so.12","libOpen3D.so.0.20","libcudart.so.12"}
    prefixes=("tools/ifc","tools/kicad","share/panai/usd")
    with tempfile.TemporaryDirectory(dir=root,prefix="legacy-runtime-") as temporary:
        stage=Path(temporary)
        with tarfile.open(archive,"r|zst") as stream:
            for member in stream:
                name=member.name.removeprefix("./")
                if any(name==prefix or name.startswith(prefix+"/") for prefix in prefixes) or (
                        name.startswith("lib/") and Path(name).name in libnames):
                    stream.extract(member,stage,filter="data")
        components=root/"components"
        for name in ("usd_runtime","kicad","cuda12"):
            if (components/name).exists():raise FileExistsError(components/name)
        usd=components/"usd_runtime"
        (usd/"lib").mkdir(parents=True)
        for name in libnames-{"libcudart.so.12"}:
            shutil.move(stage/"lib"/name,usd/"lib"/name)
        shutil.move(stage/"tools/ifc",usd/"lib/ifc")
        for name in ("pluginfo","omniSolid"):
            shutil.move(stage/"share/panai/usd"/name,usd/name)
        shutil.move(stage/"tools/kicad",components/"kicad")
        (components/"cuda12").mkdir()
        shutil.move(stage/"lib/libcudart.so.12",components/"cuda12/libcudart.so.12")
    print("Reused published USD runtime, KiCad and CUDA 12 dependency files")


def import_native_debs(root, component, artifacts):
    if component not in ("tbb","openfoam"):raise ValueError("Unsupported native Deb component")
    records=NATIVE["components"][component]["observedOriginalArtifacts"]
    target=root/"components"/component
    if target.exists():raise FileExistsError(target)
    root.mkdir(parents=True,exist_ok=True)
    env=clean_environment(root)
    with tempfile.TemporaryDirectory(dir=root,prefix="native-deb-") as temporary:
        stage=Path(temporary)
        for record in records:
            package=artifacts/record["filename"]
            if not package.is_file() or digest(package)!=record["sha256"]:
                raise ValueError(f"Deb digest mismatch: {record['filename']}")
            run(["dpkg-deb","-x",package,stage],env=env,timeout=180)
        subdir="usr" if component=="tbb" else "opt/openfoam13"
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.move(stage/subdir,target)
    print(f"Restored {component} from exact original Deb packages")


def import_original_components(root, artifacts):
    for component,record in NATIVE["components"].items():
        spec=record.get("originalArchive")
        if not spec:continue
        archive=artifacts/spec["file"]
        if not archive.is_file():continue
        if digest(archive)!=spec["sha256"]:raise ValueError(f"Original archive digest mismatch: {component}")
        target=root/"components"/component
        if target.exists():raise FileExistsError(target)
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root,prefix="original-sdk-") as temporary:
            stage=Path(temporary)
            if spec["kind"]=="wheel":
                with zipfile.ZipFile(archive) as stream:
                    for file in stream.infolist():
                        path=Path(file.filename)
                        if path.is_absolute() or ".." in path.parts:raise ValueError("Unsafe wheel path")
                    stream.extractall(stage)
                shutil.copytree(stage,target)
            else:
                with tarfile.open(archive) as stream:stream.extractall(stage,filter="data")
                shutil.move(stage/spec["root"],target)
        print(f"Restored exact upstream archive: {component}")


def import_published_node(root, archive):
    spec=TOOLCHAIN["nodePreviouslyPublished"]
    if digest(archive)!=spec["sha256"]:raise ValueError("Published Node archive SHA-256 mismatch")
    target=root/"toolchain/node"
    if target.exists():raise FileExistsError(target)
    root.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root,prefix="node-") as temporary:
        stage=Path(temporary)
        with tarfile.open(archive,"r:zst") as stream:
            selected=[m for m in stream.getmembers() if m.name.removeprefix("./")=="node" or m.name.removeprefix("./").startswith("node/")]
            stream.extractall(stage,members=selected,filter="data")
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.move(stage/"node",target)


def build_browser(root, archive):
    package=json.loads((REPO/"sdk/browser/package-lock.json").read_text())
    typescript=package["packages"]["node_modules/typescript"]
    with archive.open("rb") as stream:
        integrity="sha512-"+base64.b64encode(hashlib.file_digest(stream,"sha512").digest()).decode()
    if integrity!=typescript["integrity"]:raise ValueError("TypeScript npm lock integrity mismatch")
    browser=root/"browser"
    if browser.exists():raise FileExistsError(browser)
    shutil.copytree(REPO/"sdk/browser",browser,ignore=shutil.ignore_patterns("node_modules","dist"))
    env=clean_environment(root/"tmp")
    cache=root/"npm-cache"
    portable=root/"toolchain/node"
    npm=[portable/"node",portable/"npm/bin/npm-cli.js"] if (portable/"node").is_file() else ["npm"]
    env["PATH"]=str(portable)+os.pathsep+env.get("PATH","/usr/bin:/bin")
    run([*npm,"cache","add","--offline","--cache",cache,archive],env=env,cwd=browser)
    run([*npm,"ci","--offline","--cache",cache],env=env,cwd=browser)
    run([*npm,"run","build"],env=env,cwd=browser)
    run([*npm,"test"],env=env,cwd=browser)


def bootstrap(args):
    root=args.root.resolve()
    _,bindings=load_bindings(root,args.bindings)
    root.mkdir(parents=True,exist_ok=True)
    (root/"tmp").mkdir(exist_ok=True)
    if args.native_assets:unpack(SimpleNamespace(root=root,artifacts=args.native_assets.resolve()))
    if args.published_sdk:import_published_sdk(root,args.published_sdk.resolve())
    if args.published_runtime:import_published_runtime(root,args.published_runtime.resolve())
    if args.original_components:import_original_components(root,args.original_components.resolve())
    if args.published_node:import_published_node(root,args.published_node.resolve())
    if args.native_debs:
        for component in ("tbb","openfoam"):
            path=args.native_debs/component
            if path.is_dir():import_native_debs(root,component,path)
    if args.browser_tar:build_browser(root,args.browser_tar.resolve())
    profiles=RUNTIMES.get("requiredProfiles",sorted(RUNTIMES["profiles"])) if args.all_runtimes else (args.profiles or [])
    missing=[]
    if args.all_runtimes:
        missing.extend(f"unmapped-backend:{k}" for k,v in RUNTIMES["backends"].items() if v.get("profile") is None)
    python_versions=bindings.get("pythonVersions",{})
    for profile in profiles:
        spec=RUNTIMES["profiles"][profile]
        if spec["kind"]=="host-python":
            executable=bindings.get("runtimeProfiles",{}).get(profile)
            if not executable:
                missing.append(f"host-runtime-required:{profile}")
            else:
                validate_host_profile(profile,executable)
                print(f"Validated explicit host runtime: {profile}")
            continue
        wheelhouse=(args.wheelhouses/profile) if args.wheelhouses else None
        if wheelhouse is None or not (wheelhouse/"ARTIFACTS.json").is_file():
            missing.append(profile)
            continue
        target=root/"runtimes"/profile/".PANAI-RESTORE.json"
        if target.is_file():continue
        portable_python=root/"toolchain"/("python-"+str(spec["pythonMajorMinor"]))/"bin"/("python"+str(spec["pythonMajorMinor"]))
        executable=python_versions.get(spec["pythonMajorMinor"],str(portable_python) if portable_python.is_file() else args.python)
        if spec.get("unresolvedDependencyMetadata"):
            missing.append(f"unresolved-profile:{profile}")
            continue
        restore_python(SimpleNamespace(root=root,profile=profile,artifacts=wheelhouse,
                                       python=executable,manager=args.manager,bindings=args.bindings))
    if args.full:
        current=Path(args.python or sys.executable).absolute()
        probe="import importlib.util,sys;sys.exit(importlib.util.find_spec('numpy') is None)"
        if subprocess.run([current,"-B","-c",probe],capture_output=True).returncode:
            for candidate in ("base","newton-env","flight-runtime-env"):
                python=root/"runtimes"/candidate/"bin/python"
                if (root/"runtimes"/candidate/".PANAI-RESTORE.json").is_file() and subprocess.run([python,"-B","-c",probe],capture_output=True).returncode==0:
                    args.python=str(python)
                    break
            else:
                raise ValueError("Full native COLMAP configuration requires a restored Python environment with NumPy")
    build(args)
    if missing:
        print(json.dumps({"missingRuntimeArtifacts":missing},indent=2))
        raise SystemExit("Native build complete; requested runtime artifacts remain missing")

def unpack(args):
    root=args.root.resolve()
    root.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((args.artifacts/"DEVELOPMENT-ASSETS.json").read_text())
    for record in manifest["components"]:
        name=record["component"]
        if name not in NATIVE["components"]: raise ValueError(f"Unknown component {name}")
        archive=args.artifacts/record["file"]
        if Path(record["file"]).name!=record["file"] or archive.is_symlink() or digest(archive)!=record["sha256"]:
            raise ValueError(f"Dependency archive digest mismatch: {name}")
        target=root/"components"/name
        if target.exists():raise FileExistsError(target)
        target.mkdir(parents=True)
        with tarfile.open(archive) as tar:
            tar.extractall(target,filter="data")
        print(f"Restored {name}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    p=commands.add_parser("inventory");p.add_argument("root",type=Path);p.add_argument("--bindings",type=Path)
    p=commands.add_parser("build");p.add_argument("root",type=Path);p.add_argument("--bindings",type=Path)
    p.add_argument("--full",action="store_true");p.add_argument("--test",action="store_true")
    p.add_argument("--python");p.add_argument("--jobs",type=int,default=4);p.add_argument("--cuda-arch")
    p=commands.add_parser("restore-python");p.add_argument("root",type=Path);p.add_argument("profile",choices=sorted(RUNTIMES["profiles"]))
    p.add_argument("artifacts",type=Path);p.add_argument("--python");p.add_argument("--bindings",type=Path);p.add_argument("--manager",default="micromamba")
    p=commands.add_parser("environment");p.add_argument("root",type=Path);p.add_argument("--bindings",type=Path)
    p=commands.add_parser("unpack");p.add_argument("root",type=Path);p.add_argument("artifacts",type=Path)
    p=commands.add_parser("import-published-sdk");p.add_argument("root",type=Path);p.add_argument("archive",type=Path)
    p=commands.add_parser("import-published-runtime");p.add_argument("root",type=Path);p.add_argument("archive",type=Path)
    p=commands.add_parser("import-original-components");p.add_argument("root",type=Path);p.add_argument("artifacts",type=Path)
    p=commands.add_parser("import-native-debs");p.add_argument("root",type=Path);p.add_argument("component",choices=("tbb","openfoam"));p.add_argument("artifacts",type=Path)
    p=commands.add_parser("browser");p.add_argument("root",type=Path);p.add_argument("archive",type=Path)
    p=commands.add_parser("bootstrap");p.add_argument("root",type=Path);p.add_argument("--bindings",type=Path)
    p.add_argument("--native-assets",type=Path);p.add_argument("--published-sdk",type=Path);p.add_argument("--published-runtime",type=Path);p.add_argument("--native-debs",type=Path);p.add_argument("--original-components",type=Path);p.add_argument("--published-node",type=Path);p.add_argument("--browser-tar",type=Path)
    p.add_argument("--wheelhouses",type=Path);p.add_argument("--profiles",nargs="+",choices=sorted(RUNTIMES["profiles"]))
    p.add_argument("--all-runtimes",action="store_true");p.add_argument("--python");p.add_argument("--manager",default="micromamba")
    p.add_argument("--full",action="store_true");p.add_argument("--test",action="store_true");p.add_argument("--jobs",type=int,default=4);p.add_argument("--cuda-arch")
    args=parser.parse_args()
    if args.command=="import-published-sdk":
        import_published_sdk(args.root.resolve(),args.archive.resolve())
        sys.exit(0)
    if args.command=="import-published-runtime":
        import_published_runtime(args.root.resolve(),args.archive.resolve())
        sys.exit(0)
    if args.command=="import-original-components":
        import_original_components(args.root.resolve(),args.artifacts.resolve())
        sys.exit(0)
    if args.command=="import-native-debs":
        import_native_debs(args.root.resolve(),args.component,args.artifacts.resolve())
        sys.exit(0)
    if args.command=="browser":
        args.root.mkdir(parents=True,exist_ok=True)
        (args.root/"tmp").mkdir(exist_ok=True)
        build_browser(args.root.resolve(),args.archive.resolve())
        sys.exit(0)
    if args.command=="inventory":
        components,_=load_bindings(args.root.resolve(),args.bindings)
        missing=native_preflight(components)
        print(json.dumps({"fullNativeReady":not missing,"missing":missing,"backendCount":len(RUNTIMES["backends"]),
                          "mappedBackends":sum(v["profile"] is not None for v in RUNTIMES["backends"].values())},indent=2))
        sys.exit(bool(missing))
    {"build":build,"restore-python":restore_python,"environment":environment,"unpack":unpack,"bootstrap":bootstrap}[args.command](args)
