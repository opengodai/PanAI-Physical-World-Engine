"""Render all IFC members in the validated floor-grillage displacement archive."""

import argparse
import json
import math
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


@lru_cache
def font(size, bold=False):
    return ImageFont.truetype(f"DejaVuSans{'-Bold' if bold else ''}.ttf", size)


def render(result, target):
    report = json.loads((result / "result.json").read_text())
    members = json.loads((result / "member-displacement.json").read_text())
    geometry, values = [], []
    for member in members.values():
        samples = member["samples"]
        points = np.array([s["worldPositionM"] for s in samples], dtype=float)
        displacement = np.array(
            [s["verticalDisplacementM"] for s in samples], dtype=float
        )
        if (
            len(points) < 2
            or not np.isfinite(points).all()
            or not np.isfinite(displacement).all()
        ):
            raise ValueError("Invalid archived member field")
        geometry.append(points)
        values.append(displacement)
    peak = report["equilibrium"]["maximumAbsoluteDisplacementM"]
    if report["members"] != len(members) or not math.isclose(
        peak, max(float(abs(v).max()) for v in values), rel_tol=1e-8
    ):
        raise ValueError(
            "Archived member count or displacement peak differs from the report"
        )
    cloud = np.concatenate(geometry)
    world_center = 0.5 * (cloud.min(axis=0) + cloud.max(axis=0))
    palette = np.array(
        [
            [76, 138, 194],
            [78, 206, 203],
            [206, 221, 110],
            [243, 169, 80],
            [255, 100, 85],
        ]
    )

    def color(value):
        return tuple(
            int(np.interp(value, np.linspace(0, 1, len(palette)), bands))
            for bands in palette.T
        )

    frames = []
    for i in range(32):
        phase = (1 - math.cos(i * math.tau / 32)) / 2
        yaw = math.radians(63 + 9 * math.sin(i * math.tau / 32))
        pitch = math.radians(52 + 13 * phase)
        right = np.array([math.cos(yaw), math.sin(yaw), 0])
        forward = np.array([-math.sin(yaw), math.cos(yaw), 0])
        up = math.sin(pitch) * forward + np.array([0, 0, math.cos(pitch)])
        sight = np.cross(right, up)
        basis = np.stack((right, -up), axis=1)
        moved = [
            p + v[:, None] * np.array([0, 0, 35 * phase])
            for p, v in zip(geometry, values, strict=True)
        ]
        projected = [(p - world_center) @ basis for p in moved]

        # Fit the actual displayed field anew for every view, including the exaggerated deflection.
        extent = np.concatenate(projected)
        low, high = extent.min(axis=0), extent.max(axis=0)
        scale = min(894 / (high[0] - low[0]), 373 / (high[1] - low[1]))
        origin = (low + high) / 2
        canvas_center = np.array([560, 324])
        image = Image.new("RGB", (1120, 640), "#101e2a")
        draw = ImageDraw.Draw(image)
        draw.text(
            (35, 23), "PanAI  /  STEEL VILLA FLOOR SYSTEM", "#eff7fc", font(32, True)
        )
        draw.text(
            (37, 72),
            "IFC member mapping   ·   Full second-floor beam network   ·   Vertical displacement",
            "#a8bed0",
            font(16),
        )
        draw.rounded_rectangle(
            (36, 111, 1084, 532), 13, fill="#162a38", outline="#344e5d"
        )
        wire = []
        for points, xy, disp in zip(moved, projected, values, strict=True):
            xy = (xy - origin) * scale + canvas_center
            for ends, field, coords in zip(
                pairwise(xy), pairwise(disp), pairwise(points), strict=True
            ):
                segment = [tuple(p) for p in ends]
                depth = float((coords[0] + coords[1]) @ sight)
                ratio = abs((field[0] + field[1]) / 2) / peak
                wire.append((depth, segment, ratio))
        ordered = sorted(wire, key=lambda item: item[0])
        for _, coords, _ in ordered:
            draw.line(coords, "#111d27", width=10)
        for _, coords, ratio in ordered:
            draw.line(coords, color(ratio), width=6)
        left = 790
        draw.text((39, 551), f"{len(members)} IFC BEAMS", "#eff7fc", font(19, True))
        draw.text(
            (39, 581),
            f"{report['equilibrium']['elements']:,} elements  ·  {report['equilibrium']['supports']} idealized supports",
            "#a8bed0",
            font(15),
        )
        draw.text((400, 551), f"{peak * 1000:.3f} mm PEAK", "#eff7fc", font(19, True))
        draw.text(
            (400, 581),
            f"Static shape display  ×{35 * phase:04.1f}",
            "#a8bed0",
            font(15),
        )
        draw.text(
            (left, 548), "ABSOLUTE VERTICAL DISPLACEMENT", "#a8bed0", font(13, True)
        )
        for x in range(280):
            draw.line((left + x, 574, left + x, 585), color(x / 279))
        draw.text((left, 590), "0 mm", "#a8bed0", font(13))
        draw.text(
            (left + 280, 590), f"{peak * 1000:.3f} mm", "#a8bed0", font(13), anchor="ra"
        )
        frames.append(image)
    with target.open("xb") as stream:
        frames[0].save(
            stream,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=110,
            loop=0,
            optimize=True,
        )
    print(f"Rendered {len(members)} centered IFC members and {len(frames)} frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.result, args.output)
