"""Read the ASCII polyMesh and scalar fields written by the OpenFOAM casting case."""
import math
import re


def foam_list(path, item):
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(), flags=re.S)
    body = re.fullmatch(r"\s*FoamFile\s*\{[^}]*\}\s*(\d+)\s*(?:\((.*)\)|\{([^{}]*)\})\s*", text, re.S)
    if not body:
        raise ValueError(f"Invalid ASCII polyMesh list in {path.name}")
    count = int(body[1])
    if body[3] is not None:
        if not re.fullmatch(item, body[3].strip()):
            raise ValueError(f"Invalid uniform list in {path.name}")
        return [body[3].strip()] * count
    parts = re.findall(item, body[2])
    if len(parts) != count or re.sub(item, "", body[2]).strip():
        raise ValueError(f"Invalid entries in {path.name}")
    return parts


def scalars(path, count):
    text = path.read_text()
    match = re.search(r"\binternalField\s+(?:uniform\s+([^;\s]+)|nonuniform\s+List<scalar>\s+(\d+)\s*\(([^()]*)\))\s*;", text)
    if not match:
        raise ValueError(f"Missing internal field in {path.name}")
    if match[1] is not None:
        values = [float(match[1])] * count
    else:
        values = list(map(float, match[3].split()))
        if int(match[2]) != count or len(values) != count:
            raise ValueError(f"Wrong cell count in {path.name}")
    if not all(map(math.isfinite, values)):
        raise ValueError(f"Non-finite field in {path.name}")
    return values


def tetrahedra(mesh):
    pts = [tuple(map(float, s[1:-1].split())) for s in foam_list(mesh / "points", r"\([^()]+\)")]
    faces = [tuple(map(int, s[s.index("(")+1:-1].split())) for s in foam_list(mesh / "faces", r"3\s*\([\d\s]+\)")]
    owners = list(map(int, foam_list(mesh / "owner", r"\d+")))
    neighbours = list(map(int, foam_list(mesh / "neighbour", r"\d+")))
    if len(owners) != len(faces) or len(neighbours) > len(owners) or not owners:
        raise ValueError("Invalid polyMesh addressing")
    count = 1 + max(max(owners), max(neighbours, default=-1))
    if count > len(faces):
        raise ValueError("Invalid cell labels")
    cells = [set() for _ in range(count)]
    for f, (face, owner) in enumerate(zip(faces, owners)):
        if len(face) != 3 or max(face) >= len(pts):
            raise ValueError("Expected triangular faces referencing valid points")
        cells[owner].update(face)
        if f < len(neighbours):
            cells[neighbours[f]].update(face)
    for vertices in cells:
        if len(vertices) != 4:
            raise ValueError("State transfer requires linear tetrahedral cells")
        p, q, r, s = [pts[i] for i in sorted(vertices)]
        a, b, c = ([v[d] - p[d] for d in range(3)] for v in (q, r, s))
        volume = abs(sum(a[i] * (b[(i+1)%3]*c[(i+2)%3] - b[(i+2)%3]*c[(i+1)%3]) for i in range(3))) / 6
        center = [sum(axis)/4 for axis in zip(p, q, r, s, strict=True)]
        if len(center) != 3 or not math.isfinite(volume) or volume <= 0:
            raise ValueError("Degenerate polyMesh cell")
        yield center, volume


def bounded_solid(cells, metal, solid):
    # VoF source correction and alpha transport are segregated. At an advecting
    # front a small amount of solid may still occupy metal from the previous step.
    if any(not -1e-7 <= s <= 1+1e-7 for s in solid):
        raise ValueError("Invalid source solid fraction")
    bounded = [min(a, max(0., s)) for a, s in zip(metal, solid)]
    volume = [v for _, v in cells]
    changes = [(s-b)*v for s,b,v in zip(solid, bounded, volume)]
    moved = math.fsum(abs(v) for v in changes)
    total = math.fsum(a*v for a,v in zip(metal,volume))
    if moved > 1e-4 * total:
        raise ValueError("Source solid/metal mismatch exceeds 0.01% of the metal volume")
    raw_volume = math.fsum(s*v for s,v in zip(solid,volume))
    target = min(total,max(0.,raw_volume))
    if abs(target-raw_volume) > 1e-12*total:
        raise ValueError("Total source solid volume lies outside its metal volume")
    delta = math.fsum(changes) + (target-raw_volume)
    if delta:
        room = [a-b if s > 0 else 0. for a,b,s in zip(metal,bounded,solid)] if delta > 0 else bounded
        capacity = math.fsum(r*v for r,v in zip(room,volume))
        if abs(delta) > capacity:
            raise ValueError("Source solid volume cannot fit within the supplied metal")
        bounded = [min(a,max(0.,b + delta/capacity*r)) for a,b,r in zip(metal,bounded,room)]
    return bounded, moved, raw_volume


def export_state(case, time, alloy):
    thermal = alloy is not None
    cells = list(tetrahedra(case / "constant/polyMesh"))
    count = len(cells)
    metal = scalars(time / "alpha.metal", count)
    if any(not -1e-7 <= a <= 1+1e-7 for a in metal):
        raise ValueError("Metal fraction outside numerical tolerance")
    metal = [min(1.,max(0.,a)) for a in metal]
    temp = scalars(time / "T.metal", count) if thermal else None
    solid, moved, raw_solid = (bounded_solid(cells, metal, scalars(time / "alpha.metal.solid", count))
                               if thermal else (None, None, None))
    volumes, occupied, frozen, energies = [], [], [], []
    with (case / "cell-state.tsv").open("x", encoding="ascii") as stream:
        stream.write(f"PANAI_FILL_V1 {'thermal' if thermal else 'isothermal'} {count}\n")
        for i, (center, volume) in enumerate(cells):
            a = metal[i]
            row = [*center, volume, a]
            volumes.append(volume)
            occupied.append(volume * a)
            if thermal:
                if temp[i] <= 0 or not -1e-7 <= solid[i] <= a + 1e-7:
                    raise ValueError("Invalid metal temperature or absolute solid fraction")
                f = min(a, max(0., solid[i]))
                frozen.append(volume * f)
                rho, cp, solidus, latent = alloy
                energies.append(volume*rho*(a*cp*(temp[i]-solidus) + (a-f)*latent))
                row.extend([temp[i], f])
            stream.write("\t".join(format(v, ".17g") for v in row) + "\n")
    return {"cells": count, "meshVolumeM3": math.fsum(volumes), "metalVolumeM3": math.fsum(occupied),
            "solidVolumeM3": math.fsum(frozen) if thermal else None,
            "maximumSolidFraction": max(solid) if thermal else None,
            "enthalpyJ": math.fsum(energies) if thermal else None, "solidCorrectionVolumeM3": moved,
            "sourceSolidVolumeM3": raw_solid}
