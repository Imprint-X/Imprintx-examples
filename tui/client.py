"""Shared subscriber and CLI arguments for the TUI examples."""
from __future__ import annotations

import argparse

from imprintx.tui.client import (
    Client,
    Control,
    DeviceSyncState,
    Frame,
    FrameBatch,
    IMU_DTYPE,
    ImuBatch,
    ImuSample,
    StreamDiscontinuityError,
)
from imprintx.messaging import CONTROL_ENDPOINT, DATA_ENDPOINT
from imprintx.service import launch


def argument_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("port", nargs="?", help="serial port; auto-detect if omitted")
    parser.add_argument("--data-endpoint", default=DATA_ENDPOINT)
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT)
    return parser
