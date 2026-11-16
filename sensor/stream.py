"""Print ImprintX Sensor events published by the SDK process."""
import math
import sys
import time

from client import Client, argument_parser, launch
from imprintx.messaging import CONTROL_ENDPOINT, DATA_ENDPOINT


def stream(data_endpoint=DATA_ENDPOINT, control_endpoint=CONTROL_ENDPOINT, duration=None):
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        raise ValueError("duration must be finite and positive")
    with Client(data_endpoint, control_endpoint) as client:
        try:
            with client.streaming():
                started = time.monotonic()
                while True:
                    remaining = (
                        duration - (time.monotonic() - started)
                        if duration is not None else 2.0
                    )
                    if remaining <= 0:
                        break
                    batch = client.receive(min(2.0, remaining))
                    if batch is not None:
                        yield batch
        finally:
            if client.dropped_events:
                print(f"Stream gaps: {client.dropped_events} events", file=sys.stderr)


if __name__ == "__main__":
    parser = argument_parser(__doc__)
    parser.add_argument("--duration", type=float)
    args = parser.parse_args()
    try:
        with launch("sensor", args.port, args.data_endpoint, args.control_endpoint) as endpoints:
            for batch in stream(*endpoints, args.duration):
                print("\n".join(
                    f"x={event.x} y={event.y} polarity={int(event.polarity)} "
                    f"timestamp_us={event.timestamp_us}"
                    for event in batch
                ), flush=True)
    except KeyboardInterrupt:
        pass
