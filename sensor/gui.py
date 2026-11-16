"""Display ImprintX Sensor events published by the SDK process."""
import os
import time
from contextlib import ExitStack
from enum import Enum

import numpy as np

# Suppress Qt warnings before cv2 initializes its GUI backend
os.environ["QT_LOGGING_RULES"] = "*.warning=false"
import cv2

from imprintx.messaging import CONTROL_ENDPOINT, DATA_ENDPOINT, Control
from imprintx.sensor import SENSOR_HEIGHT, SENSOR_WIDTH

from client import Client, argument_parser, launch


class EventFrames:
    """Accumulate the raw view between displays; count 1 ms windows separately."""

    def __init__(self):
        self.image = np.full((SENSOR_HEIGHT, SENSOR_WIDTH, 3), 128, dtype=np.uint8)
        self.start_us = None
        self.last_us = None

    def update(self, events):
        timestamps = events["timestamp_us"]
        if not len(events):
            return 0
        if ((self.last_us is not None and int(timestamps[0]) < self.last_us)
                or np.any(timestamps[1:] < timestamps[:-1])):
            raise RuntimeError("[TS_ERROR_DATA:-8] preview: Device timestamp regressed")
        if self.start_us is None:
            self.start_us = int(timestamps[0])
        self.last_us = int(timestamps[-1])
        completed = (self.last_us - self.start_us) // 1_000
        self.start_us += completed * 1_000
        # Match TrackingRuntime.raw: later events overwrite earlier polarities.
        self.image[events["y"], events["x"]] = np.where(
            events["polarity"][:, None], 255, 0
        )
        return completed

    def render(self):
        raw = self.image.copy()
        self.image.fill(128)
        frame = cv2.resize(cv2.flip(raw, 0), (640, 640), interpolation=cv2.INTER_NEAREST)
        cv2.rectangle(frame, (0, 0), (640, 35), (0, 0, 0), -1)
        cv2.putText(frame, "raw", (6, 24), 0, 0.5, (0, 255, 255), 1)
        return frame


class _PreviewPhase(Enum):
    RECEIVE = ("streaming", "receive")
    DISPLAY = ("streaming", "display")


def show_gui(data_endpoint=DATA_ENDPOINT, control_endpoint=CONTROL_ENDPOINT,
             display_fps=60.0, port=None):
    if display_fps is not None and (not np.isfinite(display_fps) or display_fps <= 0):
        raise ValueError("display_fps must be finite and positive")
    cv2.setNumThreads(1)
    display_interval = 0.0 if display_fps is None else 1.0 / display_fps
    frames = EventFrames()
    fps_counter = display_counter = 0
    fps_value = display_value = 0.0
    with launch("sensor", port, data_endpoint, control_endpoint) as endpoints, \
            Client(*endpoints) as sensor, ExitStack() as cleanup:
        cleanup.callback(cv2.destroyAllWindows)
        sensor.control(Control.SET_LIGHT, True)
        cleanup.callback(sensor.control, Control.SET_LIGHT, False)
        cleanup.enter_context(sensor.streaming())
        fps_timer = time.monotonic()
        next_display = fps_timer + display_interval
        phase = _PreviewPhase.RECEIVE
        cv2.namedWindow("ImprintX Sensor", cv2.WINDOW_NORMAL)
        cv2.resizeWindow("ImprintX Sensor", 640, 640)
        while True:
            if phase == _PreviewPhase.RECEIVE:
                batch = sensor.receive(max(0.0, next_display - time.monotonic()))
                if batch is not None and len(batch):
                    if sensor.dropped_events:
                        raise RuntimeError(
                            f"[TS_ERROR_DATA:-8] preview: Event index gap: {sensor.dropped_events} events"
                        )
                    fps_counter += frames.update(batch.events)
                    if time.monotonic() < next_display:
                        continue
                phase = _PreviewPhase.DISPLAY
            now = time.monotonic()
            if now - fps_timer >= 1.0:
                fps_value = fps_counter / (now - fps_timer)
                display_value = display_counter / (now - fps_timer)
                fps_counter = display_counter = 0
                fps_timer = now
            cv2.imshow("ImprintX Sensor", frames.render())
            cv2.setWindowTitle(
                "ImprintX Sensor",
                f"ImprintX Sensor | FPS (1 ms): {fps_value:.1f} | "
                f"Display FPS: {display_value:.1f}",
            )
            display_counter += 1
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
            next_display = now + display_interval
            phase = _PreviewPhase.RECEIVE
    if sensor.dropped_events:
        print(f"Stream gaps: {sensor.dropped_events} events")


if __name__ == "__main__":
    parser = argument_parser(__doc__)
    parser.add_argument("--display-fps", type=float, default=60.0,
                        help="display refresh limit (default: 60); event windows remain 1 ms")
    args = parser.parse_args()
    if args.display_fps is not None and (
        not np.isfinite(args.display_fps) or args.display_fps <= 0
    ):
        parser.error("--display-fps must be finite and positive")
    try:
        show_gui(args.data_endpoint, args.control_endpoint, args.display_fps, args.port)
    except KeyboardInterrupt:
        pass
