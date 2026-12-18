"""TacPrint monitor for live streams, image sequences and depth sweeps."""

import argparse
import signal
from pathlib import Path

import numpy as np
from imprintx_ext import MODEL_PATH
from PyQt5 import QtCore, QtGui
from PyQt5 import QtWidgets as Qt
from pyqtgraph import PlotWidget, mkPen

if __package__:
    from .cloud_view import DEFAULT_VIEW, CloudView
    from .worker import DATA, DEMO_JOBS, DEMO_STEPS, Inference
else:
    from cloud_view import DEFAULT_VIEW, CloudView
    from worker import DATA, DEMO_JOBS, DEMO_STEPS, Inference


class Monitor(Qt.QWidget):
    def __init__(self, args):
        super().__init__()
        self.setWindowTitle(f"Imprint TUI · 触觉推理 · {MODEL_PATH.name}")
        self.resize(1440, 860)
        self.worker = Inference(args)
        self.args = args
        self.live = self.worker.live
        self.history = ()
        self.results = {}
        self.info = self.batch = None
        self.setStyleSheet("""
            QWidget { background: #f5f8fb; color: #142d44; font-size: 14px; }
            QLabel#title { font-size: 21px; font-weight: bold; }
            QLabel#device, QLabel#status { color: #496077; font-size: 13px; }
            QLabel#values { font-size: 16px; font-weight: bold; }
            QToolButton, QPushButton, QComboBox {
                background: #ffffff; border: 1px solid #d2dfe9; border-radius: 7px; padding: 6px 12px;
            }
            QToolButton { padding: 9px 0; border-width: 2px; font-weight: bold; }
            QToolButton:hover, QPushButton:hover, QComboBox:hover { border-color: #6f9bc5; }
            QToolButton:checked, QPushButton:checked {
                background: #e1f6f1; border-color: #008575; color: #006e61;
            }
            QToolButton:disabled, QPushButton:disabled { color: #7890a1; }
            QSlider::groove:horizontal { height: 5px; background: #d9e6ef; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #008575; border-radius: 2px; }
            QSlider::handle:horizontal { background: #008575; width: 14px; margin: -5px 0; border-radius: 7px; }
        """)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 12)
        layout.setSpacing(12)
        header = Qt.QHBoxLayout()
        header.addWidget(Qt.QLabel("Imprint TUI    /    触觉推理", objectName="title"))
        header.addStretch()
        self.device = Qt.QLabel(objectName="device")
        header.addWidget(self.device)
        if args.demo:
            header.addWidget(Qt.QLabel("    演示压深"))
            self.slider = Qt.QSlider(QtCore.Qt.Horizontal)
            self.slider.setRange(0, DEMO_STEPS - 1)
            self.slider.setValue(self.worker.depth)
            self.slider.setFixedWidth(165)
            self.slider.valueChanged.connect(self.worker.set_depth)
            header.addWidget(self.slider)
            depth = Qt.QLabel("2.0 mm")
            self.slider.valueChanged.connect(lambda value: depth.setText(f"{value / 10:.1f} mm"))
            header.addWidget(depth)
        if args.baseline:
            self.slider = Qt.QSlider(QtCore.Qt.Horizontal)
            self.slider.setRange(0, len(args.inputs) - 1)
            self.slider.setTracking(False)
            self.slider.setFixedWidth(180)
            self.slider.valueChanged.connect(self.worker.set_depth)
            header.addWidget(Qt.QLabel("图像序号"))
            header.addWidget(self.slider)
            self.slider.setToolTip("左右方向键逐帧切换")
        if not self.live:
            self.reference = Qt.QPushButton("查看空载基线", checkable=True)
            self.reference.toggled.connect(self.show_images)
            header.addWidget(self.reference)
        if self.live:
            self.pause = Qt.QPushButton("暂停显示", checkable=True, enabled=False)
            self.pause.toggled.connect(
                lambda on: self.pause.setText("继续显示" if on else "暂停显示")
            )
            self.calibrate = Qt.QPushButton("重新去皮", enabled=False)
            self.calibrate.setToolTip("标定前请让所有传感器保持空载")
            self.calibrate.clicked.connect(self.recalibrate)
            header.addWidget(self.pause)
            header.addWidget(self.calibrate)
        layout.addLayout(header)

        images = Qt.QHBoxLayout()
        self.channels = Qt.QButtonGroup(self)
        for channel in range(len(args.pair) if args.pair else 1 if args.baseline else 5):
            button = Qt.QToolButton(enabled=False)
            button.setCheckable(True)
            button.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            button.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Preferred)
            button.setText(f"CH {channel}    无信号")
            self.channels.addButton(button, channel)
            images.addWidget(button, 1)
        self.channels.idClicked.connect(self.draw_selection)
        layout.addLayout(images)

        controls = Qt.QHBoxLayout()
        self.values = Qt.QLabel(objectName="values")
        controls.addWidget(self.values)
        controls.addStretch()
        self.field = Qt.QComboBox()
        self.field.addItems(["校准力场", "FEM 力场"])
        self.field.currentIndexChanged.connect(self.draw_selection)
        controls.addWidget(self.field)
        self.vectors = Qt.QPushButton("显示向量", checkable=True, checked=True)
        self.vectors.toggled.connect(self.draw_selection)
        controls.addWidget(self.vectors)
        top = Qt.QPushButton("俯视")
        top.clicked.connect(lambda: self.set_camera((0, 90, 1.0)))
        controls.addWidget(top)
        reset = Qt.QPushButton("重置视角")
        reset.clicked.connect(lambda: self.set_camera(DEFAULT_VIEW))
        controls.addWidget(reset)
        layout.addLayout(controls)

        clouds = Qt.QHBoxLayout()
        self.disp = CloudView("位移点云   |Δr|", "mm")
        self.force = CloudView("力点云   |F|  /  节点", "N")
        for view in (self.disp, self.force):
            clouds.addWidget(view)
            view.camera_changed.connect(self.set_camera)
        signals = Qt.QVBoxLayout()

        def plot(x, y):
            chart = PlotWidget(background="white")
            chart.setMinimumSize(260, 145)
            chart.setMouseEnabled(x=False, y=False)
            chart.hideButtons()
            chart.setMenuEnabled(False)
            chart.showGrid(x=True, y=True, alpha=0.17)
            for axis, label in [("bottom", x), ("left", y)]:
                chart.getAxis(axis).enableAutoSIPrefix(False)
                chart.getAxis(axis).setTextPen("#456077")
                chart.setLabel(axis, label, color="#456077")
            signals.addWidget(chart)
            return chart

        x_label = "相对时间 (s)" if self.live else "压深 (mm)" if args.demo else "图像序号"
        force = plot(x_label, "三维力 (N)")
        legend = Qt.QLabel(
            '<b style="color:#008575">Fx</b>　<b style="color:#bb5708">Fy</b>　<b style="color:#7047ce">Fz</b>'
        )
        legend.setAlignment(QtCore.Qt.AlignCenter)
        signals.insertWidget(0, legend)
        self.curves = [
            force.plot(
                name=k,
                pen=mkPen(c, width=2),
                symbol=None if self.live else "o",
                symbolSize=5,
                symbolBrush=c,
            )
            for k, c in zip(("Fx", "Fy", "Fz"), ("#008575", "#bb5708", "#7047ce"), strict=True)
        ]
        if self.live:
            force.setXRange(-5, 0, padding=0)
        elif args.demo:
            force.setXRange(0, 2, padding=0.04)
        else:
            force.setXRange(-0.5, max(0.5, len(args.inputs) - 0.5), padding=0)
        self.contact = plot("接触 X (mm)", "接触 Y (mm)")
        self.contact.setAspectLocked(True)
        self.contact.addLine(x=0, pen="#afc0cd")
        self.contact.addLine(y=0, pen="#afc0cd")
        self.trail = self.contact.plot(pen=mkPen("#4aa99e", width=2.4))
        self.dot = self.contact.plot(pen=None, symbol="o", symbolSize=11, symbolBrush="#008575")
        clouds.addLayout(signals)
        for i in range(3):
            clouds.setStretch(i, 1)
        layout.addLayout(clouds, 1)
        self.status = Qt.QLabel(objectName="status")
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setText(
            "正在连接并标定，请保持所有传感器空载…" if self.live else "正在加载模型并推理…"
        )
        layout.addWidget(self.status)

        self.timer = QtCore.QTimer(self, interval=33)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.worker.failed.connect(self.failed)
        self.worker.start()

    def resizeEvent(self, event):
        side = min(166, self.width() // 5 - 34, self.height() // 5)
        for button in self.channels.buttons():
            button.setIconSize(QtCore.QSize(side, side))
            button.setFixedHeight(side + 82)

    def set_camera(self, camera):
        for view in (self.disp, self.force):
            view.set_camera(camera)

    def failed(self, message):
        self.timer.stop()
        self.status.setStyleSheet("color: #b93127")
        self.status.setText(f"推理已停止    {message}")
        if self.live:
            self.calibrate.setEnabled(False)
            self.pause.setEnabled(False)
        if hasattr(self, "slider"):
            self.slider.setEnabled(False)

    def recalibrate(self):
        self.calibrate.setEnabled(False)
        self.pause.setChecked(False)
        self.pause.setEnabled(False)
        self.status.setText("正在重新去皮，请保持所有传感器空载…")
        self.worker.recalibrate.set()

    def refresh(self):
        if self.live and (self.pause.isChecked() or self.worker.recalibrate.is_set()):
            return
        snapshot = self.worker.snapshot(self.batch)
        if snapshot is None:
            return
        self.batch, info, label, self.history = snapshot
        if info != self.info:
            print(info, flush=True)
            self.info = info
            device = (
                "已回退到 CPU，推理可能变慢"
                if info.device_id is None
                else f"GPU {info.device_id}   ·   {info.device_name}"
            )
            self.device.setText(f"{info.model_name}    ·    {device}")
        if self.live:
            self.pause.setEnabled(True)
            self.calibrate.setEnabled(True)
        self.status.setText(
            f"{label}     /     {self.batch.total_frames} 路推理 {self.batch.inference_time_ms:.2f} ms"
            "          点击原图切换通道    ·    拖动旋转    ·    滚轮缩放    ·    悬停查看 XYZ 分量"
        )
        previous = self.results
        self.results = {}
        for index, result in enumerate(self.batch):
            channel = result.channel if self.live else index
            name = DEMO_JOBS[index].removeprefix("g~") if self.args.demo else f"CH {channel}"
            contact = bool(result.disp.any() or result.force_cal_N.any())
            self.results[channel] = (name, result, contact)
            button = self.channels.button(channel)
            xy = (
                f"XY  {result.contact_x:+.2f}  {result.contact_y:+.2f} mm"
                if result.in_contact
                else "未接触"
            )
            button.setText(
                f"{name}    |F| {result.force_mag:.2f} N\n"
                f"Fxyz  {result.fx:+.2f}  {result.fy:+.2f}  {result.fz:+.2f} N\n{xy}"
            )
            button.setToolTip(
                str(self.args.pair[index][-1]) if self.args.pair else result.sensor_id or name
            )
            button.setEnabled(True)
        for channel in previous.keys() - self.results.keys():
            button = self.channels.button(channel)
            button.setEnabled(False)
            button.setIcon(QtGui.QIcon())
            button.setText(f"CH {channel}    无信号")
            button.setToolTip("")
        if self.channels.checkedId() not in self.results:
            self.channels.button(next(iter(self.results))).setChecked(True)
        self.show_images()
        self.draw_selection()

    def show_images(self):
        for channel, (_, result, _) in self.results.items():
            image = result.image
            if not self.live and self.reference.isChecked():
                image = self.worker.baseline[channel]
            image = np.ascontiguousarray(image)
            gray = QtGui.QImage(
                image.data, 192, 192, image.strides[0], QtGui.QImage.Format_Grayscale8
            )
            self.channels.button(channel).setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(gray)))

    def draw_selection(self):
        if not self.results:
            return
        ch = self.channels.checkedId()
        name, r, contact = self.results[ch]
        samples = np.array([row[ch] for _, row in self.history])
        times = np.array([t for t, _ in self.history])
        if self.live:
            times -= times[-1]
        for curve, axis in zip(self.curves, samples.T[:3], strict=True):
            curve.setData(times, axis)
        xy = samples[:, 3:]
        span = max(6, float(np.ceil(np.abs(np.nan_to_num(xy)).max())))
        self.contact.setRange(xRange=(-span, span), yRange=(-span, span), padding=0.03)
        self.trail.setData(xy[:, 0], xy[:, 1], connect="finite")
        if r.in_contact:
            self.dot.setData([r.contact_x], [r.contact_y])
        else:
            self.dot.clear()
        air = r.surface_mm - r.disp
        x, y, z = r.contact_force_N
        pos = f"接触 XY  {r.contact_x:+.2f}, {r.contact_y:+.2f} mm" if r.in_contact else "无接触"
        self.values.setText(f"{name}   Fx {x:+.2f} N   Fy {y:+.2f} N   Fz {z:+.2f} N    {pos}")
        if not contact:
            self.disp.set_unloaded(air)
            self.force.set_unloaded(air)
            return
        surface = r.surface_mm
        force = r.force_cal_N if self.field.currentIndex() == 0 else r.force
        show = self.vectors.isChecked()
        self.disp.set_field(surface, r.disp, displacement=True, show_vectors=show)
        self.force.set_field(surface, force, displacement=False, show_vectors=show)

    def closeEvent(self, event):
        self.timer.stop()
        self.worker.requestInterruption()
        self.worker.changed.set()
        self.worker.wait()
        event.accept()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="*", type=Path, help="Serial port or offline images")
    parser.add_argument("--device-id", type=int, default=0, help="CUDA device ordinal")
    parser.add_argument(
        "--min-force-n",
        type=float,
        default=0.2,
        help="Peak calibrated node force in N (default: %(default)s)",
    )
    parser.add_argument(
        "--min-displacement-mm",
        type=float,
        default=0.1,
        help="Minimum peak displacement in mm (default: %(default)s)",
    )
    parser.add_argument("--data-dir", type=Path, default=DATA, help="Demo data directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--demo", action="store_true", help="Explore five recorded C09 sequences offline"
    )
    mode.add_argument(
        "--pair",
        nargs=6,
        action="append",
        type=Path,
        metavar="PNG",
        help="Five unloaded images followed by one current image per channel",
    )
    mode.add_argument(
        "--baseline", type=Path, nargs=5, help="Five unloaded frames for a single-channel sequence"
    )
    args = parser.parse_args(argv)
    if args.baseline and not args.inputs:
        parser.error("--baseline requires one or more input images")
    if not args.baseline and len(args.inputs) > 1:
        parser.error("Pass only one serial port or use --baseline")
    args.port = str(args.inputs[0]) if args.inputs and not args.baseline else None
    for threshold in (args.min_force_n, args.min_displacement_mm):
        if not np.isfinite(threshold) or threshold < 0:
            parser.error("Contact thresholds must be finite and non-negative")
    if args.port and (args.demo or args.pair):
        parser.error("Do not specify a TUI port in offline mode")
    if args.pair and len(args.pair) > 5:
        parser.error("Expected at most five --pair options")
    return args


def main():
    args = parse_args()
    app = Qt.QApplication([])
    window = Monitor(args)
    signal.signal(signal.SIGINT, lambda *_: QtCore.QTimer.singleShot(0, window.close))
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
