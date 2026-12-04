import pytest

from pitracker.presence import (
    DEFAULT_ARRIVE_ABOVE,
    DEFAULT_DEPART_BELOW,
    Presence,
    PresenceTracker,
)

NEAR = DEFAULT_ARRIVE_ABOVE + 10   # comfortably inside
FAR = DEFAULT_DEPART_BELOW - 10    # comfortably outside
EDGE = (DEFAULT_ARRIVE_ABOVE + DEFAULT_DEPART_BELOW) // 2  # in the gap


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def tracker(clock):
    return PresenceTracker(clock=clock)


class TestArrival:
    def test_a_strong_signal_is_an_arrival(self, tracker):
        event = tracker.observe("phone", NEAR, name="Sebastian")
        assert event is not None and event.arrived
        assert event.name == "Sebastian"

    def test_arrival_is_reported_once_not_every_reading(self, tracker):
        tracker.observe("phone", NEAR)
        assert [tracker.observe("phone", NEAR) for _ in range(20)].count(None) == 20

    def test_a_weak_signal_is_not_an_arrival(self, tracker):
        assert tracker.observe("phone", FAR) is None
        assert tracker.presence_of("phone") is Presence.AWAY


class TestHysteresis:
    def test_loitering_in_the_gap_does_not_flap(self, tracker):
        # Standing in the hall at the edge of range used to cross a single
        # threshold back and forth, and each crossing was a greeting.
        tracker.observe("phone", NEAR)
        assert [tracker.observe("phone", EDGE) for _ in range(30)].count(None) == 30
        assert tracker.presence_of("phone") is Presence.HERE

    def test_the_gap_also_holds_someone_outside_outside(self, tracker):
        assert [tracker.observe("phone", EDGE) for _ in range(30)].count(None) == 30
        assert tracker.presence_of("phone") is Presence.AWAY

    def test_dropping_right_out_of_range_is_a_departure(self, tracker):
        tracker.observe("phone", NEAR)
        event = tracker.observe("phone", FAR)
        assert event is not None and not event.arrived

    def test_overlapping_thresholds_are_rejected(self):
        with pytest.raises(ValueError, match="gap between them"):
            PresenceTracker(arrive_above=-80, depart_below=-70)


class TestTimeout:
    def test_going_quiet_briefly_is_not_leaving(self, tracker, clock):
        # Missed advertisements are normal: the radio is busy or the phone
        # is asleep.
        tracker.observe("phone", NEAR)
        clock.advance(5)
        assert tracker.sweep() == []
        assert tracker.presence_of("phone") is Presence.HERE

    def test_going_quiet_for_long_enough_is_leaving(self, tracker, clock):
        tracker.observe("phone", NEAR)
        clock.advance(60)
        gone = tracker.sweep()
        assert [e.key for e in gone] == ["phone"]
        assert tracker.presence_of("phone") is Presence.AWAY

    def test_a_device_already_away_is_not_reported_again(self, tracker, clock):
        tracker.observe("phone", NEAR)
        clock.advance(60)
        tracker.sweep()
        clock.advance(60)
        assert tracker.sweep() == []

    def test_being_heard_again_resets_the_timeout(self, tracker, clock):
        tracker.observe("phone", NEAR)
        clock.advance(40)
        tracker.observe("phone", NEAR)
        clock.advance(40)
        assert tracker.sweep() == []


class TestGreetingPolicy:
    def test_a_first_arrival_is_greeted(self, tracker):
        assert tracker.claim_greeting(tracker.observe("phone", NEAR))

    def test_asking_twice_gives_the_same_answer(self, tracker):
        # should_greet is a question, not a claim: it must not consume the
        # greeting, or a caller that checks before acting loses it.
        event = tracker.observe("phone", NEAR)
        assert tracker.should_greet(event)
        assert tracker.should_greet(event)

    def test_a_departure_is_never_greeted(self, tracker):
        tracker.observe("phone", NEAR)
        assert not tracker.claim_greeting(tracker.observe("phone", FAR))

    def test_nipping_out_and_back_does_not_greet_twice(self, tracker, clock):
        tracker.claim_greeting(tracker.observe("phone", NEAR))
        tracker.observe("phone", FAR)
        clock.advance(120)
        assert not tracker.claim_greeting(tracker.observe("phone", NEAR))

    def test_coming_home_much_later_is_greeted_again(self, tracker, clock):
        tracker.claim_greeting(tracker.observe("phone", NEAR))
        tracker.observe("phone", FAR)
        clock.advance(3600)
        assert tracker.claim_greeting(tracker.observe("phone", NEAR))


class TestMultipleDevices:
    def test_devices_are_tracked_apart(self, tracker):
        tracker.observe("a", NEAR)
        tracker.observe("b", FAR)
        assert tracker.here() == ["a"]

    def test_here_lists_everyone_in(self, tracker):
        for key in ("c", "a", "b"):
            tracker.observe(key, NEAR)
        assert tracker.here() == ["a", "b", "c"]
