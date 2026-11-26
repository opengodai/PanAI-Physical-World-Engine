"""Resolve a serial Foundation 13 installation or a relocated PanAI offline runtime."""
import os
from pathlib import Path
import subprocess


def runtime(bin_dir):
    bin_dir=Path(bin_dir).resolve(strict=True)
    lib=bin_dir.parent/"lib"
    source=next((p for p in bin_dir.parents if (p/"etc/controlDict").is_file()),None)
    if (not source or not (lib/"libOpenFOAM.so").is_file() or
            not all((bin_dir/name).is_file() for name in ("foamRun","gmshToFoam","checkMesh"))):
        raise ValueError("OpenFOAM Foundation 13 runtime is incomplete")
    paths=[str(lib/"dummy"),str(lib)]
    if os.environ.get("LD_LIBRARY_PATH"):
        paths.append(os.environ["LD_LIBRARY_PATH"])
    env=dict(os.environ,WM_PROJECT="OpenFOAM",WM_PROJECT_VERSION="13",WM_OPTIONS="linux64GccDPInt32Opt",
             WM_PROJECT_DIR=str(source),FOAM_ETC=str(source/"etc"),FOAM_LIBBIN=str(lib),
             FOAM_APPBIN=str(bin_dir),LD_LIBRARY_PATH=os.pathsep.join(paths))
    version=subprocess.run([bin_dir/"foamRun","-help"],capture_output=True,text=True,timeout=10,env=env)
    if version.returncode or "Using: OpenFOAM-13 " not in version.stdout+version.stderr:
        raise ValueError("The specified foamRun is not a runnable OpenFOAM Foundation 13 binary")
    return env
