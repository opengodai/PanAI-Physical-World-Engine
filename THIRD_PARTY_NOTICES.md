# 第三方许可说明

以下记录 PanAI v0.6.0 的主要原生依赖和 LiDAR 构建脚本中的固定上游。发行附件的组成和宿主依赖见 [v0.6.0 发行页](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.6.0) 中的 `PLATFORM-MANIFEST.json`。

| 组件 | 上游许可记录 | PanAI 的使用方式 |
|---|---|---|
| Open3D 0.20.0 | MIT。 [许可原文](https://github.com/isl-org/Open3D/blob/v0.20.0/LICENSE) | PanAI 几何和 Gaussian 观测程序链接宿主 SDK。Open3D 共享库和渲染资源由宿主提供。 |
| Gazebo Sim 10.7.0 | Apache-2.0。 [许可原文](https://github.com/gazebosim/gz-sim/blob/gz-sim10_10.7.0/LICENSE) | 通过独立 Python 环境运行刚体、碰撞和 IMU 作业。 |
| Manifold 3.5.5 | Apache-2.0。 [许可原文](https://github.com/elalish/manifold/blob/v3.5.5/LICENSE) | Linux 程序包携带其共享库与上游许可证，许可证位于 `share/panai/licenses/manifold/`。 |
| MARSIM | 固定提交根目录的 `LICENSE` 是 GPL v2 文本，`local_sensing_node` 的 `package.xml` 标为 GPLv3。 [根许可证](https://github.com/hku-mars/MARSIM/blob/2a287bb196eb35375636c3aa6ac6c6be45ebb1f3/LICENSE) · [包声明](https://github.com/hku-mars/MARSIM/blob/2a287bb196eb35375636c3aa6ac6c6be45ebb1f3/local_sensing/package.xml) | 由 LiDAR 构建脚本在独立 ROS 容器中构建。 |
| FAST-LIVO2 | 固定提交提供 GPL v2 文本。上游 README 列出了商业许可联系途径。 [根许可证](https://github.com/hku-mars/FAST-LIVO2/blob/0d2c0346107b75b59934975adec9a6eeeb913c64/LICENSE) · [上游说明](https://github.com/hku-mars/FAST-LIVO2/blob/0d2c0346107b75b59934975adec9a6eeeb913c64/README.md#5-license) | 在独立 ROS 容器中回放数据并读取里程计。 |
| ImMesh | 固定提交的 README 写有 GPL v2 声明，也注明个人、学术和商业使用条件。 [上游说明](https://github.com/hku-mars/immesh/blob/3bbc89e4cd2acfa4797834e79b06e8e86b3fa891/README.md) | 仓库包含 [PanAI 批处理补丁](scripts/immesh-panai-offline.patch)。原生 ImMesh 程序由 LiDAR 构建脚本在独立容器中生成。 |
| BALM | 固定提交提供 GPL v2 文本。 [许可原文](https://github.com/hku-mars/BALM/blob/5dc1bf927fcb65ef17f0e687f553c234d6b17365/LICENSE) | [C++ 适配器](physical-ai/balm-refine-native.cpp)包含其原生优化头文件，并在独立环境构建。 |
| Livox ROS Driver、Livox SDK | 固定版本的许可文件列明 MIT 授权所覆盖的部分。 [ROS Driver](https://github.com/Livox-SDK/livox_ros_driver/blob/3d240d5666129e1a3052e78ee8487a04b08fdda3/LICENSE.txt) · [Livox SDK](https://github.com/Livox-SDK/Livox-SDK/blob/9306596a2bf15c1343bc023b497465ed0a32909d/LICENSE.txt) | 作为独立 LiDAR 构建环境的源码依赖。 |

[LiDAR 构建脚本](scripts/build-lidar-native.sh)记录各个源码提交和容器镜像摘要。v0.6.0 的 Linux 程序包提供 PanAI 启动器，不包含该 ROS 容器、上游 LiDAR 原生程序、CARLA 运行包或 Cosmos 模型权重。MARSIM 和 ImMesh 的上游许可记录在这里按原文分别列出。对这些组件或补丁进行商业使用、再分发前，应核对适用的许可范围和授权文件。

## v0.8.4 开发恢复伴随资产

开发恢复锁位于 `development/`。伴随发行携带原生来源和许可记录、原始工具链发行归档、原始 wheel 及其许可文件。Manifold、NanoVDB、USD-BREP 和 Three.js 保留 Apache-2.0 或 MIT 原始许可。MFEM 和 OpenVDB SDK 分别随 BSD-3-Clause、Apache-2.0 的完整对应上游源码归档，OpenCAMLib SDK 随对应 LGPL 2.1 源码与 COPYING。CGAL 归档为含原许可的上游源码。OpenFOAM 原始 Deb 随已核对的上游源码。TBB 相关的原始 Deb 保留发行方著作权文件。JSBSim 原始 wheel 随同版本 PyPI 源码归档。Python、uv、micromamba 和 TypeScript 使用未修改的上游原始发行文件，并保留所附许可证及 uv 官方双许可文件。Newton/Warp 使用原始 wheel 并保留其中的第三方 CUDA、NVRTC 等 notices。

以前发布过的 v0.2.2 依赖归档从本仓库以固定文件摘要重新取得，恢复脚本只导入需要的依赖文件。其他大型原始 SDK/Conda 归档及 Ubuntu 编译工具链 Deb 在本地迁移目录使用，其适用再分发权利须按各原始发行的许可确认。OVPhysX、OVStage、PhysX USD schemas、CUDA 完整工具链及需运营方授权的模型或软件由使用方合法取得。开发恢复伴随资产不改变 PanAI 项目本身的许可。详细组件及原始文件来源见 [恢复手册](development/RECOVERY.md) 和 [资产锁](development/artifact-lock.json)。
