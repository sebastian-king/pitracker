import json

import pytest

from pitracker.fingerprint import Advertisement, KnownDevices, fingerprint
from pitracker.greeter import Greeter
from pitracker.presence import PresenceTracker
from pitracker.rssi import Calibration
from pitracker.tracker import Tracker
from test_greeter import FakeLights, FakeSpeaker
from test_presence import FakeClock

PUBLIC = "AC:DE:48:00:11:22"
RESOLVABLE = "7F:11:22:33:44:55"


def advert(rssi, address=PUBLIC, is_public=True, **kw):
    return Advertisement(address=address, rssi=rssi, is_public=is_public, **kw)


@pytest.fixture
def clock():
    return FakeClock()


def build(clock, **kw):
    sent = []
    speaker, lights = FakeSpeaker(), FakeLights()
    tracker = Tracker(
        presence=PresenceTracker(clock=clock),
        greeter=Greeter(speaker, lights),
        publish=sent.append,
        **kw,
    )
    return tracker, sent, speaker, lights


class TestReadings:
    def test_a_reading_carries_identity_and_distance(self, clock):
        tracker, sent, _, _ = build(clock)
        reading = tracker.observe(advert(-60))
        assert reading.key == "addr:ac:de:48:00:11:22"
        assert reading.stable_identity
        assert reading.distance_m > 0

    def test_a_published_message_is_valid_json(self, clock):
        tracker, sent, _, _ = build(clock)
        tracker.observe(advert(-60))
        assert json.loads(sent[0])["values"]["device"].startswith("addr:")

    def test_an_uncalibrated_device_says_so(self, clock):
        tracker, sent, _, _ = build(clock)
        assert tracker.observe(advert(-60)).calibrated is False

    def test_calibration_is_used_and_flagged(self, clock):
        cal = Calibration()
        cal.set("addr:ac:de:48:00:11:22", -52)
        tracker, _, _, _ = build(clock, calibration=cal)
        reading = tracker.observe(advert(-60))
        assert reading.calibrated is True

    def test_a_rotating_address_is_marked_unstable(self, clock):
        tracker, _, _, _ = build(clock)
        reading = tracker.observe(
            advert(-60, address=RESOLVABLE, is_public=False, manufacturer_ids=(76,))
        )
        assert reading.stable_identity is False

    def test_smoothing_is_per_device(self, clock):
        tracker, _, _, _ = build(clock)
        tracker.observe(advert(-40))
        other = tracker.observe(advert(-90, address="C0:11:22:33:44:55", is_public=False))
        assert other.smoothed_rssi == -90


class TestGreeting:
    def test_a_known_person_walking_in_is_greeted_by_name(self, clock):
        known = KnownDevices()
        known.register(fingerprint(advert(-60)), "Sebastian")
        tracker, _, speaker, lights = build(clock, known=known)
        tracker.observe(advert(-50))
        assert speaker.said == ["Welcome home, Sebastian"]
        assert lights.scenes == ["welcome"]

    def test_an_unknown_device_lights_up_without_a_name(self, clock):
        tracker, _, speaker, lights = build(clock)
        tracker.observe(advert(-50))
        assert speaker.said == []
        assert lights.scenes == ["welcome"]

    def test_staying_in_the_room_does_not_greet_repeatedly(self, clock):
        known = KnownDevices()
        known.register(fingerprint(advert(-60)), "Sebastian")
        tracker, _, speaker, _ = build(clock, known=known)
        for _ in range(30):
            tracker.observe(advert(-50))
        assert len(speaker.said) == 1

    def test_someone_far_away_is_not_greeted(self, clock):
        known = KnownDevices()
        known.register(fingerprint(advert(-60)), "Sebastian")
        tracker, _, speaker, _ = build(clock, known=known)
        tracker.observe(advert(-95))
        assert speaker.said == []


class TestSweep:
    def test_a_device_that_goes_quiet_is_marked_away(self, clock):
        tracker, _, _, _ = build(clock)
        tracker.observe(advert(-50))
        clock.advance(120)
        assert [e.key for e in tracker.sweep()] == ["addr:ac:de:48:00:11:22"]

    def test_nothing_is_reported_while_the_device_is_still_heard(self, clock):
        tracker, _, _, _ = build(clock)
        tracker.observe(advert(-50))
        clock.advance(5)
        assert tracker.sweep() == []
