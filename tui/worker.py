"""Run live or offline inference off the Qt UI thread."""

import logging
from collections import deque
from pathlib import Path
from threading import Event, Lock

import numpy as np
from imprintx_ext import DenseInference, DenseTUIInference
from PyQt5 import QtCore

if __package__:
    from .offline import read_baselines, read_grayscale
else:
    from offline import read_baselines, read_grayscale

EXAMPLES = Path(__file__).resolve().parents[1]
DATASET = Path("Train-denseforce/data/TacPrint-3.6.3/TacPrint-3.6.3-C09")
# The examples can be cloned on their own or run inside the inference project.
DATA = EXAMPLES.parent / DATASET
if not DATA.is_dir() and (EXAMPLES.parent.parent / DATASET).is_dir():
    DATA = EXAMPLES.parent.parent / DATASET
DEMO_STEPS = 21
DEMO_JOBS = ("r10-002", "r3-008", "r5-006", "g~cylinder-007", "r10-003")


def demo_paths(data_dir):
    # Only use filenames and depths. All displayed fields come from inference.
    if not (data_dir / "clouds").is_dir():
        raise FileNotFoundError("Use --data-dir to select the C09 directory containing clouds/")
    paths = []
    for job in DEMO_JOBS:
        with np.load(data_dir / "clouds" / f"{job}.npz", allow_pickle=False) as seq:
            if not np.allclose(seq["nominal_depth_mm"], np.arange(DEMO_STEPS) / 10):
                raise ValueError(f"Unexpected demo depths in {job}")
            paths.append([data_dir / name for name in seq["image_relative_path"]])
    return paths


class Inference(QtCore.QThread):
    failed = QtCore.pyqtSignal(str)

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.live = not (args.demo or args.pair or args.baseline)
        self.latest = None
        self.history = deque()
        self.lock = Lock()
        self.baseline = None
        self.recalibrate = Event()
        self.depth = DEMO_STEPS - 1 if args.demo else 0
        self.changed = Event()
        self.changed.set()

    def set_depth(self, value):
        self.depth = value
        self.changed.set()

    @staticmethod
    def readings(batch):
        return {
            r.channel if r.channel is not None else i: (*r.contact_force_N, *r.contact_xy_mm)
            for i, r in enumerate(batch)
        }

    def publish(self, batch, info, label, step=None):
        # Keep only the latest full batch. Older points need five scalars per channel.
        t = batch.timestamp_us / 1e6 if step is None else step
        sample = self.readings(batch)
        with self.lock:
            if step is not None and self.history and t <= self.history[-1][0]:
                self.history.clear()
            self.history.append((t, sample))
            span = 5 if step is None else 100
            while t - self.history[0][0] > span:
                self.history.popleft()
            self.latest = batch, info, label

    def snapshot(self, previous):
        with self.lock:
            if self.latest is None or self.latest[0] is previous:
                return None
            return *self.latest, tuple(self.history)

    def run(self):
        options = {
            "device_id": self.args.device_id,
            "min_force_n": self.args.min_force_n,
            "min_displacement_mm": self.args.min_displacement_mm,
        }
        try:
            if not self.live:
                self.offline(DenseInference(**options))
                return
            with DenseTUIInference(self.args.port, **options) as tui:
                tui.calibrate()
                while not self.isInterruptionRequested():
                    if self.recalibrate.is_set():
                        tui.calibrate()
                        with self.lock:
                            self.latest = None
                            self.history.clear()
                        self.recalibrate.clear()
                    batch = tui.receive()
                    # Publish the whole snapshot at once. Never queue full batches in Qt.
                    self.publish(
                        batch, tui.info, f"批次 {batch.batch_id}    跳过 {tui.skipped_batches} 批"
                    )
        except Exception as exc:
            logging.getLogger(__name__).exception("Dense inference stopped")
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    def selected_steps(self):
        """Yield the current slider position on startup and after each change."""
        while not self.isInterruptionRequested():
            self.changed.wait()
            if self.isInterruptionRequested():
                return
            self.changed.clear()
            yield self.depth

    def offline(self, engine):
        if self.args.demo:
            self.demo(engine)
            return
        if self.args.pair:
            references = [group[:-1] for group in self.args.pair]
            engine.calibrate_images(read_baselines(references))
            self.baseline = engine.baseline
            batch = engine.predict_images(read_grayscale(group[-1]) for group in self.args.pair)
            self.publish(batch, engine.info, "离线图像", 0)
            return

        engine.calibrate_images(read_baselines([self.args.baseline]))
        self.baseline = engine.baseline
        for index in self.selected_steps():
            path = self.args.inputs[index]
            batch = engine.predict_images([read_grayscale(path)])
            label = f"图像 {index + 1}/{len(self.args.inputs)}   {path.name}"
            self.publish(batch, engine.info, label, index)

    def demo(self, engine):
        paths = demo_paths(self.args.data_dir)
        # The depth sweeps contain loaded frames from step 1 onward.
        zeros = [sorted(p[0].parent.glob("tactile_contact_zero_*.jpg"))[:5] for p in paths]
        if any(len(group) != 5 for group in zeros):
            raise ValueError("Need five unloaded reference images per demo channel")
        engine.calibrate_images(read_baselines(zeros))
        self.baseline = engine.baseline
        # Each demo depth is evaluated once. The slider reuses these aligned batches.
        sweep = []
        for step in range(DEMO_STEPS):
            if self.isInterruptionRequested():
                return
            batch = engine.predict_images([read_grayscale(p[step]) for p in paths])
            sweep.append(batch)
        for depth in self.selected_steps():
            with self.lock:
                self.history = deque(
                    (i / 10, self.readings(batch)) for i, batch in enumerate(sweep[: depth + 1])
                )
                self.latest = sweep[depth], engine.info, f"离线演示    标称压深 {depth / 10:.1f} mm"
