#!/bin/bash
set -eu

solver=${PANAI_BALM_NATIVE_BINARY:?Specify the BALM native binary}
image=${PANAI_LIDAR_NATIVE_IMAGE:?Specify the local ROS image ID}
[[ "$solver" = /* && -f "$solver" && -x "$solver" && "$image" =~ ^sha256:[0-9a-f]{64}$ ]]

exec docker run --rm --pull=never --network=none --cap-drop=ALL --security-opt=no-new-privileges \
    --user "$(id -u):$(id -g)" --env HOME=/tmp \
    --mount "type=bind,source=$solver,target=/solver,readonly" \
    --mount "type=bind,source=$PWD,target=/job" --workdir /job \
    "$image" timeout -k 5 110 /solver
