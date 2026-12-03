#!/bin/bash
set -euo pipefail

repo="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
workspace=${1:-"$repo/build-lidar-native"}
mkdir -p -- "$workspace"
workspace="$(cd -- "$workspace" && pwd -P)"

source_at() {
    local name=$1 repository=$2 revision=$3
    shift 3
    local path="$workspace/$name"
    if [[ -d "$path/.git" ]] && [[ "$(git -C "$path" rev-parse --verify HEAD 2>/dev/null || true)" == "$revision" ]]; then
        return
    fi
    mkdir -- "$path"
    git -C "$path" init -q
    git -C "$path" remote add origin "https://github.com/$repository.git"
    if (( $# )); then
        git -C "$path" sparse-checkout set "$@"
    fi
    timeout 60 git -C "$path" fetch --depth=1 --filter=blob:none origin "$revision"
    [[ "$(git -C "$path" rev-parse FETCH_HEAD)" == "$revision" ]]
    timeout 60 git -C "$path" switch --detach FETCH_HEAD
}

source_at MARSIM hku-mars/MARSIM 2a287bb196eb35375636c3aa6ac6c6be45ebb1f3 Utils local_sensing map_generator
source_at FAST-LIVO2 hku-mars/FAST-LIVO2 0d2c0346107b75b59934975adec9a6eeeb913c64 config include launch src
source_at immesh hku-mars/immesh 3bbc89e4cd2acfa4797834e79b06e8e86b3fa891 config font include launch msg src supply
source_at BALM hku-mars/BALM 5dc1bf927fcb65ef17f0e687f553c234d6b17365 include launch src
source_at Sophus strasdat/Sophus a621ff2e56c56c839a6c40418d42c3c254424b5c
source_at rpg_vikit xuankuzcr/rpg_vikit 6c886c8e5d83997806e00294826d528cea3581dd
source_at livox_ros_driver Livox-SDK/livox_ros_driver 3d240d5666129e1a3052e78ee8487a04b08fdda3
source_at livox-sdk Livox-SDK/Livox-SDK 9306596a2bf15c1343bc023b497465ed0a32909d

sophus="$workspace/Sophus/sophus/so2.cpp"
if grep -qF 'unit_complex_.real() = 1.;' "$sophus"; then
    sed -i 's/unit_complex_\.real() = 1\.;/unit_complex_.real(1.);/; s/unit_complex_\.imag() = 0\.;/unit_complex_.imag(0.);/' "$sophus"
fi
patch="$repo/scripts/immesh-panai-offline.patch"
if ! git -C "$workspace/immesh" apply --reverse --check "$patch" 2>/dev/null; then
    git -C "$workspace/immesh" apply "$patch"
fi

if [[ -z "${PANAI_LIDAR_NATIVE_IMAGE:-}" ]]; then
    timeout 240 docker pull --platform linux/amd64 \
        docker.io/library/ros:noetic-perception-focal@sha256:ef5fdebeaa881604208c067f96d42b61331825309e559c093e24e9e89c7d3d2e
    timeout 300 docker build --platform linux/amd64 --pull=false -t panai-lidar-native:noetic \
        - < "$repo/scripts/lidar-noetic.Dockerfile"
    PANAI_LIDAR_NATIVE_IMAGE="$(docker image inspect panai-lidar-native:noetic --format '{{.Id}}')"
fi
[[ "$PANAI_LIDAR_NATIVE_IMAGE" =~ ^sha256:[0-9a-f]{64}$ ]]

docker run --rm -i --pull=never --network=none --cap-drop=ALL --security-opt=no-new-privileges \
    --user "$(id -u):$(id -g)" --env HOME=/tmp \
    --mount "type=bind,source=$workspace,target=/work" \
    --mount "type=bind,source=$repo/physical-ai/balm-refine-native.cpp,target=/balm-adapter.cpp,readonly" \
    --workdir /work "$PANAI_LIDAR_NATIVE_IMAGE" timeout -k 10 900 bash -s <<'BUILD'
set -eo pipefail
source /opt/ros/noetic/setup.bash
cmake -S Sophus -B out/sophus -DCMAKE_BUILD_TYPE=Release
cmake --build out/sophus --target Sophus --parallel 4
cmake -S livox-sdk -B out/livox -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/work/out/livox-install
cmake --build out/livox --parallel 4
cmake --install out/livox
export CPLUS_INCLUDE_PATH=/work/out/livox-install/include:/work/Sophus
export LIBRARY_PATH=/work/out/sophus
test -f /work/out/livox-install/lib/liblivox_sdk_static.a

mkdir -p out/catkin/src
cd out/catkin
ln -sfn /work/MARSIM/Utils/mars_quadrotor_msgs src/quadrotor_msgs
ln -sfn /work/MARSIM/map_generator src/map_generator
ln -sfn /work/MARSIM/local_sensing src/local_sensing
ln -sfn /work/FAST-LIVO2 src/fast_livo
ln -sfn /work/immesh src/ImMesh
ln -sfn /work/BALM src/balm2
ln -sfn /work/livox_ros_driver/livox_ros_driver src/livox_ros_driver
ln -sfn /work/rpg_vikit/vikit_common src/vikit_common
ln -sfn /work/rpg_vikit/vikit_ros src/vikit_ros
catkin_make -j4 -l6 -DSophus_DIR=/work/out/sophus \
    -DLIVOX_SDK_LIBRARY=/work/out/livox-install/lib/liblivox_sdk_static.a -DCMAKE_BUILD_TYPE=Release -- \
    pcl_render_node map_pub livox_ros_driver_generate_messages_cpp livox_ros_driver_generate_messages_py \
    fastlivo_mapping ImMesh_mapping

g++ -O2 -std=c++17 /balm-adapter.cpp -I/work/BALM/include -I/work/BALM/src/benchmark \
    -I/usr/include/pcl-1.10 -I/usr/include/eigen3 -I/opt/ros/noetic/include \
    -L/opt/ros/noetic/lib -lrostime -lpcl_io -lpcl_common -pthread -o /work/out/balm-refine-native
BUILD

printf 'PANAI_LIDAR_NATIVE_WORKSPACE=%s\n' "$workspace"
printf 'PANAI_LIDAR_NATIVE_IMAGE=%s\n' "$PANAI_LIDAR_NATIVE_IMAGE"
printf 'PANAI_BALM_NATIVE_BINARY=%s/out/balm-refine-native\n' "$workspace"
