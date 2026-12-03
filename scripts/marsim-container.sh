#!/bin/bash
set -eu

workspace=${PANAI_LIDAR_NATIVE_WORKSPACE:?Specify the native ROS build workspace}
image=${PANAI_LIDAR_NATIVE_IMAGE:?Specify the local ROS image ID}
[[ "$workspace" = /* && "$image" =~ ^sha256:[0-9a-f]{64}$ ]]
[[ -f "$workspace/out/catkin/devel/setup.bash" ]]
script="$(dirname -- "$(realpath -- "$0")")/panai-marsim-ros-scan"

exec docker run --rm --pull=never --network=none --cap-drop=ALL --security-opt=no-new-privileges \
    --user "$(id -u):$(id -g)" --env HOME=/tmp \
    --mount "type=bind,source=$workspace,target=/work,readonly" \
    --mount "type=bind,source=$script,target=/scan.py,readonly" \
    --mount "type=bind,source=$PWD,target=/job" --workdir /job \
    "$image" bash -ec 'source /work/out/catkin/devel/setup.bash; exec timeout -k 5 35 python3 /scan.py "$@"' _ "$@"
