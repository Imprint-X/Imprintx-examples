"""Shared stream subscriber and control client for ImprintX Sensor examples."""
from __future__ import annotations

import argparse
import json
import math
import time
import uuid
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
import numpy as np

import zmq

from imprintx.sensor import EVENT_DTYPE
from imprintx.messaging import (
    CONTROL_ENDPOINT, DATA_ENDPOINT, QUEUE_SIZE, Control, send_json, socket,
)
from imprintx.service import launch as launch


def argument_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("port", nargs="?", help="serial port; auto-detect if omitted")
    parser.add_argument("--data-endpoint", default=DATA_ENDPOINT)
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT)
    return parser


@dataclass(frozen=True)
class EventBatch:
    session: str
    start: int
    end: int
    events: np.recarray

    def __len__(self):
        return len(self.events)

    def __iter__(self):
        return iter(self.events)


class _Wait(Enum):
    SUBSCRIPTION = "subscription"
    REPLY = "control"
    EVENTS = "events"


class Client:
    def __init__(self, data_endpoint=DATA_ENDPOINT, control_endpoint=CONTROL_ENDPOINT):
        if not all(endpoint.startswith("ipc://")
                   for endpoint in (data_endpoint, control_endpoint)):
            raise ValueError("Sensor endpoints must use ipc://")
        self.context = zmq.Context()
        self.data = socket(self.context, zmq.SUB)
        self.data.setsockopt(zmq.RCVHWM, 1)
        self.commands = socket(self.context, zmq.PUSH)
        self.reply_topic = b"reply/" + uuid.uuid4().hex.encode()
        self.data_endpoint = data_endpoint
        self.control_endpoint = control_endpoint
        self.pending_events = deque()
        self.previous = None
        self.dropped_events = 0

    def __enter__(self):
        try:
            self.data.subscribe(b"events")
            self.data.subscribe(b"error")
            self.data.subscribe(self.reply_topic)
            self.data.connect(self.data_endpoint)
            self.commands.connect(self.control_endpoint)
            self._wait(_Wait.SUBSCRIPTION, 3.0)
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.data.close()
        self.commands.close()
        self.context.term()

    def _receive(self, deadline):
        remaining = max(0.0, deadline - time.monotonic())
        if not self.data.poll(math.ceil(remaining * 1000)):
            return None, None
        parts = self.data.recv_multipart(copy=False)
        if len(parts) == 2:
            topic, payload = bytes(parts[0]), bytes(parts[1])
            value = json.loads(payload)
            if topic == b"error":
                raise RuntimeError(value["error"])
            return topic, value
        if len(parts) != 3:
            raise ValueError("Invalid Sensor message")
        topic = bytes(parts[0])
        if topic == b"error":
            raise RuntimeError(json.loads(bytes(parts[1]))["error"])
        if topic != b"events":
            return topic, json.loads(bytes(parts[1]))
        metadata = json.loads(bytes(parts[1]))
        events = np.frombuffer(parts[2], dtype=EVENT_DTYPE).view(np.recarray)
        batch = EventBatch(
            session=metadata["session"],
            start=metadata["start"],
            end=metadata["end"],
            events=events,
        )
        if self.previous is not None:
            if batch.session != self.previous.session:
                raise RuntimeError("[TS_ERROR_DATA:-8] subscribe: Stream session changed")
            # The SDK event ring overwrites unread events; the global index shows the gap.
            self.dropped_events += batch.start - self.previous.end
        self.previous = batch
        return topic, batch

    def _wait(self, state, timeout, request_id=None):
        deadline = time.monotonic() + timeout
        while True:
            topic, value = self._receive(deadline)
            if topic == b"events":
                if state == _Wait.EVENTS:
                    return value
                if len(self.pending_events) >= QUEUE_SIZE:
                    raise RuntimeError("[TS_ERROR_DATA:-8] subscribe: Client event queue is full")
                self.pending_events.append(value)
            elif topic == self.reply_topic:
                if state == _Wait.SUBSCRIPTION and value == {"ready": True}:
                    return
                if state == _Wait.REPLY and value.get("id") == request_id:
                    if "error" in value:
                        raise RuntimeError(value["error"])
                    return value["result"]
            if topic is None or time.monotonic() >= deadline:
                if state == _Wait.EVENTS:
                    return None
                raise TimeoutError(f"SDK {state.value} response timed out")

    def control(self, command, value=None):
        request_id = uuid.uuid4().hex
        send_json(self.commands, b"control", {
            "id": request_id, "reply": self.reply_topic.decode(),
            "command": int(Control(command)), "value": value,
        })
        return self._wait(_Wait.REPLY, 3.0, request_id)

    @contextmanager
    def streaming(self):
        """Enter the streaming state only after START succeeds; always finalize it."""
        self.control(Control.START)
        try:
            yield self
        finally:
            self.control(Control.STOP)

    def receive(self, timeout=2.0):
        """Return an event batch or None; timeout=0 drains without waiting."""
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("timeout must be finite and nonnegative")
        if self.pending_events:
            return self.pending_events.popleft()
        return self._wait(_Wait.EVENTS, timeout)
