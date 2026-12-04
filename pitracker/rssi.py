"""Smooth and calibrate signal strength.

Raw RSSI off a BLE scanner is noisy enough that two readings a second apart
from a phone sitting still on a table can differ by 10 dBm. A hand over the
phone, or turning it over, moves it further than walking into the next room
does. Anything built straight on top of single readings will flap.

Two things happen here. Readings are smoothed over time, and they are
corrected per device, because two handsets at the same distance do not report
the same number.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, Optional

# Path loss exponent. 2.0 is free space. Indoors, through furniture and
# plasterboard, 2.5 to 4 is the usual range, and 2.5 is a reasonable start
# for one floor of a house.
DEFAULT_PATH_LOSS = 2.5

# What a typical phone reports at one metre. Only used when a device has not
# been calibrated, and it is a guess: see calibrate().
DEFAULT_RSSI_AT_ONE_METRE = -59


@dataclass
class Smoother:
    """Median filter, then an exponential average.

    The median kills the occasional wild outlier, which a plain exponential
    average would drag along for several readings. The average then takes the
    step out of what the median leaves.
    """

    window: int = 5
    alpha: float = 0.3
    _recent: Deque[float] = None  # type: ignore[assignment]
    _value: Optional[float] = None

    def __post_init__(self) -> None:
        if self.window < 1:
            raise ValueError("window must be at least 1")
        if not 0.0 < self.alpha <= 1.0:
            raise ValueError("alpha must be above 0 and at most 1")
        self._recent = deque(maxlen=self.window)

    def update(self, reading: float) -> float:
        self._recent.append(reading)
        ordered = sorted(self._recent)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            median = ordered[middle]
        else:
            median = (ordered[middle - 1] + ordered[middle]) / 2
        if self._value is None:
            self._value = median
        else:
            self._value = self.alpha * median + (1 - self.alpha) * self._value
        return self._value

    @property
    def value(self) -> Optional[float]:
        return self._value

    def reset(self) -> None:
        self._recent.clear()
        self._value = None


class Calibration:
    """What each device reads at one metre.

    A phone's transmit power is its own business and it varies by model, by
    case, and by which pocket it is in. Without a per-device figure, every
    distance estimate is wrong by a fixed amount that differs per person.
    """

    def __init__(self, default_at_one_metre: int = DEFAULT_RSSI_AT_ONE_METRE):
        self.default = default_at_one_metre
        self._measured: Dict[str, float] = {}

    def set(self, key: str, rssi_at_one_metre: float) -> None:
        self._measured[key] = rssi_at_one_metre

    def get(self, key: str) -> float:
        return self._measured.get(key, self.default)

    def is_calibrated(self, key: str) -> bool:
        return key in self._measured


def estimate_distance(
    rssi: float,
    rssi_at_one_metre: float = DEFAULT_RSSI_AT_ONE_METRE,
    path_loss: float = DEFAULT_PATH_LOSS,
) -> float:
    """Rough distance in metres from the log-distance path loss model.

    d = 10 ^ ((measured_at_1m - rssi) / (10 * n))

    Treat the number as a band, not a position. Indoors the model is wrong
    the moment a wall, a body or a filing cabinet is in the way, and it has
    no way of knowing any of those are there. It is good for telling "in this
    room" from "somewhere in the house", and poor for anything finer.
    """
    if path_loss <= 0:
        raise ValueError("path_loss must be positive")
    return 10 ** ((rssi_at_one_metre - rssi) / (10 * path_loss))
