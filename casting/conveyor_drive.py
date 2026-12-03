"""Create the nominal components of a mining conveyor drive and head station in mm."""

import argparse
import json
import math
from pathlib import Path

import cadquery as cq
from gearbox_housing import block, housing


def cylinder(radius, length, origin, axis=(0, 1, 0)):
    return cq.Solid.makeCylinder(radius, length, cq.Vector(*origin), cq.Vector(*axis))


def station():
    groups = {key: [] for key in ("frame", "drum", "drive", "belt", "guards")}

    def add(group, name, geometry, color):
        shape = geometry.val() if isinstance(geometry, cq.Workplane) else geometry
        if not shape.isValid() or len(shape.Solids()) != 1:
            raise ValueError(f"Invalid CAD component: {name}")
        groups[group].append((name, shape, color))

    steel, grey, motor, yellow = "#284658", "#8b9da8", "#267482", "#dfa723"
    # Welded bed, columns, cross-members, drive platform and bearing plinths.
    for side in (-1, 1):
        y = side * 445
        add(
            "frame",
            f"longitudinal-{side}",
            block((2920, 95, 120), (1210, y, 355), 8),
            steel,
        )
        for x in (0, 1170, 2530):
            add(
                "frame",
                f"leg-{side}-{x}",
                block((116, 108, 295), (x, y, 167), 8),
                steel,
            )
            add(
                "frame", f"foot-{side}-{x}", block((208, 178, 22), (x, y, 11), 10), grey
            )
    for x in (0, 650, 1300, 1950, 2600):
        add("frame", f"crossmember-{x}", block((86, 1000, 99), (x, 0, 353), 7), steel)
    for x in (-195, 465):
        add(
            "frame",
            f"drive-pedestal-{x}",
            block((130, 1640, 150), (x, -1390, 300), 10),
            steel,
        )
        for y in (-870, -1835):
            add(
                "frame",
                f"drive-leg-{x}-{y}",
                block((130, 140, 229), (x, y, 119), 10),
                steel,
            )
    add(
        "frame",
        "motor-and-reducer-deck",
        block((790, 1580, 44), (135, -1390, 398), 16),
        steel,
    )
    for x in (0, 2600):
        for side in (-1, 1):
            y = side * 436
            add(
                "frame",
                f"bearing-riser-{x}-{side}",
                block((244, 148, 273), (x, y, 536), 9),
                steel,
            )

    # Head shaft, drum lagging and outboard bearing housings. Nominal bore and shaft match.
    roller_axis_z, belt_half_width = 740, 380
    for x in (0, 2600):
        add("drum", f"shaft-{x}", cylinder(57, 1190, (x, -595, roller_axis_z)), grey)
        drum = cylinder(174, 768, (x, -384, roller_axis_z)).cut(
            cylinder(57, 780, (x, -390, roller_axis_z))
        )
        add("drum", f"lagged-drum-{x}", drum, "#42515a")
        for side in (-1, 1):
            y = side * 444
            pedestal = block((219, 115, 157), (x, y, 730), 19).val()
            bore = cylinder(57, 135, (x, y - 67.5, roller_axis_z))
            add("drum", f"split-bearing-{x}-{side}", pedestal.cut(bore), grey)
    for x in (490, 1030, 1570, 2110):
        add("drum", f"return-idler-{x}", cylinder(45, 854, (x, -427, 508)), grey)
        add("drum", f"carry-idler-{x}", cylinder(49, 854, (x, -427, 865)), grey)

    # Previous cast housing is reused at the actual shaft elevation.
    add(
        "drive",
        "reducer-lower-housing",
        housing().translate((108, -900, 591)),
        "#386477",
    )
    lid = block((625, 437, 29), (108, -900, 882), 45)
    lid = lid.union(block((302, 220, 22), (108, -900, 906), 20))
    add("drive", "bolted-reducer-cover", lid, "#386477")
    for x in (-141, 357):
        for y in (-1044, -975, -825, -756):
            add(
                "drive",
                f"cover-bolt-{x}-{y}",
                cylinder(14, 11, (x, y, 896), (0, 0, 1)),
                grey,
            )
    for x, y, z, length, r in ((0, -728, 740, 133, 58), (215, -1250, 745, 117, 42)):
        add(
            "drive", f"coupling-hub-{x}", cylinder(r + 28, length, (x, y, z)), "#b47c36"
        )
        add(
            "drive",
            f"coupling-insert-{x}",
            cylinder(r + 35, 24, (x, y + length / 2, z)),
            "#35393e",
        )
    body = cylinder(217, 690, (215, -1970, 745))
    add("drive", "motor-frame", body, motor)
    for y in range(-1945, -1290, 44):
        fin = cylinder(242, 12, (215, y, 745)).cut(cylinder(216, 14, (215, y - 1, 745)))
        add("drive", f"motor-fin-{y}", fin, "#31919a")
    add("drive", "fan-end-shield", cylinder(230, 113, (215, -2069, 745)), "#267482")
    add(
        "drive",
        "terminal-box",
        block((188, 170, 112), (215, -1680, 965), 17),
        "#267482",
    )
    for x in (40, 390):
        add(
            "drive",
            f"motor-foot-{x}",
            block((126, 440, 112), (x, -1655, 479), 10),
            motor,
        )
    for x in (-125, 341):
        add(
            "drive",
            f"reducer-support-{x}",
            block((112, 310, 183), (x, -900, 511), 12),
            steel,
        )

    # An exact closed belt section, extruded at full belt width.
    belt = (
        cq.Workplane("XZ", origin=(0, belt_half_width, roller_axis_z))
        .slot2D(2600 + 2 * 187, 2 * 187)
        .slot2D(2600 + 2 * 174, 2 * 174)
        .extrude(2 * belt_half_width)
        .translate((1300, 0, 0))
    )
    add("belt", "closed-conveyor-belt", belt, "#303b43")

    for y in (-488, 488):
        add(
            "guards",
            f"side-rail-{y}",
            block((2625, 34, 37), (1310, y, 987), 10),
            yellow,
        )
        for x in (18, 645, 1280, 1940, 2582):
            add("guards", f"post-{x}-{y}", block((45, 36, 559), (x, y, 703), 6), yellow)
    for x in (0, 2600):
        add(
            "guards",
            f"head-crossbrace-{x}",
            block((42, 1019, 42), (x, 0, 991), 8),
            yellow,
        )
    return groups


