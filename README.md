# Imprint TUI 触觉推理示例

用 `imprintx-ext 0.2.0` 从 1 至 5 路触觉图像估计三轴接触力、接触位置、位移场和节点力场。

| 场景 | 入口 | 输入 |
| --- | --- | --- |
| 查看原图、点云、力曲线和接触轨迹 | [tui/gui.py](tui/gui.py) | TUI 设备或本地图像 |
| 在终端连续打印接触力和位置 | [tui/stream.py](tui/stream.py) | TUI 设备 |
| 批量推理并导出 NPZ | [tui/offline.py](tui/offline.py) | 本地图像 |

## 安装

需要 Linux x86-64、glibc 2.34+ 和 CPython 3.11+。图形界面需要桌面环境。模型随 SDK 安装，无需下载额外的模型或密钥。

从 GitHub 获取示例时，使用 `infer` 分支。

```bash
git clone --branch infer --single-branch https://github.com/Imprint-X/Imprintx-examples.git
cd Imprintx-examples
```

以下命令都在**本文件所在目录**执行。如果已经有推理项目源码，直接进入 `imprintx-inference/example` 即可。使用本地 SDK 时，将下面的 `/path/to/` 替换为实际目录。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install /path/to/imprintx_ext-0.2.0-cp311-abi3-manylinux_2_34_x86_64.whl -r requirements.txt
```

如果当前环境已安装 `imprintx-ext 0.2.0`，或所用的包索引已提供该版本，只需在激活环境后运行以下命令。

```bash
python -m pip install -r requirements.txt
```

## 连接设备

启动和重新去皮时，保持所有通道空载。SDK 用每路前五帧计算图像基线和三轴力偏置。同一串口一次只能由一个程序占用，请从以下命令中选择一条运行。

```bash
# 自动连接
python tui/gui.py

# 指定串口
python tui/gui.py /dev/ttyACM0

# 仅在终端显示，按 Ctrl+C 退出
python tui/stream.py
```

点击通道可切换两幅点云、力曲线和接触轨迹。拖动旋转，滚轮缩放，双击复位。实时曲线保留最近五秒。暂停只冻结显示，重新去皮后曲线从新基线开始。

## 使用本地图像

准备原始方向的 192×192 灰度图。下例使用 `000.png` 至 `004.png` 作为五张空载参考图，`005.png` 和 `006.png` 作为待测图。请替换成实际文件路径。

```bash
# 单路图像序列，拖动滑块逐帧查看
python tui/gui.py --baseline 000.png 001.png 002.png 003.png 004.png 005.png 006.png

# 每个 --pair 对应一路，依次传入五张空载图和一张待测图，最多五路
python tui/gui.py --pair 000.png 001.png 002.png 003.png 004.png 005.png

# 只导出两张待测图的推理结果
python tui/offline.py --out results --baseline 000.png 001.png 002.png 003.png 004.png 005.png 006.png
```

`offline.py` 省略 `--baseline` 时用输入序列的前五张图校准，随后从第一张开始推理。每帧输出一个 NPZ 文件，包含 `disp_mm`、`force_cal_N`、`contact_force_N` 和 `contact_xy_mm`。无接触时导出的 XY 填为零。

## 可选的 C09 压深演示

数据集需单独准备。用 `--data-dir` 指定包含 `clouds/` 和对应图像的 C09 目录。

```bash
python tui/gui.py --demo --data-dir /path/to/TacPrint-3.6.3-C09
```

演示使用五条压深序列，按时间顺序从各自目录选取前五张 `tactile_contact_zero_*.jpg` 做校准。21 个压深各推理一次，拖动滑块可查看对应结果。

所有入口都支持 `--device-id` 选择 CUDA 设备。图形界面还支持用 `--min-force-n` 和 `--min-displacement-mm` 调整点云阈值。运行 `python tui/gui.py --help` 可查看完整参数。
