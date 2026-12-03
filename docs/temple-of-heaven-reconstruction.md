# 北京天坛祈年殿实景重建

本版选用 **31 张公开实拍照片**。原有 19 张照片按 EXIF 校正方向、最长边 1,680 像素、JPEG 质量 94 预处理。新增 12 张补充台阶、台基栏杆及侧向视角，按相同方式校正方向，以最长边 2,000 像素和 JPEG 质量 95 保存。下表摘要取自预处理后的照片。

PanAI 调用 COLMAP 4.2.1，用 1,680 像素上限完成特征提取与相机注册，共注册 **30 个视角**，稀疏重投影平均误差为 **0.393 像素**。稠密阶段把去畸变图像限制在 1,152 像素，每图自动选择 8 个相邻视角，以几何一致性深度图和至少 2 个像素观测融合 **558,532 个彩色点**。旧版注册 16 个视角，融合 369,816 个点。

动图用 `013.jpg` 作参考，以相同视角比较照片和真实三维点的投影，然后小幅绕视。新版可以看到宝顶、三重檐、部分门窗和台基上缘的栏杆。台基下部、楼梯、背面与高处遮挡区域仍存在缺口，点云采用摄影测量相似坐标系。较宽松的光度融合在天空和平台周边产生较多离群点，发布动画使用经过几何一致性检查的结果。

发行附件包含完整的本次融合输出，可解压后用点云查看器读取。 [下载 PLY 与来源说明](https://github.com/opengodai/PanAI-Physical-World-Engine/releases/download/v0.8.1/panai-temple-of-heaven-point-cloud.tar.gz)

```sh
panai-physical-world-engine reconstruct photos sparse-result --max-image-size 1680 --threads 8
```

在具备 CUDA 的 PyCOLMAP 环境中，从同一目录运行稠密阶段。

```python
import json
from pathlib import Path
import pycolmap as colmap

sparse = Path("sparse-result")
selected = json.loads((sparse / "result.json").read_text())["selectedModel"]
dense = Path("tiantan-dense")
dense.mkdir()
colmap.undistort_images(
    output_path=dense, input_path=sparse / selected, image_path=Path("photos"),
    num_threads=8, undistort_options=colmap.UndistortCameraOptions(max_image_size=1152),
)
profile = dense / "stereo/patch-match.cfg"
profile.write_text(profile.read_text().replace("__auto__, 20", "__auto__, 8"))
colmap.patch_match_stereo(
    workspace_path=dense,
    options=colmap.PatchMatchOptions(
        gpu_index="0", max_image_size=1152, geom_consistency=True, num_threads=8,
    ),
)
colmap.stereo_fusion(
    Path("tiantan-geometric.ply"), dense, input_type="geometric", output_type="ply",
    options=colmap.StereoFusionOptions(num_threads=8, min_num_pixels=2),
)
```

## 照片来源与授权

| 输入 | 摄影者 | 原图及许可 | SHA-256 前缀 |
| --- | --- | --- | --- |
| `000.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:1_Temple_of_Heaven.jpg) | `e61c7bd355a6` |
| `001.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:2_Temple_of_Heaven.jpg) | `a4cc9160323c` |
| `002.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165350_Temple_of_Heaven_Bejing.jpg) | `2852ec616ab2` |
| `003.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165431_Temple_of_Heaven_Bejing.jpg) | `d8096b647eec` |
| `004.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165723_Temple_of_Heaven_Bejing.jpg) | `a5b7350c1037` |
| `005.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165744_Ornaments_Temple_of_Heaven_Bejing.jpg) | `3015eadea21f` |
| `006.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165806_Ornaments_Temple_of_Heaven_Bejing.jpg) | `6198d707ba7c` |
| `007.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165903_Temple_of_Heaven_Bejing.jpg) | `ed15dfdae41e` |
| `008.jpg` | Hermann Luyken | [CC0](https://commons.wikimedia.org/wiki/File:2014.09.29.165936_Temple_of_Heaven_Bejing.jpg) | `bf2af02022a2` |
| `009.jpg` | Anagoria | [CC BY 3.0](https://commons.wikimedia.org/wiki/File:2016-05-14_Peking,_Himmelstempel,_Halle_des_Erntegebets_anagoria_01.JPG) | `52d9451ccc09` |
| `010.jpg` | Anagoria | [CC BY 3.0](https://commons.wikimedia.org/wiki/File:2016-05-14_Peking,_Himmelstempel,_Halle_des_Erntegebets_anagoria_02.JPG) | `696c00e623a5` |
| `011.jpg` | Windmemories | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:2017-05-02_Hall_of_Prayer_for_Good_Harvests_01.jpg) | `3b64968a57ca` |
| `012.jpg` | Windmemories | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:2017-05-02_Hall_of_Prayer_for_Good_Harvests_02.jpg) | `364f8d6b2f4f` |
| `013.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-1.jpg) | `733ea8bf0c77` |
| `014.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-10.jpg) | `cdb03b896877` |
| `015.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-11.jpg) | `f0285ddba7a8` |
| `016.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-12.jpg) | `c5611fd4b62e` |
| `017.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-13.jpg) | `c811fe781de3` |
| `018.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-14.jpg) | `33c614e7061c` |
| `100.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:3_Temple_of_Heaven.jpg) | `99a06f938f9d` |
| `101.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:4_Temple_of_Heaven.jpg) | `fe5721c6679c` |
| `102.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:5_Temple_of_Heaven.jpg) | `89fb3b99e8e4` |
| `103.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:6_Temple_of_Heaven.jpg) | `3a2c48211125` |
| `104.jpg` | star5112 | [CC BY-SA 2.0](https://commons.wikimedia.org/wiki/File:7_Temple_of_Heaven.jpg) | `ef5dd727669d` |
| `105.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-15.jpg) | `33b63ebabf7e` |
| `106.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-16.jpg) | `616488671f08` |
| `107.jpg` | Balon Greyjoy | [CC0](https://commons.wikimedia.org/wiki/File:20200110_Temple_of_Heaven-17.jpg) | `1f131adec12c` |
| `119.jpg` | Bjoertvedt | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Beijing_-_Temple_of_Heaven_Park_IMG_5086_Hall_of_Prayer_for_Good_Harvest.jpg) | `7082c30bbf7e` |
| `120.jpg` | Bjoertvedt | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Beijing_-_Temple_of_Heaven_Park_IMG_5089_Hall_of_Prayer_for_Good_Harvest.jpg) | `e20a15790f11` |
| `121.jpg` | Bjoertvedt | [CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Beijing_-_Temple_of_Heaven_Park_IMG_5092_Hall_of_Prayer_for_Good_Harvest.jpg) | `780c69837cf2` |
| `127.jpg` | Daniel Case | [CC BY-SA 3.0](https://commons.wikimedia.org/wiki/File:Hall_of_Prayer_for_Good_Harvests_from_east_on_smoggy_day.jpg) | `71b55b71343b` |

动画的照片与点云画面及发行附件的派生 PLY 按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 提供。原图以各自的文件页许可为准。