def export(output):
    groups = station()
    output.mkdir()
    assembly = cq.Assembly(name="conveyor_head_drive_station")
    report = {
        "units": "mm",
        "widthMm": 760,
        "pulleyCentreDistanceMm": 2600,
        "stages": [],
    }
    for stage, components in groups.items():
        component_list = []
        for name, shape, hue in components:
            rgb = tuple(int(hue[i : i + 2], 16) / 255 for i in (1, 3, 5))
            assembly.add(shape, name=name, color=cq.Color(*rgb))
            component_list.append(
                {"name": name, "color": hue, "solids": len(shape.Solids())}
            )
        compound = cq.Compound.makeCompound([shape for _, shape, _ in components])
        cq.exporters.export(compound, str(output / f"{stage}.step"))
        report["stages"].append({"id": stage, "components": component_list})
    assembly.export(str(output / "conveyor-drive.step"))
    report["components"] = sum(len(entries) for entries in groups.values())
    report["solids"] = sum(
        len(shape.Solids()) for entries in groups.values() for _, shape, _ in entries
    )
    report["nominalBeltSpeedMpsAt60Rpm"] = math.pi * 0.348
    (output / "assembly.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        type=Path,
        help="New directory for STEP assemblies and component manifest",
    )
    export(parser.parse_args().output)
