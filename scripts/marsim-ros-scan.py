#!/usr/bin/env python3
"""Collect one native MARSIM scan inside an isolated ROS Noetic runtime."""

from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import random
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGINT)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)


def start(cleanup, log, *command):
    child = subprocess.Popen(command, stdout=log, stderr=log, start_new_session=True)
    cleanup.callback(stop, child)
    return child


def record_stationary_lio(points, request):
    import rosbag
    import rospy
    from livox_ros_driver.msg import CustomMsg, CustomPoint
    from sensor_msgs.msg import Imu

    # Convert the simulator's stationary world-space return into the sensor frame.
    downsample = max(1, math.ceil(len(points) / 7500))
    sparse = points[::downsample]
    if len(sparse) < 100:
        raise RuntimeError("Not enough MARSIM returns for a synthetic LIO recording")
    random.Random(32).shuffle(sparse)
    px, py, pz = request["positionM"]
    c, s = math.cos(request["yawRad"]), math.sin(request["yawRad"])
    local = [(c * (x - px) + s * (y - py), -s * (x - px) + c * (y - py), z - pz) for x, y, z in sparse]
    with rosbag.Bag("marsim-lio.bag", "w") as bag:
        for step in range(850):
            stamp = rospy.Time.from_sec(100 + step * 0.005)
            imu = Imu()
            imu.header.stamp = stamp
            imu.header.frame_id = "lidar"
            imu.linear_acceleration.z = 9.81
            bag.write("/livox/imu", imu, stamp)
            if not 20 <= step <= 800 or step % 20:
                continue
            scan = CustomMsg()
            scan.header.stamp = stamp
            scan.header.frame_id = "lidar"
            scan.timebase = stamp.to_nsec()
            scan.points = [CustomPoint(i * 95_000_000 // len(local), x, y, z, 100, 16, i % 6)
                           for i, (x, y, z) in enumerate(local)]
            scan.point_num = len(scan.points)
            bag.write("/livox/lidar", scan, stamp)


def scan(source, request, destination):
    # The runtime must supply a dedicated network namespace and a sourced catkin workspace.
    if any(os.environ.get(key) not in (None, "", "127.0.0.1") for key in ("ROS_IP", "ROS_HOSTNAME")):
        raise RuntimeError("MARSIM requires an isolated loopback ROS runtime")
    os.environ.update(ROS_MASTER_URI="http://127.0.0.1:11311", ROS_IP="127.0.0.1",
                      ROS_HOSTNAME="127.0.0.1")
    with socket.socket() as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", 11311)) == 0:
            raise RuntimeError("Another process already owns the ROS master port")

    import rospy
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import PointCloud2
    from sensor_msgs.point_cloud2 import read_points

    with ExitStack() as cleanup:
        os.environ["ROS_LOG_DIR"] = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="panai-marsim-"))
        log = cleanup.enter_context(Path("marsim-native.log").open("xb"))
        master = start(cleanup, log, "roscore", "-p", "11311")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if master.poll() is not None:
                raise RuntimeError("MARSIM's ROS master exited")
            try:
                rospy.get_master().getPid()
                break
            except (OSError, rospy.ROSException):
                time.sleep(0.1)
        else:
            raise RuntimeError("MARSIM's ROS master did not start")

        rospy.init_node("panai_marsim_capture", disable_signals=True)
        parameters = {
            "is_360lidar": 1, "sensing_horizon": request["rangeM"],
            "sensing_rate": 10., "estimation_rate": 10., "polar_resolution": 0.5,
            "yaw_fov": 360., "vertical_fov": 120., "min_raylength": 0.1,
            "downsample_res": 0.08, "livox_linestep": 1, "curvature_limit": 10.,
            "hash_cubesize": 1., "use_avia_pattern": 0, "use_vlp32_pattern": 0,
            "use_minicf_pattern": 0, "dynobj_enable": 0, "use_uav_extra_model": 0,
            "collisioncheck_enable": 0, "output_pcd": 0,
        }
        rospy.set_param("/panai_marsim_render", parameters)
        rospy.set_param("/panai_marsim_map", {"downsample_res": 0.08})
        mapper = start(cleanup, log, "rosrun", "map_generator", "map_pub", str(source),
                       "__name:=panai_marsim_map")
        renderer = start(cleanup, log, "rosrun", "local_sensing_node", "pcl_render_node",
                         "__name:=panai_marsim_render", "~global_map:=/map_generator/global_cloud",
                         "~odometry:=/panai_marsim_pose")
        pose_pub = rospy.Publisher("/panai_marsim_pose", Odometry, queue_size=1, latch=True)
        captured = []

        def on_cloud(cloud):
            if cloud.width > 0 and cloud.height > 0 and not captured:
                captured.append(cloud)

        subscription = rospy.Subscriber("/panai_marsim_render/cloud", PointCloud2, on_cloud, queue_size=1)
        cleanup.callback(subscription.unregister)
        pose = Odometry()
        pose.header.frame_id = "world"
        pose.child_frame_id = "sensor"
        pose.pose.pose.position.x, pose.pose.pose.position.y, pose.pose.pose.position.z = request["positionM"]
        pose.pose.pose.orientation.z = math.sin(request["yawRad"] * 0.5)
        pose.pose.pose.orientation.w = math.cos(request["yawRad"] * 0.5)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not captured:
            if mapper.poll() is not None or renderer.poll() is not None:
                raise RuntimeError("A native MARSIM node exited before publishing a scan")
            pose.header.stamp = rospy.Time.now()
            pose_pub.publish(pose)
            time.sleep(0.1)
        if not captured or captured[0].header.frame_id != "world":
            raise RuntimeError("MARSIM did not publish a scan in its world frame")
        cloud = captured[0]
        if cloud.width * cloud.height > 500_000:
            raise RuntimeError("MARSIM scan exceeds the point limit")
        xyz = list(read_points(cloud, ("x", "y", "z"), skip_nans=True))
        if not xyz or not all(math.isfinite(value) for point in xyz for value in point):
            raise RuntimeError("MARSIM scan has no valid finite points")
        with destination.open("xb") as stream:
            stream.write((f"VERSION .7\nFIELDS x y z\nSIZE 4 4 4\nTYPE F F F\nCOUNT 1 1 1\n"
                          f"WIDTH {len(xyz)}\nHEIGHT 1\nPOINTS {len(xyz)}\nDATA binary\n").encode("ascii"))
            pack = struct.Struct("<fff").pack
            stream.writelines(pack(*point) for point in xyz)
        if request.get("runLio"):
            record_stationary_lio(xyz, request)
        return len(xyz)


if __name__ == "__main__":
    source, request_path, output = map(Path, sys.argv[1:])
    count = scan(source, json.loads(request_path.read_text()), output)
    print(json.dumps({"engine": "MARSIM", "nativeFrame": "world", "points": count}))
