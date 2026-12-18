"""Print TUI force batches from the installed SDK."""

import argparse

from imprintx_ext import DenseTUIInference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", nargs="?", help="TUI serial port, for example /dev/ttyACM0")
    parser.add_argument("--device-id", type=int, default=0, help="CUDA device ordinal")
    args = parser.parse_args()
    with DenseTUIInference(args.port, device_id=args.device_id) as tui:
        print("Keep the sensors unloaded during calibration and tare.", flush=True)
        tui.calibrate()
        info = tui.info
        print(info, flush=True)
        while True:
            batch = tui.receive()
            if tui.info != info:
                info = tui.info
                print(info, flush=True)
            print(
                f"batch={batch.batch_id} time={batch.timestamp_us}us "
                f"inference={batch.inference_time_ms:.2f}ms skipped={tui.skipped_batches}"
            )
            for r in batch:
                if not r.in_contact:
                    print(f"  CH{r.channel}  contact=none")
                    continue
                position = f"({r.contact_x:.2f}, {r.contact_y:.2f}) mm"
                print(
                    f"  CH{r.channel}  F=({r.fx:+.3f}, {r.fy:+.3f}, {r.fz:+.3f}) N  contact={position}"
                )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
