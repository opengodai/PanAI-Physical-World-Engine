# 跨设备开发恢复

基线为 PanAI v0.8.4 的完整源码提交 `e64cc910d0dbda65f23aeafd108f31c74412cd7a`。恢复入口与锁定清单随源码演进。目标平台当前限定 Linux x86_64、Ubuntu 26.04 兼容 ABI。完整 CUDA 构建还需要目标设备支持的 GPU、驱动和合法取得的 NVIDIA SDK。默认 CUDA 架构是已验收的 120，可用 `--cuda-arch` 为其他兼容设备显式选择。

## 锁定文件

- `native-lock.json` 记录 25 个原生组件、全量 CMake 选项、实际 SDK 版本/源版本、已取得原始包摘要、需要存在的文件和运行时路径。以前发布过的私有发行附件保留精确 SHA-256 与选取子目录。
- `runtime-lock.json` 记录全部 100 个后端接口及已观察的 Python、Conda 环境。98 个接口有对应的本机环境或宿主绑定；Isaac Sim 与 CARLA 的运行时没有完整本地记录，需要使用方取得相应环境。模型权重、数据注册表和外部原生程序使用显式环境键。
- `toolchain-lock.json` 记录经核验的原始 CPython/uv/micromamba 工具、既有 Node/npm 发行归档、Ubuntu 基础镜像及 86 个确切工具链 Deb 包。原始 Deb 包用于本地离线恢复，目标宿主系统不由恢复脚本修改。
- `artifact-lock.json` 记录本轮已经实际取得的原始包与恢复归档的版本、源地址和摘要，并区分新的发布附件与本地迁移附件。

## 下载与本地迁移

GitHub 开发恢复伴随发行版本为 [v0.8.4-dev-recovery.1](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/tag/v0.8.4-dev-recovery.1)。它与原 v0.8.4 稳定运行包并存，提供完整 Git 历史包、许可明确的原生源码/SDK 归档、原始工具链与五组原始 wheel 归档。Ubuntu 编译器 Deb、较大型 Conda/其他 wheelhouse、原始 SDK 下载及尚需确认再分发的文件可从本地 transfer 目录迁移，或按锁在已联网设备重新取得。供应方 SDK/驱动需要目标设备自身授权。下载的所有附件均须校验 SHA-256。

若已取得本地完整迁移目录，可在断网设备上从其中的 source Git bundle 克隆：

```sh
git clone --branch main /path/to/transfer/source/PanAI-Physical-World-Engine-v0.8.4-dev-recovery.1.git.bundle PanAI-Physical-World-Engine
cd PanAI-Physical-World-Engine
```

## 准备恢复资产

如果联网设备持有合法访问方式，可以先执行自动准备。原始 PyPI wheel 通过已捕获的 METADATA 摘要和 PyPI 官方 SHA-256 双重核对；Conda 使用原始公开包 URL 和已捕获哈希。

```sh
python3 scripts/prepare-development-artifacts.py /path/to/assets --toolchain --native --all-runtimes
```

准备程序输出任何尚缺的原始包、未解析依赖或外部运行时。Ubuntu 编译器依赖可在连接官方 Ubuntu 26.04 包索引的环境中执行 `python3 scripts/fetch-development-toolchain-debs.py /path/to/assets/toolchain-debs`，逐个校验锁定的原始 Deb。该命令仅下载，不安装宿主软件。合法取得的其他原始 SDK 和运行环境按 `bindings.example.json` 指定。源码中不保存账户、私有路径、许可证凭据及项目模型。只有原始包完整时才生成可用于离线安装的 ARTIFACTS 清单。

## 一键恢复

解开恢复附件到一个资产目录。原生归档放在 `native-assets`，原始 Python/uv 工具放在 `toolchain-artifacts`，各 Python/Conda wheelhouse 放在 `wheelhouses/<profile>`。从已发布的旧 SDK 和 runtime 归档仅选取依赖，不复制旧 PanAI 引擎程序。官方原始 SDK 归档按文件名和 SHA 校验。目标设备安装的 CUDA 13.3、OVPhysX、OVStage 与 PhysX USD schemas 通过显式路径绑定。没有许可证的组件仍需由使用方自行取得。

完整命令示例（从仓库根目录执行，路径按新设备修改）：

