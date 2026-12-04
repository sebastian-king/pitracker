"""Walk a known phone towards the house, with no Bluetooth hardware involved.

    python demo.py
"""
import logging

from pitracker.fingerprint import Advertisement, KnownDevices, fingerprint
from pitracker.greeter import Greeter, QuietHours
from pitracker.rssi import Calibration
from pitracker.scanner import walk_towards
from pitracker.tracker import Tracker

logging.basicConfig(level=logging.WARNING)

PHONE = "AC:DE:48:00:11:22"


class PrintSpeaker:
    def say(self, text):
        print(f"       >>> speaker: {text}")


class PrintLights:
    def set_scene(self, scene):
        print(f"       >>> lights:   scene {scene!r}")


known = KnownDevices()
known.register(fingerprint(Advertisement(PHONE, -60, is_public=True)), "Sebastian")

calibration = Calibration()
calibration.set(f"addr:{PHONE.lower()}", -54)

tracker = Tracker(
    known=known,
    calibration=calibration,
    greeter=Greeter(PrintSpeaker(), PrintLights(), quiet_hours=QuietHours(22, 7)),
)


def walk(label, adverts):
    print(f"\n{label}\n")
    for advert in adverts:
        reading = tracker.observe(advert)
        print(
            f"  raw {reading.raw_rssi:4d} dBm   smoothed {reading.smoothed_rssi:6.1f}"
            f"   about {reading.distance_m:5.1f} m   {reading.name or 'unknown device'}"
        )


walk("Coming home", walk_towards(PHONE, seed=11))
walk("Leaving again", walk_towards(PHONE, start_rssi=-45, end_rssi=-100, seed=12))

print("\nWhat the house decided:")
for event in tracker.events:
    print(f"  {event.name or event.key} is {event.presence.value}")
