"""Simulate an enclosed X/Y/Z + A/B head + C table milling demonstration.

Run with Python and NumPy. The resulting archive contains machine positions and
voxel occupancy for visualization. Axis commands are local virtual-machine
coordinates, not a machine-specific NC program.
"""

import argparse
import math
from pathlib import Path

import numpy as np


STOCK_MM = np.array([60., 44., 16.])
VOXEL_MM = .50
FLUTE_RADIUS_MM = 3.20
FLUTE_LENGTH_MM = 11.5
SHANK_RADIUS_MM = 3.7
SHANK_END_MM = 28.
FRAME_COUNT = 47
POCKET_TOOL = (FLUTE_RADIUS_MM, FLUTE_LENGTH_MM, SHANK_RADIUS_MM, SHANK_END_MM)
RELIEF_TOOL = (.85, 5.4, 1.55, 28.)
RELIEF_FLOOR_MM = 13.


def rotation(axis, degrees):
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    if axis == "X":
        return np.array([[1., 0., 0.], [0., c, -s], [0., s, c]])
    if axis == "Y":
        return np.array([[c, 0., s], [0., 1., 0.], [-s, 0., c]])
    return np.array([[c, -s, 0.], [s, c, 0.], [0., 0., 1.]])


def machine_pose(stock_x, stock_y, tip_z, progress, *, relief=False):
    """Program a tilted head and a rotating fixture around the stock centre."""
    a = 13 * math.sin(math.tau * progress)
    b = 15 * math.cos(math.tau * progress + .25)
    c = 31 * math.sin(math.tau * (progress - .12))
    if relief:
        # The small head angles leave clearance beside the raised letter walls.
        a *= .22
        b *= .22
        c *= .65
    xyz = rotation("Z", c) @ [stock_x, stock_y, tip_z]
    return np.r_[xyz, a, b, c]


def commands():
    """Raster a shallow freeform pocket with a short diagonal lead-in."""
    raster = []
    rows = np.linspace(-14.5, 14.5, 10)
    for index, y in enumerate(rows):
        xs = np.linspace(-23, 23, 37)
        if index % 2:
            xs = xs[::-1]
        raster.extend((x, y) for x in xs)
    result = []
    x, y = raster[0]
    result.append(machine_pose(x-2, y, 22, 0))
    result.append(machine_pose(x-2, y, 16.8, 0))
    for index, (x, y) in enumerate(raster):
        u = index / (len(raster)-1)
        z = 11.5 + 1.0*math.sin(x*.155) + .65*math.cos(y*.23)
        result.append(machine_pose(x, y, z, u))
    x, y = raster[-1]
    result.append(machine_pose(x, y, 23, 1))
    return np.array(result)


def relief_strokes():
    """Centre lines of the five PanAI glyphs in stock coordinates (mm)."""
    loop = np.linspace(-math.pi/2, 3*math.pi/2, 33)
    bowl = np.linspace(-math.pi/2, math.pi/2, 17)
    shoulder = np.linspace(math.pi, 0, 17)
    return (
        [(-26, -7), (-26, 8), (-23, 8)],
        np.column_stack((-23 + 3.3*np.cos(bowl), 4 + 4*np.sin(bowl))),
        [(-23, 0), (-26, 0)],
        np.column_stack((-11.5 + 3.5*np.cos(loop), -2.5 + 4.5*np.sin(loop))),
        [(-8, 2), (-8, -7)],
        [(-2, -7), (-2, 2)],
        np.column_stack((1.5 + 3.5*np.cos(shoulder), -1.5 + 3.5*np.sin(shoulder))),
        [(5, -1.5), (5, -7)],
        [(10, -7), (15.5, 8), (21, -7)],
        [(11.4, -3.2), (19.6, -3.2)],
        [(26, -7), (26, 8)],
    )


def relief_stroke_distance(xy):
    points = np.asarray(xy)
    distance = np.full(points.shape[:-1], np.inf)
    for stroke in relief_strokes():
        vertices = np.asarray(stroke)
        for start, end in zip(vertices[:-1], vertices[1:]):
            segment = end - start
            offset = points - start
            t = np.clip((offset @ segment) / (segment @ segment), 0, 1)
            distance = np.minimum(distance, np.linalg.norm(offset - t[..., None]*segment, axis=-1))
    return distance


def relief_commands():
    """Clear the stock face around the strokes with retracts across islands."""
    xs = np.linspace(-30.8, 30.8, 155)
    ys = np.linspace(-22.8, 22.8, 65)
    grid = np.stack(np.meshgrid(xs, ys), axis=-1)
    clear = relief_stroke_distance(grid) >= 2.24
    result = []
    for row, y in enumerate(ys):
        allowed = clear[row]
        bounds = np.flatnonzero(np.diff(np.r_[False, allowed, False]))
        intervals = [(xs[left], xs[right - 1]) for left, right in bounds.reshape(-1, 2)]
        if row % 2:
            intervals = [(right, left) for left, right in reversed(intervals)]
        for start, end in intervals:
            steps = max(1, math.ceil(abs(end - start) / 3))
            cut = [(x, RELIEF_FLOOR_MM) for x in np.linspace(start, end, steps + 1)]
            for x, z in [(start, 19.5), *cut, (end, 19.5)]:
                across = (x - xs[0]) / (xs[-1] - xs[0])
                progress = (row + .8 * across) / (len(ys) - .2)
                result.append(machine_pose(x, y, z, progress, relief=True))
    x, y = xs[-1], ys[-1]
    result.append(machine_pose(x, y, 24., 1., relief=True))
    return np.array(result)


