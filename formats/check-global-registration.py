"""Check the CLI against a known rigid transform outside ICP's capture range."""
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile


def cloud():
    rng = random.Random(518)
    # Distinct curved patches provide a mix of radii and surface normals.
    for offset, radius in [((0, 0, 0), 1.0), ((1.8, .4, .15), .58), ((-.5, 1.4, .7), .37)]:
        for _ in range(300):
            z = rng.uniform(-.85, .93)
            angle = rng.uniform(0, 5.6)
            ring = math.sqrt(1 - z*z)
            normal = (ring*math.cos(angle), ring*math.sin(angle), z)
            yield tuple(o + radius*n for o, n in zip(offset, normal)), normal


def rotate(point):
    x, y, z = point
    return -.6*x - .8*y, .8*x - .6*y, z


def ply(path, points, normals=True):
    header = ["ply", "format ascii 1.0", f"element vertex {len(points)}"]
    keys = ("x", "y", "z", "nx", "ny", "nz") if normals else ("x", "y", "z")
    header += [f"property double {key}" for key in keys]
    rows = [" ".join(format(value, ".17g") for value in (xyz + normal if normals else xyz))
            for xyz, normal in points]
    path.write_text("\n".join(header + ["end_header"] + rows) + "\n", encoding="ascii")


tool, device = sys.argv[1:]
translation = (8., -3., 2.)
expected = [[-.6, -.8, 0, 8], [.8, -.6, 0, -3], [0, 0, 1, 2], [0, 0, 0, 1]]
source = list(cloud())
target = [(tuple(p+t for p, t in zip(rotate(point), translation)), rotate(normal))
          for point, normal in source]
random.Random(777).shuffle(target)
with tempfile.TemporaryDirectory(dir=".") as path:
    a, b = Path(path)/"a.ply", Path(path)/"b.ply"
    ply(a, source)
    ply(b, target[40:])
    cmd = [tool, str(a), str(b), "0.08", "--device", device]
    local = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if local.returncode != 65 or "correspondences" not in local.stderr:
        raise RuntimeError(f"Local ICP should fail: {local.stderr} {local.stdout}")
    for normals in (True, False):
        ply(a, source, normals=normals)
        ply(b, target[40:], normals=normals)
        global_result = subprocess.run(cmd + ["--global", "0.16"], capture_output=True,
                                       text=True, timeout=180)
        if global_result.returncode:
            raise RuntimeError(global_result.stderr + global_result.stdout)
        result = json.loads(global_result.stdout)
        error = max(abs(value-ref) for row, ref_row in zip(result["sourceToTarget"], expected)
                    for value, ref in zip(row, ref_row))
        if result["initialization"] != "fpfh-ransac" or result["backend"] != device.split(":")[0]:
            raise RuntimeError(f"Wrong registration path: {result}")
        if result["fitness"] < .90 or result["inlierRmse"] > .012 or error > .01:
            raise RuntimeError(f"Incorrect global transform: {result}")
        print(json.dumps({"inputNormals": normals, **result}))
