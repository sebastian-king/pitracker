"""Decide when someone has arrived and when they have left.

Two separate problems, and they fail in opposite directions.

Arriving is a threshold problem. Someone standing in the hall at the edge of
range will cross any single RSSI threshold back and forth, and each crossing
would be a greeting. So there are two thresholds with a gap between them.

Leaving is a timeout problem. BLE advertisements get missed all the time: the
radio is busy, the phone sleeps, someone stands between the Pi and the
pocket. A device unheard for a few seconds has almost certainly not
left the building, so departure waits for DEFAULT_AWAY_AFTER.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Optional


class Presence(Enum):
    AWAY = "away"
    HERE = "here"


# Signal has to beat this to count as arriving, and drop under the second
# one to count as going out of range. The gap between them is what stops a
# person loitering at the door being greeted repeatedly.
DEFAULT_ARRIVE_ABOVE = -70
DEFAULT_DEPART_BELOW = -85

# How long a device may go unheard before it is called gone.
DEFAULT_AWAY_AFTER = 45.0

# A greeting is for arriving home, not for walking past the hallway. Someone
# who steps out and comes back inside this window is not greeted again.
DEFAULT_REGREET_AFTER = 600.0

# Drop a device nobody has heard from in this long. Longer than any plausible
# address rotation, short enough that the dict cannot grow all day.
DEFAULT_FORGET_AFTER = 3600.0


@dataclass(frozen=True)
class Event:
    key: str
    presence: Presence
    name: Optional[str]
    rssi: float
    at: float

    @property
    def arrived(self) -> bool:
        return self.presence is Presence.HERE


@dataclass
class _Tracked:
    presence: Presence = Presence.AWAY
    last_seen: float = 0.0
    last_greeted: Optional[float] = None


class PresenceTracker:
    """Turns a stream of smoothed readings into arrive and depart events."""

    def __init__(
        self,
        arrive_above: int = DEFAULT_ARRIVE_ABOVE,
        depart_below: int = DEFAULT_DEPART_BELOW,
        away_after: float = DEFAULT_AWAY_AFTER,
        regreet_after: float = DEFAULT_REGREET_AFTER,
        forget_after: float = DEFAULT_FORGET_AFTER,
        clock: Callable[[], float] = time.monotonic,
    ):
        if depart_below >= arrive_above:
            raise ValueError(
                f"depart_below ({depart_below}) must be under arrive_above "
                f"({arrive_above}) to leave a gap between them"
            )
        self.arrive_above = arrive_above
        self.depart_below = depart_below
        self.away_after = away_after
        self.regreet_after = regreet_after
        self.forget_after = forget_after
        self.clock = clock
        self.forgotten: List[str] = []
        self._devices: Dict[str, _Tracked] = {}

    def observe(self, key: str, rssi: float, name: Optional[str] = None) -> Optional[Event]:
        """Feed one smoothed reading. Returns an Event only on a change."""
        now = self.clock()
        device = self._devices.setdefault(key, _Tracked())
        device.last_seen = now

        if device.presence is Presence.AWAY and rssi > self.arrive_above:
            device.presence = Presence.HERE
            return Event(key, Presence.HERE, name, rssi, now)

        if device.presence is Presence.HERE and rssi < self.depart_below:
            device.presence = Presence.AWAY
            return Event(key, Presence.AWAY, name, rssi, now)

        return None

    def sweep(self) -> List[Event]:
        """Mark anything that has gone quiet for too long as away.

        Called on a timer, because a device that has left stops producing
        readings and so cannot be noticed by observe() alone.

        Also drops devices nobody has heard from in a long while. Phones
        rotate their address every quarter of an hour, so without this a Pi
        near a street grows an entry per rotation per passing handset and
        never gives one back.
        """
        now = self.clock()
        gone = []
        for key, device in self._devices.items():
            if device.presence is Presence.HERE and now - device.last_seen > self.away_after:
                device.presence = Presence.AWAY
                gone.append(Event(key, Presence.AWAY, None, self.depart_below, now))
        self.forgotten = [
            key
            for key, device in self._devices.items()
            if device.presence is Presence.AWAY
            and now - device.last_seen > self.forget_after
        ]
        for key in self.forgotten:
            del self._devices[key]
        return gone

    def should_greet(self, event: Event) -> bool:
        """Whether an arrival is worth announcing out loud.

        Someone who nipped out to the bin two minutes ago does not need
        welcoming home again. Asking does not change anything, so this can
        be called twice and give the same answer both times. Call
        mark_greeted once the greeting has actually happened.
        """
        if not event.arrived:
            return False
        device = self._devices.get(event.key)
        if device is None:
            return False
        if device.last_greeted is None:
            return True
        return event.at - device.last_greeted >= self.regreet_after

    def mark_greeted(self, event: Event) -> None:
        """Record that this arrival was announced."""
        device = self._devices.get(event.key)
        if device is not None:
            device.last_greeted = event.at

    def claim_greeting(self, event: Event) -> bool:
        """should_greet and mark_greeted together, for the usual caller."""
        if not self.should_greet(event):
            return False
        self.mark_greeted(event)
        return True

    def presence_of(self, key: str) -> Presence:
        device = self._devices.get(key)
        return device.presence if device else Presence.AWAY

    def here(self) -> List[str]:
        return sorted(k for k, d in self._devices.items() if d.presence is Presence.HERE)
