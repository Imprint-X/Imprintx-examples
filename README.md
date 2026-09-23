# ImprintX Python Examples

本仓库提供 ImprintX Sensor 和 Touch Glove 的 Python 示例。以下命令均从仓库根目录运行。

## 安装

```bash
python -m pip install imprintx
python -m pip install -r requirements.txt
```

Touch Glove 录像还需要系统已安装支持 `libx265` 的 FFmpeg。

## ImprintX Sensor

示例会自动启动并回收 SDK 服务。仅连接一个串口设备时可以省略串口参数；连接了多个
串口设备时，将目标端口作为第一个参数传入：

```bash
# 查看事件流
python sensor/stream.py --duration 10

# 显示事件图像，按 q 退出
python sensor/gui.py

# 录制事件数据
python sensor/record.py --output sensor_events.json --duration 10
```

## Touch Glove

示例同样会自动启动并回收 SDK 服务：

```bash
# 查看五通道数据流
python glove/stream.py --duration 10

# 显示五通道图像和帧率，按 q 退出
python glove/gui.py

# 保存五通道 PNG 和拼图
python glove/save_image.py --output-dir snapshots

# 录制 10 秒
python glove/record.py --output output.mp4 --duration 10

# 使用 Glove 按键开始和停止录制
python glove/record.py --output button.mp4 --button
```

录像会生成 MP4、图像时间戳 JSON 和 IMU JSON 三个文件。MP4 按图像硬件时间戳生成
可变帧率时间轴，不补造缺失帧；输出文件已存在时不会覆盖。

两只 Touch Glove 可与 Ego 相机同时录制到一个目录。仅连接这两个串口设备时无需传入
端口；脚本通过设备 SN 自动识别左右手：

```bash
python glove/record_dual.py --output-dir recordings --camera-device 0
```

存在其他串口设备时，可显式传入两只 Glove 的端口。

每次运行会在输出目录内创建一个时间命名的会话子文件夹，例如
`recordings/20260918_143025/`，其中保存 `left`、`right` 各自的 MP4、时间戳和
IMU 文件、记录串口与 SN 对应关系的 `devices.json`，以及 `camera.mp4` 和
`camera_timestamps.json`。相机窗口中按 `q` 也会结束三路录制；
不需要预览时可传入 `--no-camera-preview`。启动录制前会将两只 Glove 的 RTC 与主机
时间同步；相机 JSON 中的 `host_timestamp_us` 使用同一主机时钟，可用于三路对齐。
该脚本自动启动并回收两个 SDK 服务，并在录制前后显式停止其数据流。
