"""Join the pieces: advertisement in, greeting and websocket message out."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional

from .fingerprint import Advertisement, Fingerprint, KnownDevices, fingerprint
from .greeter import Greeter
from .presence import Event, PresenceTracker
from .rssi import Calibration, Smoother, estimate_distance

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reading:
    """What the tracker knows about one device right now."""

    key: str
    name: Optional[str]
    raw_rssi: int
    smoothed_rssi: float
    distance_m: float
    calibrated: bool
    stable_identity: bool

    def as_message(self) -> str:
        return json.dumps(
            {
                "key": "reading",
                "values": {
                    "device": self.key,
                    "name": self.name,
                    "rssi": round(self.smoothed_rssi, 1),
                    "distance_m": round(self.distance_m, 2),
                    "calibrated": self.calibrated,
                    "stable_identity": self.stable_identity,
                },
            }
        )


class Tracker:
    """One Pi's view of the devices around it."""

    def __init__(
        self,
        known: Optional[KnownDevices] = None,
        presence: Optional[PresenceTracker] = None,
        calibration: Optional[Calibration] = None,
        greeter: Optional[Greeter] = None,
        publish: Optional[Callable[[str], None]] = None,
        smoother_factory: Callable[[], Smoother] = Smoother,
    ):
        self.known = known or KnownDevices()
        self.presence = presence or PresenceTracker()
        self.calibration = calibration or Calibration()
        self.greeter = greeter
        self.publish = publish
        self._smoother_factory = smoother_factory
        self._smoothers: Dict[str, Smoother] = {}
        self.events: List[Event] = []

    def observe(self, advert: Advertisement) -> Reading:
        fp = fingerprint(advert)
        smoother = self._smoothers.setdefault(fp.key, self._smoother_factory())
        smoothed = smoother.update(advert.rssi)

        reference = self.calibration.get(fp.key)
        reading = Reading(
            key=fp.key,
            name=self.known.name_for(fp),
            raw_rssi=advert.rssi,
            smoothed_rssi=smoothed,
            distance_m=estimate_distance(smoothed, reference),
            calibrated=self.calibration.is_calibrated(fp.key),
            stable_identity=fp.stable,
        )

        event = self.presence.observe(fp.key, smoothed, name=reading.name)
        if event is not None:
            self.events.append(event)
            self._on_event(event)

        if self.publish is not None:
            self.publish(reading.as_message())
        return reading

    def _on_event(self, event: Event) -> None:
        log.info("%s is %s", event.name or event.key, event.presence.value)
        if self.greeter is None:
            return
        if event.arrived and self.presence.should_greet(event):
            self.greeter.welcome(event.name)

    def sweep(self) -> List[Event]:
        gone = self.presence.sweep()
        for event in gone:
            self.events.append(event)
            log.info("%s went quiet and is now away", event.key)
        return gone

    def run(self, adverts: Iterable[Advertisement]) -> List[Reading]:
        return [self.observe(a) for a in adverts]
