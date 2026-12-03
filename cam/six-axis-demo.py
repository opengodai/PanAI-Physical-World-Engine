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


def rotation(axis, degrees):
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    if axis == "X":
        return np.array([[1., 0., 0.], [0., c, -s], [0., s, c]])
    if axis == "Y":
        return np.array([[c, 0., s], [0., 1., 0.], [-s, 0., c]])
    return np.array([[c, -s, 0.], [s, c, 0.], [0., 0., 1.]])


def machine_pose(stock_x, stock_y, tip_z, progress):
    """Program a tilted head and a rotating fixture around the stock centre."""
    a = 13 * math.sin(math.tau * progress)
    b = 15 * math.cos(math.tau * progress + .25)
    c = 31 * math.sin(math.tau * (progress - .12))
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


def apply_tool(stock, centres, tip, axis):
    top = tip + SHANK_END_MM * axis
    low = np.minimum(tip, top) - SHANK_RADIUS_MM
    high = np.maximum(tip, top) + SHANK_RADIUS_MM
    window = tuple(slice(np.searchsorted(axis_points, a), np.searchsorted(axis_points, b, side="right"))
                   for axis_points, a, b in zip(centres, low, high))
    region = stock[window]
    if not region.any():
        return
    dx, dy, dz = np.ix_(*(values[index] - coordinate
                         for values, index, coordinate in zip(centres, window, tip)))
    axial = dx*axis[0] + dy*axis[1] + dz*axis[2]
    radius_squared = dx*dx + dy*dy + dz*dz - axial*axial
    flute = ((axial >= 0) & (axial < FLUTE_LENGTH_MM)
             & (radius_squared <= FLUTE_RADIUS_MM**2))
    shank = ((axial >= FLUTE_LENGTH_MM) & (axial < SHANK_END_MM)
             & (radius_squared <= SHANK_RADIUS_MM**2))
    if (region & shank).any():
        raise RuntimeError("The tool shank intersects remaining stock")
    region[flute] = False


def run(destination, voxel_mm=VOXEL_MM):
    shape = tuple((STOCK_MM / voxel_mm).astype(int))
    origin = np.array([-STOCK_MM[0]/2, -STOCK_MM[1]/2, 0.])
    centres = [start + (np.arange(count)+.5)*voxel_mm for start, count in zip(origin, shape)]
    stock = np.ones(shape, dtype=bool)
    commands_mm_deg = commands()
    samples = np.array(list(swept_samples(commands_mm_deg, voxel_mm)))
    snapshots = np.unique(np.rint(np.linspace(0, len(samples)-1, FRAME_COUNT)).astype(int))
    selected = set(snapshots.tolist())
    states = []
    removed = []
    for index, axes in enumerate(samples):
        apply_tool(stock, centres, *tool_in_stock(axes))
        if index in selected:
            states.append(stock.copy())
            removed.append((stock.size-np.count_nonzero(stock))*voxel_mm**3)

    axis_ranges = np.ptp(samples, axis=0)
    if removed[0] != 0 or removed[-1] <= 0 or not np.all(axis_ranges > 1):
        raise RuntimeError("The demonstration did not exercise all axes and remove stock")
    if np.any(np.diff(removed) < 0) or not stock[:, :, 0].all():
        raise RuntimeError("Removed material reappeared or cut reached the fixture plane")

    np.savez_compressed(destination, axes_mm_deg=samples[snapshots], stock=np.stack(states),
                        removed_mm3=removed, voxel_mm=voxel_mm, origin_mm=origin,
                        axis_ranges_mm_deg=axis_ranges, sampled_poses=len(samples),
                        flute_radius_mm=FLUTE_RADIUS_MM, flute_length_mm=FLUTE_LENGTH_MM,
                        shank_radius_mm=SHANK_RADIUS_MM, shank_end_mm=SHANK_END_MM)
    print(f"{len(samples)} poses, X/Y/Z/A/B/C ranges {axis_ranges.round(2).tolist()}, "
          f"{removed[-1]:.1f} mm³ removed; stock/fixture plane and shank checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Write the replay as a NumPy .npz file")
    parser.add_argument("--voxel-mm", type=float, choices=(.5, .25), default=VOXEL_MM,
                        help="Stock voxel size in millimetres")
    args = parser.parse_args()
    run(args.output, args.voxel_mm)