```sh
sh scripts/bootstrap-development.sh /path/to/recovered /path/to/assets/toolchain-artifacts \
  --full --test --jobs 6 \
  --bindings /path/to/target-bindings.json \
  --native-assets /path/to/assets/native-assets \
  --published-sdk /path/to/assets/published/PanAI-Physical-World-Engine-0.2.2-56e5a69-cpp-sdk-linux-x86_64.tar.zst \
  --published-runtime /path/to/assets/published/PanAI-Physical-World-Engine-0.2.2-56e5a69-runtime-linux-x86_64.tar.zst \
  --published-node /path/to/assets/published/PanAI-Physical-World-Engine-0.2.2-56e5a69-browser-build-deps.tar.zst \
  --native-debs /path/to/assets/native-debs \
  --original-components /path/to/assets/original-components \
  --browser-tar /path/to/assets/browser-build-deps/typescript-6.0.3.tgz \
  --wheelhouses /path/to/assets/wheelhouses --all-runtimes
```

若只需要恢复已准备的指定运行时，可以将 `--all-runtimes` 换成例如 `--profiles base newton-env flight-runtime-env`。构建与安装目录分别位于目标根目录下的 build、runtime 和 cpp-sdk。只构建基础功能时省略 `--full`，无需 GPU 或专业 SDK。

环境恢复过程使用全新的本地缓存。系统工具链需由宿主提供，或在本地 Ubuntu 容器中从 86 个已验证 Deb 文件离线安装。主机系统不由脚本修改；驱动、授权工具和实际 GPU 设备保持宿主要求。

运行 `python scripts/recover-development.py environment ROOT --bindings BINDINGS` 获取已经恢复的解释器映射及外部 registry、模型或 executable 配置键。没有完整恢复回执的环境不会自动绑定。

## 验收范围

已在全新目标目录使用 21 个从归档恢复的原生组件和 4 个明确的 NVIDIA/CUDA 宿主组件完成全量 Release 构建、安装与 51 项 CTest。新工作台的 Chrono 到 Newton 原始工况复用通过。另在未联网的 Ubuntu 26.04 容器安装精确锁定的工具链 Deb，使用原始便携 Python/uv 归档重新编译并安装基础引擎，4 项 CTest 通过。断网容器也通过 Newton CPU 数值算例、JSBSim 模型读取和浏览器 SDK 编译及 4 项测试。

详细记录见 [跨设备恢复验收](../verification/development-recovery-20261205.json)。实际验证设备为当前宿主机及其独立网络隔离容器。尚未连接另一台物理设备；全部专业求解器、商业/授权工具和模型数据的恢复仍需实际取得对应资产并逐项验收。

## 2026-12-07 专业环境补齐

新增的 `runtime-artifact-overrides.json` 锁定 PyTorch 官方专用软件源及 ANTLR 4.9.3 源码构建 wheel。该 ANTLR wheel 的 METADATA 与旧安装完全一致；原始源码与已构建 wheel 一并保留在本地迁移目录 `source-built-wheels/`，恢复前分别校验。普通 wheel 仍需同时通过原始文件 SHA256 与安装元数据核验；存在多个同版本 build tag 时按元数据匹配选择。Conda 软件包的版本 epoch（例如 x264 的 `!`）应使用原始文件名，而不是百分号转义后的名称。

本轮补齐以精确锁定的原始安装包为基础，允许因已证实的依赖冲突纠正锁定清单（记录旧版本）。离线安装后还必须通过 Python 依赖一致性检查及原有版本核验。详见 [专业环境补齐验收记录](../verification/development-recovery-20261207.json)。

System GDAL 最初的 ESM HTTP 401 已通过本机合法 Ubuntu Pro 授权解决。完整锁定的 131 个原始 Deb 包均已取得并核对 SHA256。仅用于有权使用的本地迁移，不包含或复制 Ubuntu Pro 授权凭据。

本轮 11 组专业环境通过独立新目录离线恢复；SOFA 原始官方 ZIP 已核对发行资产 SHA256，并在新目录安全解包、从便携 Python 共享库启动 SofaPython3、导入核心模块成功。一个指向发行宿主系统的 CImgPlugin 绝对符号链接被明确排除，完整原始 ZIP 仍在 `vendor-runtime-archives/`。Isaac Lab Python 包及其 169 个依赖已恢复；Isaac Sim 是单独的授权运行时。System GDAL 宿主绑定支持精确 Deb 版本、Python ABI 与 GDAL/NumPy 导入版本检查。另已在新的无网络 Ubuntu 26.04 容器安装完整 131 个 Deb 包，并通过 GDAL 栅格写入读回测试。全部 28 个所需运行环境均已通过离线恢复验收。

