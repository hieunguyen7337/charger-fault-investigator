"""Station side of the websocket link.

Each station has its own connection and one request outstanding, as OCPP requires. Row ids are fixed from the
arrival order before anything is sent, so how the six connections interleave changes nothing in the database.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta

import websockets
from ocpp.messages import Call, CallResult, unpack

from cfi.sim.world import Outgoing

# Requests whose answer carries a decision; the central system keeps those answers.
KEPT_ANSWERS = ("BootNotification", "Authorize")


@dataclass
class InFlight:
    """Simulated times and database row of one station's current request."""

    row: int
    sent: datetime
    received: datetime
    replied: datetime


async def _station(url: str, station: str, queue: list[tuple[Outgoing, int]],
                   in_flight: dict[str, InFlight]) -> None:
    async with websockets.connect(f"{url}/{station}", subprotocols=["ocpp2.0.1"], compression=None,
                                  max_size=None) as link:
        for item, row in queue:
            in_flight[station] = InFlight(row, item.sent, item.received,
                                          item.received + timedelta(seconds=item.delay_s))
            action, payload = item.request
            # The central system validates against the schema; doing it on both ends only costs time.
            await link.send(Call(str(row), action, payload).to_json())
            reply = unpack(await asyncio.wait_for(link.recv(), 30))
            if not isinstance(reply, CallResult) or reply.unique_id != str(row):
                raise RuntimeError(f"central system rejected message {row} ({action}): {reply}")


async def replay(url: str, items: list[Outgoing], in_flight: dict[str, InFlight]) -> None:
    queues: dict[str, list[tuple[Outgoing, int]]] = {}
    row = 1
    for item in items:
        queues.setdefault(item.station, []).append((item, row))
        row += 2 if item.request[0] in KEPT_ANSWERS else 1
    async with asyncio.TaskGroup() as group:
        for station, queue in sorted(queues.items()):
            group.create_task(_station(url, station, queue, in_flight))
