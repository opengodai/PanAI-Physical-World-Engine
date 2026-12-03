"""Read PanAI Float32 camera depth and choose a bounded simulation action."""

import math
import struct


def depth_stop(depth, width, height, near, far, eye, target, speed, stop_distance):
    if type(width) is not int or type(height) is not int or not 16 <= width <= 1920 or not 16 <= height <= 1080:
        raise ValueError("Invalid archived depth image size")
    magic, dimensions, scale, pixels = depth.split(b"\n", 3)
    if (magic != b"Pf" or dimensions != f"{width} {height}".encode("ascii") or scale not in (b"1.0", b"-1.0")
            or len(pixels) != width * height * 4):
        raise ValueError("Depth policy requires the archived Float32 PFM layout")

    # In PFM the rows are stored bottom-first. A symmetric central region is
    # invariant to that ordering and avoids the edges of the camera frustum.
    left, right = width // 4, width - width // 4
    top, bottom = height // 4, height - height // 4
    row = struct.Struct(("<" if scale == b"-1.0" else ">") + "f" * (right - left))
    clearance = math.inf
    valid = 0
    for y in range(top, bottom):
        for value in row.unpack_from(pixels, (y * width + left) * 4):
            if near <= value < far:
                clearance = min(clearance, value)
                valid += 1
    if valid == 0:
        command, reason = [0., 0., 0.], "no-valid-depth"
    elif clearance <= stop_distance:
        command, reason = [0., 0., 0.], "obstacle"
    else:
        x, y = target[0] - eye[0], target[1] - eye[1]
        norm = math.hypot(x, y)
        if norm <= 1e-8:
            raise ValueError("Depth stop requires a forward direction in the world XY plane")
        command, reason = [speed * x / norm, speed * y / norm, 0.], "clear"
    return {"clearanceM": clearance if valid else None, "validSamples": valid, "reason": reason,
            "setVelocityMps": command}