### System GDAL 独立离线恢复

在已有锁定 Ubuntu 基础镜像（或先从本地迁移包执行 `docker load -i /path/to/transfer/ubuntu-26.04-image.tar`）的目标设备，从仓库根目录执行：

```sh
python3 scripts/verify-development-gdal.py /path/to/transfer/system-gdal-debs
```

该命令校验全部原始包，启动 `--network none` 的独立 Ubuntu 容器，安装精确锁定的依赖并进行 131 项版本核对以及 GDAL/NumPy 栅格往返测试。不会安装宿主系统的软件包。实际开发如使用已配置的宿主 GDAL，可在 bindings 文件中将 `runtimeProfiles.system-gdal` 显式绑定目标宿主的 Python，并由恢复脚本验证版本。

## 不依赖原开发机器的完整资产组装

从 GitHub 完整克隆本仓库（非 shallow clone），在联网的 Ubuntu 26.04 x86_64 设备上登录该私有 GitHub 仓库，并准备 Python 3、curl、GitHub CLI、Docker 及合法的 Ubuntu Pro/ESM 下载授权。运行：

```sh
python3 scripts/prepare-remote-development.py /path/to/panai-offline-assets --apt-sudo
```

该命令不读取旧开发机的 `transfer-r3`。它按 `remote-recovery-lock.json` 取得已发布且摘要锁定的 GitHub 附件；按原有运行时资产锁取得精确的 PyPI、Conda、PyTorch 原始包；通过目标机器正常授权的 APT 客户端下载原始 Deb；从官方来源取得 SOFA、Gmsh、Open3D 和 COLMAP 原始 SDK；导出锁定 Ubuntu 镜像；并生成完整 Git 历史 bundle 和全目录 SHA256SUMS。已有且哈希一致的文件可续用。APT 使用 `--apt-sudo` 时只下载、不安装、不升级宿主系统。`--cache` 仅是可选加速项。

资产组装完成后，将资产目录与源代码 bundle 移至断网设备。目标设备需有兼容的 Linux x86_64、Docker、编译工具链及 CUDA 硬件/驱动；锁定的工具链 Deb 同样包含在资产目录。授权 SDK 必须由目标用户根据 NVIDIA 相应许可合法取得，而不能通过 GitHub 转发整个企业 SDK。可使用明确的目标本地 bindings JSON，或把已合法安装的 4 个 SDK 放在资产目录的 `vendor-components/ovphysx`、`vendor-components/ovstage`、`vendor-components/physx_schemas`、`vendor-components/cuda13` 下。恢复入口会根据原始 SDK 的锚点摘要检查版本并自动生成目标路径绑定。

```sh
sh scripts/restore-remote-development.sh /path/to/recovered /path/to/panai-offline-assets
# 或显式传入目标机器的本地绑定：
sh scripts/restore-remote-development.sh /path/to/recovered /path/to/panai-offline-assets /path/to/bindings.json
```

这会在断网容器验证 GDAL，以及从原始资产恢复其余 27 组环境，执行原生完整构建和 CTest。配置、驱动、授权 SDK 与独立 Isaac Sim/CARLA 仍不是可被软件绕过的前置条件；本流程不复制任何许可证凭据，也不上传未核准再分发的专有二进制文件。完全断网的设备当然不能自行从 GitHub 下载，因此应先在具有合法网络及授权的设备组装，再转入断网设备；不再要求使用原开发机保存的 19 GB 文件。

### 2026-12-07 r4 独立离线恢复补充验收

在同一宿主的空目标目录、空用户目录/缓存及无外部网络路由的命名空间，使用 r4 固定源码、2,122 项资产及四组合法授权 SDK 完成独立恢复。27 组运行环境、131 个 GDAL Deb、51/51 原生 CTest、4/4 浏览器 SDK 测试、C++ SDK 安装及 44 个可执行文件基线核对通过。此前的联网采购结论仍为未完成：普通 APT 客户端获得 ESM 锁定包时返回 HTTP 401。

清理后保留 18.17 GiB 离线资产及 v0.8.5 引用环境，系统盘净释放 54.63 GiB。v0.8.5 热交换与热网络回归 2/2 通过。详细范围和独立校验见[补充验收报告](../verification/r4-offline-recovery-acceptance-20261207.md)。这是后续独立证据，原 r4 标签及原始发行校验不变。
