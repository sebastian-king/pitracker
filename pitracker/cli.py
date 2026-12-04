"""Run the tracker on a Pi.

    python -m pitracker.cli --known "Sebastian=AC:DE:48:00:11:22"
    python -m pitracker.cli --replay capture.jsonl
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from typing import List, Tuple

from .fingerprint import Advertisement, KnownDevices, fingerprint
from .greeter import EspeakSpeaker, Greeter, LoggingLights, QuietHours
from .rssi import Calibration
from .scanner import ReplaySource, scan_forever
from .tracker import Tracker

log = logging.getLogger("pitracker")


class _SilentSpeaker:
    """Stands in for the speaker when --silent is passed."""

    def say(self, text: str) -> None:
        log.info("would say: %s", text)


def parse_known(pairs: List[str]) -> List[Tuple[str, str]]:
    out = []
    for pair in pairs:
        if "=" not in pair:
            raise argparse.ArgumentTypeError(
                f"--known wants Name=AA:BB:CC:DD:EE:FF, got {pair!r}"
            )
        name, address = pair.split("=", 1)
        out.append((name.strip(), address.strip()))
    return out


def build_tracker(args) -> Tracker:
    known = KnownDevices()
    for name, address in parse_known(args.known):
        # Only a public address can be named. A phone's random address is
        # gone in a quarter of an hour, so pairing a name to one is useless.
        known.register(
            fingerprint(Advertisement(address=address, rssi=0, is_public=True)), name
        )
        log.info("will greet %s on %s", name, address)

    calibration = Calibration()
    for pair in args.calibrate:
        address, value = pair.split("=", 1)
        calibration.set(f"addr:{address.strip().lower()}", float(value))

    speaker = _SilentSpeaker() if args.silent else EspeakSpeaker(voice=args.voice)
    greeter = Greeter(
        speaker,
        LoggingLights(),
        scene=args.scene,
        quiet_hours=QuietHours(args.quiet_from, args.quiet_until),
    )
    return Tracker(known=known, calibration=calibration, greeter=greeter)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--known", action="append", default=[],
                        metavar="NAME=ADDRESS", help="repeatable")
    parser.add_argument("--calibrate", action="append", default=[],
                        metavar="ADDRESS=RSSI_AT_1M", help="repeatable")
    parser.add_argument("--replay", help="a JSON Lines capture instead of a real scan")
    parser.add_argument("--adapter", help="hci0 and so on")
    parser.add_argument("--scene", default="welcome")
    parser.add_argument("--voice", default="en-gb")
    parser.add_argument("--silent", action="store_true", help="log instead of speaking")
    parser.add_argument("--quiet-from", type=int, default=22)
    parser.add_argument("--quiet-until", type=int, default=7)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    tracker = build_tracker(args)

    if args.replay:
        for advert in ReplaySource(args.replay):
            tracker.observe(advert)
        tracker.sweep()
        return 0

    try:
        asyncio.run(scan_forever(tracker.observe, adapter=args.adapter))
    except KeyboardInterrupt:
        log.info("stopping")
    return 0


if __name__ == "__main__":
    sys.exit(main())
