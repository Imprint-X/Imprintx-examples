"""Print ImprintX Sensor events published by the SDK process."""
import math
import time

from client import Client, argument_parser, launch
from imprintx.messaging import CONTROL_ENDPOINT, DATA_ENDPOINT, Control


def stream(data_endpoint=DATA_ENDPOINT, control_endpoint=CONTROL_ENDPOINT, duration=None):
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        raise ValueError("duration must be finite and positive")
    with Client(data_endpoint, control_endpoint) as client:
        client.control(Control.START)
        try:
            started = None
            while True:
                batch = client.receive()
                if started is None:
                    started = time.monotonic()
                yield batch
                if duration is not None and time.monotonic() - started >= duration:
                    break
        finally:
            client.control(Control.STOP)


if __name__ == "__main__":
    parser = argument_parser(__doc__)
    parser.add_argument("--duration", type=float)
    args = parser.parse_args()
    try:
        with launch("sensor", args.port, args.data_endpoint, args.control_endpoint) as endpoints:
            for batch in stream(*endpoints, args.duration):
                print(f"batch={batch.batch_id} time={batch.timestamp_us}us "
                      f"events={len(batch)}", flush=True)
    except KeyboardInterrupt:
        pass
