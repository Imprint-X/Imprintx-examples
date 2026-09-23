"""Record two Touch Gloves and an Ego camera until Ctrl+C."""
from __future__ import annotations

import argparse
import json
import signal
import subprocess
import sys
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from imprintx import list_ports

from client import Client, Control, launch


def _stop(processes):
    for process in processes:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
    for process in processes:
        if process.poll() is None:
            try:
                process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ports", nargs="*", metavar="PORT")
    parser.add_argument("--output-dir", type=Path, default=Path("recordings"))
    parser.add_argument("--crf", type=int, default=18)
    parser.add_argument("--camera-device", type=int, default=0)
    parser.add_argument("--no-camera-preview", action="store_true")
    parser.add_argument(
        "--encoder", choices=("libx265", "hevc_nvenc"), default="libx265",
        help="video encoder backend (default: libx265; hevc_nvenc for NVIDIA GPU)",
    )
    args = parser.parse_args()
    if len(args.ports) not in (0, 2):
        parser.error("pass either no serial ports or exactly two")
    ports = args.ports or list_ports()
    if len(ports) != 2:
        parser.error("automatic discovery requires exactly two serial ports")

    session_dir = args.output_dir / datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir.mkdir(parents=True)
    recorder = Path(__file__).with_name("record.py")

    with ExitStack() as stack:
        connections = [
            (port, *stack.enter_context(launch("glove", port)))
            for port in ports
        ]

        devices = []
        device_records = {}
        for port, data_endpoint, control_endpoint in connections:
            with Client(data_endpoint, control_endpoint, subscribe_images=False) as client:
                client.control(Control.STOP)
                sn = client.control(Control.GET_SN)
                name = {"L": "left", "R": "right"}.get(sn[2:3].upper())
                if name is None:
                    raise RuntimeError(f"Touch Glove SN has no L/R hand marker: {sn}")
                if name in device_records:
                    raise RuntimeError(f"Connected Touch Gloves are both {name}-hand devices")
                device_records[name] = {"port": port, "sn": sn}
                devices.append((name, data_endpoint, control_endpoint))
                if client.control(Control.SYNC_RTC) is not True:
                    raise RuntimeError(
                        "Touch Glove did not acknowledge RTC synchronization"
                    )
        with (session_dir / "devices.json").open("x", encoding="utf-8") as file:
            json.dump(device_records, file, indent=2)
            file.write("\n")

        processes = []
        try:
            for name, data_endpoint, control_endpoint in devices:
                processes.append(subprocess.Popen([
                    sys.executable,
                    str(recorder),
                    "--data-endpoint", data_endpoint,
                    "--control-endpoint", control_endpoint,
                    "--output", str(session_dir / f"{name}.mp4"),
                    "--crf", str(args.crf),
                    "--encoder", args.encoder,
                ], start_new_session=True))
            camera_command = [
                sys.executable,
                str(Path(__file__).with_name("camera.py")),
                "--device", str(args.camera_device),
                "--output", str(session_dir / "camera.mp4"),
                "--crf", str(args.crf),
                "--encoder", args.encoder,
            ]
            if args.no_camera_preview:
                camera_command.append("--no-preview")
            processes.append(subprocess.Popen(camera_command, start_new_session=True))
            print(
                f"Recording both gloves and camera to {session_dir}; press Ctrl+C to stop.",
                flush=True,
            )
            while all(process.poll() is None for process in processes):
                time.sleep(0.1)
        except KeyboardInterrupt:
            print("\nStopping all recorders...", flush=True)
        finally:
            _stop(processes)
            returncodes = [process.returncode for process in processes]
            for _, data_endpoint, control_endpoint in connections:
                try:
                    with Client(data_endpoint, control_endpoint,
                                subscribe_images=False) as client:
                        client.control(Control.STOP)
                except Exception:
                    pass

    if any(returncode != 0 for returncode in returncodes):
        return 1
    print(f"Recordings saved to {session_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
