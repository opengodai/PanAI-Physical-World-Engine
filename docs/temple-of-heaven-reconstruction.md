# 北京天坛祈年殿实景重建

选取 19 张公开实拍照片作为摄影测量输入。原照在进入重建前按 EXIF 校正方向，将最长边缩至 1,680 像素以内，以 JPEG 质量 94 保存。表中摘要是该处理后输入的 SHA-256 前 12 位。

PanAI 工作流调用 COLMAP 4.2.1，在 CUDA 上提取和匹配特征、估计相机位姿，再用 PatchMatch 和几何一致性融合生成稠密彩色点云。

```sh
panai-physical-world-engine reconstruct photos tiantan-result --dense --max-image-size 1440
```

在 1,440 像素设置下，PanAI 注册了 16 个视角，得到 2,996 个稀疏点，平均重投影误差为 0.230 像素。默认融合得到 61,647 个彩色点。动图另用同一批几何深度图，将最少融合像素数设为 2，生成 369,816 个彩色点。

```sh
python -c 'import pycolmap as c; c.stereo_fusion("tiantan-result/geometric-two-view.ply", "tiantan-result/dense", input_type="geometric", output_type="ply", options=c.StereoFusionOptions(num_threads=4, min_num_pixels=2))'
```

动图左侧是参与重建的 `015.jpg`，展示了去畸变和取景裁切后的实拍画面。右侧读回 `geometric-two-view.ply`，裁掉画面外的点和少量显示离群点，并在有限角度内绕视。点云采用摄影测量的相似坐标系，展示照片覆盖的外部区域。宝顶和台基部分区域存在空缺。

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

动画的照片与点云画面按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 提供。原图以各自的文件页许可为准。
