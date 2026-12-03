"""Create a heavy-duty gearbox casting cavity in millimetres."""

import argparse
from pathlib import Path

import cadquery as cq


def block(size, center, corner=0):
    item = cq.Workplane("XY").box(*size)
    if corner:
        item = item.edges("|Z").fillet(corner)
    return item.translate(center)


def transverse_cylinder(radius, length, center):
    return cq.Solid.makeCylinder(radius, length, cq.Vector(*center), cq.Vector(0, 1, 0))


def housing():
    shell = block((580, 400, 248), (0, 0, 148), 38)
    inner = block((522, 342, 238), (0, 0, 172), 27)
    shell = shell.cut(inner)
    shell = shell.union(block((620, 434, 30), (0, 0, 267), 47).cut(inner))

    for x in (-204, 204):
        for y in (-168, 168):
            shell = shell.union(block((154, 126, 38), (x, y, 25), 14))
    for x in (-185, 0, 185):
        for y in (-204, 204):
            shell = shell.union(block((24, 32, 162), (x, y, 123), 4))

    for x, z, radius, bore in ((-108, 149, 89, 57), (107, 154, 75, 46)):
        for y in (-233, 174):
            shell = shell.union(transverse_cylinder(radius, 59, (x, y, z)))
        shell = shell.cut(transverse_cylinder(bore, 480, (x, -240, z)))

    # Runner and high vent have distinct planar faces for the native mesher.
    shell = shell.union(block((150, 60, 32), (0, -230, 43)))
    shell = shell.union(block((65, 53, 23), (144, 221.5, 267)))
    result = shell.val()
    if not result.isValid() or len(result.Solids()) != 1:
        raise ValueError("The casting cavity must be one valid solid")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    target = parser.parse_args().output
    if target.suffix.lower() != ".step" or target.exists():
        parser.error("Specify a new STEP output path")
    cq.exporters.export(housing(), str(target))
