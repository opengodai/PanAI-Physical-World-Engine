#!/usr/bin/env python3
"""Replay a bounded ROS recording against the native FAST-LIVO2 node."""

from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import runpy
import struct
import sys
import tempfile
import threading
import time


def replay(bag_path, request):
    os.environ.update(ROS_MASTER_URI="http://127.0.0.1:11311", ROS_IP="127.0.0.1", ROS_HOSTNAME="127.0.0.1")
    import rosbag
    import rospy
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import PointCloud2
    from sensor_msgs.point_cloud2 import read_points

    start = runpy.run_path("/panai-marsim-ros-scan")["start"]
    topics = {"/livox/lidar": "livox_ros_driver/CustomMsg", "/livox/imu": "sensor_msgs/Imu"}
    if request["mode"] == "livo":
        topics["/left_camera/image"] = "sensor_msgs/Image"
    with rosbag.Bag(str(bag_path)) as bag:
        if not 0 < bag.get_end_time() - bag.get_start_time() <= 12:
            raise ValueError("FAST-LIVO2 recording must contain at most twelve seconds")
        types = bag.get_type_and_topic_info().topics
        if any(topic not in types or types[topic].msg_type != kind for topic, kind in topics.items()):
            raise ValueError("The recording is missing a required FAST-LIVO2 topic")

    import yaml
    config = Path("/work/FAST-LIVO2/config")
    settings = yaml.safe_load((config / "avia.yaml").read_text())
    settings["common"]["img_en"] = int(request["mode"] == "livo")
    settings["time_offset"]["img_time_offset"] = 0.
    settings["pcd_save"]["pcd_save_en"] = False
    settings["extrin_calib"] = request["extrinsics"]
    with ExitStack() as cleanup:
        os.environ["ROS_LOG_DIR"] = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="panai-fast-livo2-"))
        log = cleanup.enter_context(Path("fast-livo2-native.log").open("xb"))
        start(cleanup, log, "roscore", "-p", "11311")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            try:
                rospy.get_master().getPid()
                break
            except (OSError, rospy.ROSException):
                time.sleep(0.1)
        else:
            raise RuntimeError("FAST-LIVO2 ROS master did not start")
        rospy.init_node("panai_fast_livo_capture", disable_signals=True)
        for key, value in settings.items():
            rospy.set_param("/" + key, value)
        rospy.set_param("/laserMapping", request["camera"])

        odometry = {}
        map_cells = {}
        results_lock = threading.Lock()

        def pose_callback(message):
            if message.header.frame_id != "camera_init" or message.child_frame_id != "aft_mapped":
                return
            stamp = message.header.stamp.to_nsec()
            p, q = message.pose.pose.position, message.pose.pose.orientation
            with results_lock:
                if len(odometry) < 120:
                    odometry[stamp] = ((p.x, p.y, p.z), (q.x, q.y, q.z, q.w))

        def map_callback(message):
            if message.header.frame_id != "camera_init" or message.width * message.height > 500_000:
                return
            with results_lock:
                for point in read_points(message, ("x", "y", "z"), skip_nans=True):
                    if len(map_cells) >= 250_000:
                        return
                    if all(math.isfinite(x) and abs(x) <= 10000 for x in point):
                        cell = tuple(math.floor(x / 0.05) for x in point)
                        map_cells.setdefault(cell, point)

        subscriptions = (rospy.Subscriber("/aft_mapped_to_init", Odometry, pose_callback, queue_size=64),
                         rospy.Subscriber("/cloud_registered", PointCloud2, map_callback, queue_size=2))
        for subscription in subscriptions:
            cleanup.callback(subscription.unregister)
        native = start(cleanup, log, "rosrun", "fast_livo", "fastlivo_mapping", "__name:=laserMapping")
        player = start(cleanup, log, "rosbag", "play", "--delay", "2", str(bag_path), "--topics", *topics)
        if player.wait(timeout=20) != 0 or native.poll() is not None:
            raise RuntimeError("FAST-LIVO2 or rosbag exited during replay")
        time.sleep(1)
        for subscription in subscriptions:
            subscription.unregister()
        with results_lock:
            samples = sorted(odometry.items())
            registered = list(map_cells.values())
        if len(samples) < 2 or not registered:
            raise RuntimeError("FAST-LIVO2 did not publish valid odometry and a registered cloud")
        messages = []
        for stamp, (p, q) in samples:
            sec, ns = divmod(stamp, 1_000_000_000)
            messages.append({"header": {"stamp": {"sec": sec, "nanosec": ns}, "frame_id": request["frameId"]},
                             "child_frame_id": request["childFrameId"],
                             "pose": {"pose": {"position": dict(zip("xyz", p)), "orientation": dict(zip("xyzw", q))}}})
        Path("fast-livo2-messages.json").write_text(json.dumps(messages, allow_nan=False))
        count = len(registered)
        with Path("fast-livo2-map.pcd").open("xb") as stream:
            stream.write((f"VERSION .7\nFIELDS x y z\nSIZE 4 4 4\nTYPE F F F\nCOUNT 1 1 1\n"
                          f"WIDTH {count}\nHEIGHT 1\nPOINTS {count}\nDATA binary\n").encode("ascii"))
            pack = struct.Struct("<fff").pack
            stream.writelines(pack(*point) for point in registered)
        print(json.dumps({"engine": "FAST-LIVO2", "nativeFrame": "camera_init", "pointCount": count}))


if __name__ == "__main__":
    replay(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()))
