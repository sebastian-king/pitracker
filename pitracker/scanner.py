"""Where advertisements come from.

Two sources. A real BLE adapter through bleak, and a replay of recorded or
synthetic adverts so everything downstream can be run and tested on a machine
with no Bluetooth at all.
"""
from __future__ import annotations

import json
import logging
import random
from typing import Iterable, Iterator, List, Optional

from .fingerprint import Advertisement

log = logging.getLogger(__name__)

# A BLE radio reports roughly this range. Anything outside it is not a
# reading, it is a bug in whatever produced the number.
RSSI_FLOOR = -100
RSSI_CEILING = -30


def _manufacturer_ids(advertisement_data) -> tuple:
    data = getattr(advertisement_data, "manufacturer_data", None) or {}
    return tuple(sorted(data.keys()))


def _service_uuids(advertisement_data) -> tuple:
    return tuple(getattr(advertisement_data, "service_uuids", ()) or ())


def from_bleak(device, advertisement_data) -> Advertisement:
    """Convert one bleak callback into our own type.

    bleak does not tell us whether an address is public or random, and on
    macOS it hands back an opaque UUID rather than an address at all. Linux
    is the target here, where BlueZ gives a real address, and anything that
    does not look public is treated as random. Guessing wrong is safe in one
    direction only, so the guess is the cautious one.
    """
    address = getattr(device, "address", "") or ""
    return Advertisement(
        address=address,
        rssi=int(getattr(advertisement_data, "rssi", getattr(device, "rssi", 0)) or 0),
        is_public=False,
        name=getattr(advertisement_data, "local_name", None) or getattr(device, "name", None),
        tx_power=getattr(advertisement_data, "tx_power", None),
        service_uuids=_service_uuids(advertisement_data),
        manufacturer_ids=_manufacturer_ids(advertisement_data),
    )


async def scan_forever(callback, adapter: Optional[str] = None):
    """Run a bleak scanner and hand each advertisement to callback."""
    from bleak import BleakScanner

    def on_advert(device, advertisement_data):
        callback(from_bleak(device, advertisement_data))

    kwargs = {"adapter": adapter} if adapter else {}
    async with BleakScanner(detection_callback=on_advert, **kwargs):
        import asyncio

        while True:
            await asyncio.sleep(1.0)


class ReplaySource:
    """Advertisements from a JSON Lines file, for tests and demos."""

    def __init__(self, path: str):
        self.path = path

    def __iter__(self) -> Iterator[Advertisement]:
        with open(self.path, encoding="utf8") as handle:
            for number, line in enumerate(handle, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    log.warning("%s line %d is not JSON, skipped", self.path, number)
                    continue
                yield Advertisement(
                    address=record["address"],
                    rssi=int(record["rssi"]),
                    is_public=bool(record.get("is_public", False)),
                    name=record.get("name"),
                    tx_power=record.get("tx_power"),
                    service_uuids=tuple(record.get("service_uuids", ())),
                    manufacturer_ids=tuple(record.get("manufacturer_ids", ())),
                )


def walk_towards(
    address: str,
    is_public: bool = True,
    start_rssi: int = -95,
    end_rssi: int = -45,
    steps: int = 30,
    jitter: int = 4,
    seed: Optional[int] = None,
) -> List[Advertisement]:
    """Synthetic adverts for somebody walking in, with realistic noise."""
    rng = random.Random(seed)
    out = []
    for step in range(steps):
        ideal = start_rssi + (end_rssi - start_rssi) * step / max(steps - 1, 1)
        noisy = int(ideal + rng.randint(-jitter, jitter))
        # Keep it inside what a radio can actually report, so the synthetic
        # data cannot be stronger or weaker than anything real.
        out.append(
            Advertisement(
                address=address,
                rssi=max(RSSI_FLOOR, min(RSSI_CEILING, noisy)),
                is_public=is_public,
            )
        )
    return out
