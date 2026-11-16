# ImprintX Python Examples

本仓库提供 Imprint X Sensor 和 Imprint TUI 的 Python 示例，依赖单独安装的
`imprintx` SDK。以下命令均从本仓库根目录运行。

## 目录结构

```text
Imprintx-examples/
├── README.md
├── requirements.txt
├── sensor/
│   ├── client.py
│   ├── gui.py
│   └── stream.py
└── tui/
    ├── client.py
    ├── gui.py
    ├── save_image.py
    ├── stream.py
    └── upgrade.py
```

`client.py` 为同目录示例共用的客户端模块，无需单独运行。

## 安装

需要 Python 3.8 及以上版本。使用 uv 创建本地环境并安装 SDK 和示例依赖：

```bash
uv venv --python 3.9 .venv
uv pip install --python .venv/bin/python imprintx -r requirements.txt
```

Windows 下将命令中的 `.venv/bin/python` 替换为 `.venv\Scripts\python.exe`。
GUI 需要桌面显示环境；GUI 和截图使用 OpenCV。本仓库的示例无需 FFmpeg。
SDK 与这些示例须使用匹配的版本，当前示例对应 SDK 1.0.0。

## Imprint X

`stream.py` 读取并逐条打印事件，`gui.py` 可视化事件；两者共用 `client.py`，
通过 ZeroMQ `ipc://` 连接 SDK 服务。默认自动启动并回收各自的私有服务。
仅连接一个串口设备时可以省略串口参数；多个设备时将目标端口作为第一个参数传入：

```bash
# 逐条打印 x、y、polarity（0/1）和 timestamp_us（设备微秒时间）
.venv/bin/python sensor/stream.py --duration 10

# 显示事件图像，按 q 退出
.venv/bin/python sensor/gui.py
```

GUI 沿用参考 raw 的绘制规则：将两次显示之间收到的所有原始事件累积到 320×320
灰底图像，ON 画白、OFF 画黑，同一像素由后到事件的极性覆盖。每次显示取出图像后
立即清灰，再上下翻转并用最近邻插值放大至 640×640，保留相同的 `raw` 标题条。
默认以 60 FPS 刷新；没有新事件的下一次显示为灰底。按本示例约定保留全部原始事件，
不应用参考 tracking 工程中针对特定设备的 9 个坏点过滤，也不进行去畸变。

窗口标题中的 `FPS (1 ms)` 按设备事件时间推进的完整毫秒数除以主机经过秒数统计，
连续采集时约为 1000；`Display FPS` 独立统计显示刷新。`--display-fps` 只调整显示刷新
上限，事件接收和时间统计继续执行；没有新设备时间时窗口率降为零，不按主机时间
补造窗口。事件索引缺口或设备时间回退时 GUI 明确报错。
SDK 只发布事件，图像绘制在 GUI 内完成，不通过 IPC 发送图像或时间槽。

共享现有服务时，为服务和示例显式指定相同的自定义 IPC 端点，例如：

```bash
.venv/bin/imprintx-sdk --device sensor /dev/ttyACM0 \
  --data-endpoint ipc:///tmp/sensor-data.sock \
  --control-endpoint ipc:///tmp/sensor-control.sock

.venv/bin/python sensor/stream.py --duration 10 \
  --data-endpoint ipc:///tmp/sensor-data.sock \
  --control-endpoint ipc:///tmp/sensor-control.sock
```

GUI 使用相同的端点参数。Sensor 的两个端点均须使用 `ipc://`，原 TCP 端点须改为
本机 IPC 地址。示例退出时会停止采集；共享服务中的其他客户端也会受到影响。

Imprint X 仅在产生真实事件时发布数据。`stream.py --duration` 从启动采集后计时，
无事件也按时结束；`Client.receive(timeout)` 在期限内无事件时返回 `None`，
`timeout=0` 执行非阻塞读取。
订阅握手、控制响应超时及服务端错误仍抛出异常；等待控制回复期间收到的事件保留
到后续读取，客户端暂存队列满时明确报错。

订阅者应持续消费数据；逐条打印可能跟不上事件速率。事件被覆盖造成的全局索引缺口
由 stream 在退出时报告，GUI 则明确报错，不补造缺失事件。

## Imprint TUI

TUI 示例共用 SDK 中的 `imprintx.tui.client`，默认自动启动并回收纯通信服务。
需要 V1.5 及以上固件，SDK 服务与客户端须同步更新。

```bash
# 查看五通道数据流
.venv/bin/python tui/stream.py --duration 10

# 显示五通道图像和帧率，按 q 退出
.venv/bin/python tui/gui.py

# 保存五通道 PNG 和拼图
.venv/bin/python tui/save_image.py --output-dir snapshots
```

仅连接一个串口设备时可省略端口；多个设备时将目标端口作为第一个参数，例如：

```bash
.venv/bin/python tui/gui.py /dev/ttyACM0
```

GUI 默认以 60 FPS 为显示刷新上限，可用 `--display-fps` 调整。
流、GUI 和截图示例退出时只关闭自身订阅，连接共享服务时不会发送 `STOP`
中断其他客户端；示例自动启动的私有服务仍在退出时回收。
连接现有纯通信服务时，为服务和示例指定相同的端点：

```bash
.venv/bin/imprintx-sdk --device tui --no-record /dev/ttyACM0 \
  --data-endpoint ipc:///tmp/tui-data.sock \
  --control-endpoint ipc:///tmp/tui-control.sock

.venv/bin/python tui/gui.py \
  --data-endpoint ipc:///tmp/tui-data.sock \
  --control-endpoint ipc:///tmp/tui-control.sock
```

Windows 下服务命令使用 `.venv\Scripts\imprintx-sdk.exe`。
上述 `ipc://` 共享服务示例适用于支持 IPC 的系统；Sensor 的两个端点均要求 `ipc://`。

### OTG 固件升级

`upgrade.py` 调用 SDK 中的 `imprintx.tui.upgrade`；镜像校验、升级协议和串口传输
均由 SDK 实现。使用示例前安装上面的依赖（含 `pyserial`），并退出占用目标设备的
SDK 服务及其他占用串口的程序。设备须预装匹配的 bootloader，并支持 App 固件传输命令；
请使用维护者提供的、匹配硬件的 App `.bin` 镜像。

```bash
# 仅检查镜像，不打开串口
.venv/bin/python tui/upgrade.py /path/to/app.bin --check

# 升级指定的 TUI（Windows 使用 --port COM3）
.venv/bin/python tui/upgrade.py /path/to/app.bin --port /dev/ttyACM0
```

命令超时和重启等待默认均为 30 秒，可用 `--timeout` 和 `--boot-timeout` 调整。
升级会停止图像和 IMU 上报；脚本不自动重传，重启后须核对设备身份和固件构建信息，
核对失败返回错误。同构建重刷只能确认该构建仍在运行，不能证明发生过重新安装。
当前尚未完成真实设备升级、重枚举和断电恢复验证；App 无法启动时请联系维护者恢复。