def tool_in_stock(pose):
    x, y, z, a, b, c = pose
    inverse_table = rotation("Z", -c)
    head = rotation("Y", b) @ rotation("X", a)
    return inverse_table @ [x, y, z], (inverse_table @ head)[:, 2]


def swept_samples(poses, voxel_mm):
    # Include translational and angular movement in the sample spacing so that
    # a rotary-only block also checks more than its two endpoints.
    yield poses[0]
    for start, end in zip(poses[:-1], poses[1:]):
        travel = np.linalg.norm(end[:3] - start[:3])
        rotary = np.max(np.abs(end[3:] - start[3:]))
        steps = max(1, math.ceil(travel / (voxel_mm * .55)), math.ceil(rotary / .6))
        for n in range(1, steps + 1):
            yield start + (end - start) * (n / steps)


def apply_tool(stock, centres, tip, axis, tool=POCKET_TOOL):
    flute_radius, flute_length, shank_radius, shank_end = tool
    top = tip + shank_end * axis
    low = np.minimum(tip, top) - shank_radius
    high = np.maximum(tip, top) + shank_radius
    window = tuple(slice(np.searchsorted(axis_points, a), np.searchsorted(axis_points, b, side="right"))
                   for axis_points, a, b in zip(centres, low, high))
    region = stock[window]
    if not region.any():
        return
    dx, dy, dz = np.ix_(*(values[index] - coordinate
                         for values, index, coordinate in zip(centres, window, tip)))
    axial = dx*axis[0] + dy*axis[1] + dz*axis[2]
    radius_squared = dx*dx + dy*dy + dz*dz - axial*axial
    flute = ((axial >= 0) & (axial < flute_length)
             & (radius_squared <= flute_radius**2))
    shank = ((axial >= flute_length) & (axial < shank_end)
             & (radius_squared <= shank_radius**2))
    if (region & shank).any():
        raise RuntimeError("The tool shank intersects remaining stock")
    region[flute] = False


def run(destination, voxel_mm=VOXEL_MM, *, relief=False):
    shape = tuple((STOCK_MM / voxel_mm).astype(int))
    origin = np.array([-STOCK_MM[0]/2, -STOCK_MM[1]/2, 0.])
    centres = [start + (np.arange(count)+.5)*voxel_mm for start, count in zip(origin, shape)]
    stock = np.ones(shape, dtype=bool)
    tool = RELIEF_TOOL if relief else POCKET_TOOL
    commands_mm_deg = relief_commands() if relief else commands()
    samples = np.array(list(swept_samples(commands_mm_deg, voxel_mm)))
    snapshots = np.unique(np.rint(np.linspace(0, len(samples)-1, FRAME_COUNT)).astype(int))
    selected = set(snapshots.tolist())
    states = []
    removed = []
    for index, axes in enumerate(samples):
        apply_tool(stock, centres, *tool_in_stock(axes), tool)
        if index in selected:
            states.append(stock.copy())
            removed.append((stock.size-np.count_nonzero(stock))*voxel_mm**3)

    axis_ranges = np.ptp(samples, axis=0)
    if removed[0] != 0 or removed[-1] <= 0 or not np.all(axis_ranges > 1):
        raise RuntimeError("The demonstration did not exercise all axes and remove stock")
    if np.any(np.diff(removed) < 0) or not stock[:, :, 0].all():
        raise RuntimeError("Removed material reappeared or cut reached the fixture plane")
    if relief:
        dist = relief_stroke_distance(np.stack(np.meshgrid(*centres[:2], indexing="ij"), axis=-1))
        top = stock[:, :, -1]
        if not top[dist <= 1.10].all() or top[dist >= 2.70].any():
            raise RuntimeError("The cut did not preserve the strokes and clear the background")

    np.savez_compressed(destination, axes_mm_deg=samples[snapshots], stock=np.stack(states),
                        removed_mm3=removed, voxel_mm=voxel_mm, origin_mm=origin,
                        axis_ranges_mm_deg=axis_ranges, sampled_poses=len(samples),
                        flute_radius_mm=tool[0], flute_length_mm=tool[1],
                        shank_radius_mm=tool[2], shank_end_mm=tool[3])
    print(f"{len(samples)} poses, X/Y/Z/A/B/C ranges {axis_ranges.round(2).tolist()}, "
          f"{removed[-1]:.1f} mm³ removed; stock/fixture plane and shank checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Write the replay as a NumPy .npz file")
    parser.add_argument("--voxel-mm", type=float, choices=(.5, .25), default=VOXEL_MM,
                        help="Stock voxel size in millimetres")
    parser.add_argument("--relief", action="store_true", help="Mill a raised PanAI inscription")
    args = parser.parse_args()
    run(args.output, args.voxel_mm, relief=args.relief)
