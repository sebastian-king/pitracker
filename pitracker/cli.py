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

from .fingerprint import Advertisement, KnownDevices, address_kind, fingerprint
from .greeter import EspeakSpeaker, Greeter, LoggingLights, QuietHours
from .rssi import Calibration
from .scanner import ReplaySource, scan_forever
from .tracker import Tracker

log = logging.getLogger("pitracker")


class ConfigError(Exception):
    """A command line that cannot be acted on."""


def parser_error(message: str):
    raise ConfigError(message)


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
        # An address on its own does not say whether it is public or
        # random: the subtype bits only mean anything once you already know
        # it is random, and a public address can carry any bit pattern. So a
        # typed address is taken as public, which is the case worth naming,
        # and the bits are used only to warn when it looks like one of the
        # kinds that rotate.
        kind = address_kind(address, is_public=False)
        if kind in ("resolvable", "non-resolvable"):
            log.warning(
                "%s looks like a %s random address. Those rotate every few "
                "minutes, so %s will stop being recognised. Use the device's "
                "public or static random address instead.",
                address, kind, name,
            )
        known.register(
            fingerprint(Advertisement(address=address, rssi=0, is_public=True)), name
        )
        log.info("will greet %s on %s", name, address)

    calibration = Calibration()
    for pair in args.calibrate:
        if "=" not in pair:
            parser_error(f"--calibrate wants ADDRESS=RSSI_AT_1M, got {pair!r}")
        address, value = pair.split("=", 1)
        try:
            reading = float(value)
        except ValueError:
            parser_error(f"--calibrate needs a number, got {value!r}")
        calibration.set(f"addr:{address.strip().lower()}", reading)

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
    parser.add_argument("--quiet-from", type=int, default=22, choices=range(24))
    parser.add_argument("--quiet-until", type=int, default=7, choices=range(24))
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        tracker = build_tracker(args)
    except ConfigError as exc:
        parser.error(str(exc))

    if args.replay:
        for advert in ReplaySource(args.replay):
            tracker.observe(advert)
        tracker.sweep()
        return 0

    try:
        # on_tick drives sweep(). Departure is noticed by silence, which
        # produces no advertisement, so without a timer nobody is ever
        # marked away on a live scan.
        asyncio.run(
            scan_forever(tracker.observe, adapter=args.adapter, on_tick=tracker.sweep)
        )
    except KeyboardInterrupt:
        log.info("stopping")
    return 0


if __name__ == "__main__":
    sys.exit(main())
