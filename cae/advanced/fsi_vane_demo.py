"""Generate a three-dimensional flexible-vane FSI case in SI units."""

import argparse
from itertools import product
import json
from pathlib import Path

from check import mesh


CORNERS = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
           (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))
FACES = (
    ((-1, 0, 0), (0, 4, 7, 3)), ((1, 0, 0), (1, 2, 6, 5)),
    ((0, -1, 0), (0, 1, 5, 4)), ((0, 1, 0), (3, 7, 6, 2)),
    ((0, 0, -1), (0, 3, 2, 1)), ((0, 0, 1), (4, 5, 6, 7)),
)


def grid(cells, axes, tags):
    """Extract compact vertices, hexahedra and outward boundary quads."""
    ids = {}
    points, hexes, surface = [], [], []
    for i, j, k in sorted(cells):
        corners = []
        for di, dj, dk in CORNERS:
            key = i+di, j+dj, k+dk
            if key not in ids:
                ids[key] = len(points)
                points.append(tuple(axis[n] for axis, n in zip(axes, key, strict=True)))
            corners.append(ids[key])
        hexes.append((1, 5, corners))
        for side, ((di, dj, dk), face) in enumerate(FACES):
            neighbor = i+di, j+dj, k+dk
            if neighbor not in cells:
                surface.append((tags(side, neighbor), 3, [corners[n] for n in face]))
    return points, hexes, surface


def fluid_mesh(path, points, cells, faces, names):
    elements = [(3, tag, ids) for tag, _, ids in faces]
    elements.extend((5, len(names)+1, ids) for _, _, ids in cells)
    path.write_text(
        "$MeshFormat\n2.2 0 8\n$EndMeshFormat\n"
        f"$PhysicalNames\n{len(names)+1}\n"
        + "".join(f'2 {i} "{name}"\n' for i, name in enumerate(names, 1))
        + f'3 {len(names)+1} "air"\n$EndPhysicalNames\n'
        + f"$Nodes\n{len(points)}\n"
        + "".join(f"{i} {x:.12g} {y:.12g} {z:.12g}\n" for i, (x, y, z) in enumerate(points, 1))
        + f"$EndNodes\n$Elements\n{len(elements)}\n"
        + "".join(f"{i} {kind} 2 {tag} {tag} " + " ".join(str(n+1) for n in ids) + "\n"
                  for i, (kind, tag, ids) in enumerate(elements, 1))
        + "$EndElements\n"
    )


def write_case(output, steps):
    # Duct length 240 mm, height 80 mm and depth 36 mm.
    # The vane is 4 mm thick, 48 mm tall and 24 mm wide, with gaps at both sides.
    xs = [i*.008 for i in range(11)] + [.089, .093] + [i*.008 for i in range(13, 31)]
    ys = [i*.008 for i in range(11)]
    zs = [i*.006 for i in range(7)]
    axes = xs, ys, zs
    vane = set(product((11,), range(6), range(1, 5)))
    flow = set(product(*(range(len(axis)-1) for axis in axes))) - vane
    names = "inlet", "outlet", "duct", "vane"

    def fluid_tag(side, neighbor):
        if neighbor in vane:
            return 4
        return side+1 if side < 2 else 3

    def solid_tag(side, _neighbor):
        return 2 if side == 2 else 1

    output.mkdir()
    fluid_mesh(output/"duct.msh", *grid(flow, axes, fluid_tag), names)
    mesh(output/"vane.mesh", grid(vane, axes, solid_tag))
    case = {
        "schema": "panai.fsi.si.v1", "fluidMesh": "duct.msh", "solidMesh": "vane.mesh",
        "materials": {"1": {"youngPa": 2.4e6, "poisson": .35, "density": 1150}},
        "supports": [[2, "xyz"]], "solidBoundary": 1,
        "boundaries": {
            "inlet": {"type": "velocity", "velocity": [2.4, 0, 0]},
            "outlet": {"type": "pressure", "pressurePa": 0},
            "duct": {"type": "wall"}, "vane": {"type": "coupled"},
        },
        "fluidDensity": 1.2, "kinematicViscosity": .000015,
        "dt": .002, "steps": steps, "relativeTolerance": .0001,
        "displacementToleranceM": 5e-8, "forceToleranceN": 2e-7,
        "maxIterations": 24,
    }
    (output/"case.json").write_text(json.dumps(case, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New case directory")
    parser.add_argument("--steps", type=int, default=36)
    args = parser.parse_args()
    if args.steps <= 0:
        parser.error("--steps must be positive")
    write_case(args.output, args.steps)
