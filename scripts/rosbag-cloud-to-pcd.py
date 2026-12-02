#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["rosbags==0.11.11", "numpy>=2"]
# ///
"""Read one archived PointCloud2 message and stream a binary XYZ PCD."""

import argparse
from itertools import islice
import json
from pathlib import Path
import sys

import numpy as np
from rosbags.highlevel import AnyReader, AnyReaderError
from rosbags.typesys import Stores, get_typestore


def points(message):
    width, height, step, stride = message.width, message.height, message.point_step, message.row_step
    if (width < 1 or height < 1 or width * height > 2_000_000 or not 12 <= step <= 4096
            or stride < width * step or stride * height > 128 * 1024 * 1024
            or len(message.data) != stride * height):
        raise ValueError("Invalid or oversized PointCloud2 layout")
    names = list("xyz")
    formats, offsets, ranges = [], [], []
    order = ">" if message.is_bigendian else "<"
    for name in names:
        matches = [item for item in message.fields if item.name == name]
        if len(matches) != 1:
            raise ValueError(f"Expected one PointCloud2 field {name}")
        field = matches[0]
        size = {7: 4, 8: 8}.get(field.datatype)
        if field.count != 1 or not size or not 0 <= field.offset <= step - size:
            raise ValueError(f"Invalid FLOAT32/FLOAT64 PointCloud2 field {name}")
        formats.append(order + f"f{size}")
        offsets.append(field.offset)
        ranges.append(set(range(field.offset, field.offset + size)))
    if len(set.union(*ranges)) != sum(map(len, ranges)):
        raise ValueError("PointCloud2 XYZ fields overlap")
    dtype = np.dtype({"names": names, "formats": formats, "offsets": offsets, "itemsize": step})
    cloud = np.ndarray((height, width), dtype=dtype, buffer=message.data, strides=(stride, step))
    xyz = np.column_stack([cloud[name].ravel() for name in names])
    visible = xyz[np.isfinite(xyz).all(axis=1)]
    if not len(visible) or np.max(np.abs(visible)) > 1e7:
        raise ValueError("Point cloud has no usable points or exceeds the local metre bounds")
    return visible.astype("<f4", copy=False), len(xyz) - len(visible)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bag", type=Path)
    cli.add_argument("topic")
    cli.add_argument("--frame", required=True, help="Expected original PointCloud2 frame")
    cli.add_argument("--index", type=int, default=0)
    args = cli.parse_args()
    if not 0 <= args.index <= 30000:
        cli.error("Choose a zero-based scan index from 0 to 30000")
    try:
        with AnyReader([args.bag.resolve(strict=True)], default_typestore=get_typestore(Stores.ROS2_HUMBLE)) as reader:
            connections = [item for item in reader.connections if item.topic == args.topic]
            if not connections or any(item.msgtype != "sensor_msgs/msg/PointCloud2" for item in connections):
                raise ValueError("Select a PointCloud2 topic")
            selected = next(islice(reader.messages(connections=connections), args.index, args.index + 1), None)
            if selected is None:
                raise ValueError("The selected scan does not exist")
            connection, _, data = selected
            if len(data) > 129 * 1024 * 1024:
                raise ValueError("The serialized PointCloud2 message is oversized")
            message = reader.deserialize(data, connection.msgtype)
            if message.header.frame_id != args.frame:
                raise ValueError("Scan frame does not match the requested world origin")
            xyz, dropped = points(message)
            stamp = message.header.stamp
            metadata = {"frameId": message.header.frame_id, "stamp": {"sec": stamp.sec, "nanosec": stamp.nanosec},
                        "topic": args.topic, "scanIndex": args.index, "points": len(xyz), "invalidPointsRemoved": dropped}
    except (OSError, ValueError, AnyReaderError) as error:
        cli.error(str(error))
    header = ("VERSION .7\nFIELDS x y z\nSIZE 4 4 4\nTYPE F F F\nCOUNT 1 1 1\n"
              f"WIDTH {len(xyz)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\nPOINTS {len(xyz)}\nDATA binary\n")
    sys.stdout.buffer.write(header.encode("ascii"))
    sys.stdout.buffer.write(xyz.tobytes())
    print(json.dumps(metadata), file=sys.stderr)


if __name__ == "__main__":
    main()
