"""Where advertisements come from.

Two sources. A real BLE adapter through bleak, and a replay of recorded or
synthetic adverts so everything downstream can be run and tested on a machine
with no Bluetooth at all.
"""
from __future__ import annotations

import json
import logging
import random
from typing import Callable, Iterator, List, Optional

from .fingerprint import Advertisement

log = logging.getLogger(__name__)

# A BLE radio reports roughly this range. BlueZ also uses -127 to mean "no
# RSSI available", so anything outside the range is a missing reading rather
# than a strong one.
RSSI_FLOOR = -100
RSSI_CEILING = -30


def _manufacturer_ids(advertisement_data) -> tuple:
    data = getattr(advertisement_data, "manufacturer_data", None) or {}
    return tuple(sorted(data.keys()))


def _service_uuids(advertisement_data) -> tuple:
    return tuple(getattr(advertisement_data, "service_uuids", ()) or ())


def address_is_public(device) -> bool:
    """Ask BlueZ whether this address is public or random.

    BlueZ exposes org.bluez.Device1.AddressType, which bleak passes through
    in device.details. Without it there is no way to tell a public address
    from a static random one, and guessing wrong in the permissive direction
    would let a name be pinned to an address that rotates in a quarter of an
    hour. So an unknown type is treated as random.
    """
    details = getattr(device, "details", None)
    props = {}
    if isinstance(details, dict):
        props = details.get("props") or details
    if isinstance(props, dict):
        kind = props.get("AddressType")
        if isinstance(kind, str):
            return kind.lower() == "public"
    return False


def from_bleak(device, advertisement_data) -> Optional[Advertisement]:
    """Convert one bleak callback into our own type.

    Returns None when the radio gave no usable signal strength, rather than
    letting a missing reading through as 0 dBm, which would look like the
    strongest possible signal and fire an instant arrival.
    """
    rssi = getattr(advertisement_data, "rssi", None)
    if rssi is None:
        rssi = getattr(device, "rssi", None)
    if rssi is None:
        return None
    rssi = int(rssi)
    if not RSSI_FLOOR <= rssi <= RSSI_CEILING:
        log.debug("ignoring advert with out-of-range rssi %d", rssi)
        return None

    return Advertisement(
        address=getattr(device, "address", "") or "",
        rssi=rssi,
        is_public=address_is_public(device),
        name=getattr(advertisement_data, "local_name", None) or getattr(device, "name", None),
        tx_power=getattr(advertisement_data, "tx_power", None),
        service_uuids=_service_uuids(advertisement_data),
        manufacturer_ids=_manufacturer_ids(advertisement_data),
    )


async def scan_forever(
    callback,
    adapter: Optional[str] = None,
    on_tick: Optional[Callable[[], None]] = None,
    tick_seconds: float = 1.0,
):
    """Run a bleak scanner and hand each advertisement to callback.

    on_tick runs once a second. Departure is noticed by a device going quiet,
    which by definition produces no advertisement, so without a timer nothing
    would ever mark anybody away.
    """
    import asyncio

    from bleak import BleakScanner

    def on_advert(device, advertisement_data):
        advert = from_bleak(device, advertisement_data)
        if advert is not None:
            callback(advert)

    kwargs = {"adapter": adapter} if adapter else {}
    async with BleakScanner(detection_callback=on_advert, **kwargs):
        while True:
            await asyncio.sleep(tick_seconds)
            if on_tick is not None:
                on_tick()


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
