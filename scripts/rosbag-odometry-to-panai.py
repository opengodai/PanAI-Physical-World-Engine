#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["rosbags==0.11.11"]
# ///
"""Export one bounded ROS odometry window for the PanAI world workbench."""

import argparse
from itertools import chain, islice
import json
from pathlib import Path
import re

from rosbags.highlevel import AnyReader, AnyReaderError
from rosbags.typesys import Stores, get_typestore


def series_stamp(stamp):
    return {"sec": stamp.sec, "nanosec": stamp.nanosec}


def position(obj, components):
    return {component: getattr(obj, component) for component in components}


def export(bag, topic, skip, limit):
    with AnyReader([bag], default_typestore=get_typestore(Stores.ROS2_HUMBLE)) as reader:
        connections = [entry for entry in reader.connections if entry.topic == topic]
        if not connections or any(entry.msgtype != "nav_msgs/msg/Odometry" for entry in connections):
            raise ValueError("Choose a bag topic containing only nav_msgs/Odometry")
        messages = reader.messages(connections=connections)
        first = next(messages, None)
        if first is None:
            raise ValueError("The selected topic has no messages")
        first_msg = reader.deserialize(first[2], first[0].msgtype)
        parent, child = first_msg.header.frame_id, first_msg.child_frame_id
        selected = list(islice(chain((first,), messages), skip, skip + limit))
        if not selected:
            raise ValueError("The requested window is outside the selected topic")
        rows = []
        for connection, _, data in selected:
            message = reader.deserialize(data, connection.msgtype)
            if (message.header.frame_id, message.child_frame_id) != (parent, child):
                raise ValueError("The selected topic changes parent or child frame")
            pose = message.pose.pose
            rows.append({"header": {"frame_id": parent, "stamp": series_stamp(message.header.stamp)},
                         "child_frame_id": child, "pose": {"pose": {"position": position(pose.position, "xyz"),
                                                                    "orientation": position(pose.orientation, "xyzw")}}})
        return parent, child, series_stamp(first_msg.header.stamp), rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bag", type=Path)
    cli.add_argument("topic")
    cli.add_argument("asset")
    cli.add_argument("--kind", required=True, choices=("synthetic", "measured"))
    cli.add_argument("--source", required=True)
    cli.add_argument("--skip", type=int, default=0)
    cli.add_argument("--limit", type=int, default=120)
    args = cli.parse_args()
    if not 0 <= args.skip <= 1_000_000 or not 1 <= args.limit <= 120:
        cli.error("Use a skip from 0 to 1000000 and a limit from 1 to 120")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.asset) or not 1 <= len(args.source.strip()) <= 240:
        cli.error("Provide a valid world asset ID and a bounded provenance description")
    try:
        parent, child, start, rows = export(args.bag.resolve(strict=True), args.topic, args.skip, args.limit)
        payload = {"schemaVersion": 1, "assetId": args.asset, "frameId": parent, "childFrameId": child,
                   "originStamp": start, "provenance": {"kind": args.kind, "source": args.source}, "messages": rows}
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if len(serialized.encode("utf-8")) > 65536:
            raise ValueError("The window exceeds the PanAI JSON limit. Reduce --limit.")
    except (OSError, ValueError, AnyReaderError) as error:
        cli.error(str(error))
    print(serialized)


if __name__ == "__main__":
    main()
