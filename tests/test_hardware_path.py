"""The path a real adapter takes, end to end.

Every other end-to-end test builds its own Advertisement with
is_public=True. The scanner never produced that value, so a named device
could not be recognised on a Pi while all 102 tests passed. These drive
from_bleak output through the tracker instead.
"""
import pytest

from pitracker.fingerprint import Advertisement, KnownDevices, fingerprint
from pitracker.greeter import Greeter
from pitracker.presence import PresenceTracker
from pitracker.scanner import RSSI_CEILING, RSSI_FLOOR, from_bleak
from pitracker.tracker import Tracker
from test_greeter import FakeLights, FakeSpeaker
from test_presence import FakeClock

PUBLIC = "AC:DE:48:00:11:22"
STATIC = "C0:11:22:33:44:55"
RESOLVABLE = "7F:11:22:33:44:55"


class Device:
    def __init__(self, address, address_type=None, name=None):
        self.address = address
        self.name = name
        self.details = {"props": {}} if address_type is None else {
            "props": {"AddressType": address_type}
        }


class Advert:
    def __init__(self, rssi=-60, local_name=None, tx_power=None,
                 service_uuids=None, manufacturer_data=None):
        self.rssi = rssi
        self.local_name = local_name
        self.tx_power = tx_power
        self.service_uuids = service_uuids
        self.manufacturer_data = manufacturer_data


def build(clock, known=None):
    speaker, lights = FakeSpeaker(), FakeLights()
    tracker = Tracker(
        known=known or KnownDevices(),
        presence=PresenceTracker(clock=clock),
        greeter=Greeter(speaker, lights, clock=lambda: _Noon()),
    )
    return tracker, speaker, lights


class _Noon:
    hour = 12


@pytest.fixture
def clock():
    return FakeClock()


class TestAddressType:
    def test_a_public_address_is_read_from_bluez(self):
        advert = from_bleak(Device(PUBLIC, "public"), Advert())
        assert advert.is_public is True

    def test_a_random_address_is_read_from_bluez(self):
        advert = from_bleak(Device(STATIC, "random"), Advert())
        assert advert.is_public is False

    def test_a_missing_property_is_treated_as_random(self):
        # The cautious direction: a name must not be pinned to an address
        # that might rotate.
        assert from_bleak(Device(PUBLIC), Advert()).is_public is False


class TestNamedDeviceIsRecognised:
    def test_a_public_device_registered_by_address_is_greeted(self, clock):
        # This is the case that was broken: the CLI registered addr:<addr>
        # and the scanner produced soft:<hash>, so they never met.
        known = KnownDevices()
        known.register(
            fingerprint(Advertisement(PUBLIC, 0, is_public=True)), "Sebastian"
        )
        tracker, speaker, _ = build(clock, known)
        for _ in range(8):
            tracker.observe(from_bleak(Device(PUBLIC, "public"), Advert(rssi=-50)))
        assert speaker.said == ["Welcome home, Sebastian"]

    def test_a_static_random_device_is_also_recognised(self, clock):
        # BlueZ calls it random, but the subtype bits say static, so it is
        # still a stable identity and keys the same way.
        known = KnownDevices()
        known.register(
            fingerprint(Advertisement(STATIC, 0, is_public=True)), "Sebastian"
        )
        tracker, speaker, _ = build(clock, known)
        for _ in range(8):
            tracker.observe(from_bleak(Device(STATIC, "random"), Advert(rssi=-50)))
        assert speaker.said == ["Welcome home, Sebastian"]

    def test_a_rotating_address_gets_lights_but_no_name(self, clock):
        tracker, speaker, lights = build(clock)
        for _ in range(8):
            tracker.observe(
                from_bleak(Device(RESOLVABLE, "random"), Advert(rssi=-50))
            )
        assert speaker.said == []
        assert lights.scenes == ["welcome"]


class TestMissingSignal:
    def test_bluez_rssi_unavailable_is_dropped(self):
        # BlueZ reports -127 when it has no RSSI. Letting that through as a
        # reading, or as 0 via a falsy default, looks like the strongest
        # possible signal and fires an instant arrival.
        assert from_bleak(Device(PUBLIC, "public"), Advert(rssi=-127)) is None

    def test_an_absent_rssi_is_dropped_not_read_as_zero(self):
        assert from_bleak(Device(PUBLIC, "public"), Advert(rssi=None)) is None

    @pytest.mark.parametrize("rssi", [RSSI_FLOOR - 1, RSSI_CEILING + 1, 0, 20])
    def test_out_of_range_readings_are_dropped(self, rssi):
        assert from_bleak(Device(PUBLIC, "public"), Advert(rssi=rssi)) is None

    @pytest.mark.parametrize("rssi", [RSSI_FLOOR, -60, RSSI_CEILING])
    def test_in_range_readings_are_kept(self, rssi):
        assert from_bleak(Device(PUBLIC, "public"), Advert(rssi=rssi)).rssi == rssi


class TestForgetting:
    def test_a_long_gone_device_is_dropped_from_memory(self, clock):
        # A phone mints a new ephemeral key every address rotation. Without
        # pruning, a Pi near a street grows an entry per rotation forever.
        tracker, _, _ = build(clock)
        tracker.observe(from_bleak(Device(PUBLIC, "public"), Advert(rssi=-50)))
        clock.advance(7200)
        tracker.sweep()
        assert tracker.presence.presence_of("addr:ac:de:48:00:11:22").value == "away"
        assert tracker._smoothers == {}

    def test_the_event_log_is_bounded(self, clock):
        tracker, _, _ = build(clock)
        tracker.events.extend(range(10_000))
        assert len(tracker.events) <= 500
