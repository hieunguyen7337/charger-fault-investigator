"""Websocket central system. Appends each message to `messages` after checking it against its OCPP schema.

The check is not complete: each list in a message is checked by its first item only, because items are built alike
and checking them all is slow. One test (tests/test_csms_store.py) checks every message of a whole case in full.
"""

import logging
import sqlite3
from contextlib import asynccontextmanager
from functools import cache
from typing import Any, AsyncIterator

import websockets
from jsonschema import Draft4Validator
from ocpp.messages import Call, MessageType, get_validator, unpack
from ocpp.v201 import ChargePoint

from cfi.sim.messages import iso
from cfi.sim.transport import KEPT_ANSWERS, InFlight

LOG = logging.getLogger(__name__)


def one_per_list(value: Any) -> Any:
    """The payload with each list cut to its first item. Items are built alike, and checking them all is slow."""
    if isinstance(value, dict):
        return {k: one_per_list(v) for k, v in value.items()}
    if isinstance(value, list):
        return [one_per_list(v) for v in value[:1]]
    return value


@cache
def validator(message_type: int, action: str) -> Draft4Validator:
    """The ocpp package's validator for this message, with `$ref`s resolved once instead of on every check."""
    schema = get_validator(message_type, action, "2.0.1").schema
    definitions = schema.get("definitions", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(definitions[node["$ref"].rsplit("/", 1)[-1]])
            return {k: inline(v) for k, v in node.items() if k != "definitions"}
        if isinstance(node, list):
            return [inline(v) for v in node]
        return node

    return Draft4Validator(inline(schema))


class CentralSystem(ChargePoint):
    def __init__(self, station: str, ws: Any, db: sqlite3.Connection,
                 in_flight: dict[str, InFlight]) -> None:
        super().__init__(station, ws)
        self.db = db
        self.in_flight = in_flight

    def _append(self, row: int, ts: str, received: str, direction: str, action: str, payload: str) -> None:
        self.db.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?)",
                        (row, self.id, ts, received, direction, action, payload))

    async def route_message(self, raw_msg: str) -> None:
        msg = unpack(raw_msg)
        if not isinstance(msg, Call):
            return
        validator(MessageType.Call, msg.action).validate(one_per_list(msg.payload))
        now = self.in_flight[self.id]
        sent = msg.payload.get("timestamp") or msg.payload.get("generatedAt") or iso(now.sent)
        # The payload is stored byte for byte as it arrived.
        body = raw_msg[raw_msg.index("{"):raw_msg.rindex("}") + 1]
        self._append(now.row, sent, iso(now.received), "in", msg.action, body)
        reply = self._reply(msg.action, now)
        response = msg.create_call_result(reply).to_json()
        # Empty acknowledgements are not worth keeping; answers that carry a decision are.
        if msg.action in KEPT_ANSWERS:
            validator(MessageType.CallResult, msg.action).validate(reply)
            at = iso(now.replied)
            self._append(now.row + 1, at, at, "out", msg.action, response[response.index("{"):response.rindex("}") + 1])
        await self._send(response)

    def _reply(self, action: str, now: InFlight) -> dict[str, Any]:
        if action == "BootNotification":
            return {"currentTime": iso(now.received), "interval": 900, "status": "Accepted"}
        if action == "Authorize":
            return {"idTokenInfo": {"status": "Accepted"}}
        if action == "Heartbeat":
            return {"currentTime": iso(now.received)}
        return {}


@asynccontextmanager
async def serving(db: sqlite3.Connection, in_flight: dict[str, InFlight]) -> AsyncIterator[str]:
    """Run the central system on an OS-chosen local port; yields its URL."""

    async def handle(ws: Any) -> None:
        station = ws.request.path.rstrip("/").rsplit("/", 1)[-1]
        try:
            await CentralSystem(station, ws, db, in_flight).start()
        except websockets.ConnectionClosed:
            pass
        except Exception:
            LOG.exception("central system failed for %s", station)
            await ws.close(1011)

    async with websockets.serve(handle, "127.0.0.1", 0, subprotocols=["ocpp2.0.1"], compression=None,
                                max_size=None) as server:
        yield f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
