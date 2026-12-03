FROM docker.io/library/ros@sha256:ef5fdebeaa881604208c067f96d42b61331825309e559c093e24e9e89c7d3d2e

RUN sed -i 's|http://archive.ubuntu.com/|https://archive.ubuntu.com/|g; s|http://security.ubuntu.com/|https://security.ubuntu.com/|g' /etc/apt/sources.list \
 && apt-get -o Dir::Etc::sourceparts=- -o Acquire::Retries=1 update \
 && DEBIAN_FRONTEND=noninteractive apt-get -o Dir::Etc::sourceparts=- install -y --no-install-recommends \
    cmake g++ libcgal-dev libceres-dev libgl-dev libglew-dev libglfw3-dev \
    libglm-dev libglw1-mesa-dev libxkbcommon-x11-dev libyaml-cpp-dev xauth xvfb

RUN DEBIAN_FRONTEND=noninteractive apt-get -o Dir::Etc::sourceparts=- install -y --no-install-recommends \
    libassimp-dev libxcursor-dev libxi-dev libxinerama-dev libxrandr-dev
