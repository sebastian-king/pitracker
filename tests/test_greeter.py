import pytest

from pitracker.greeter import Greeter, QuietHours


class FakeSpeaker:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


class FakeLights:
    def __init__(self):
        self.scenes = []

    def set_scene(self, scene):
        self.scenes.append(scene)


class _At:
    """A clock stopped at one hour of the day."""

    def __init__(self, hour):
        self.hour = hour


@pytest.fixture
def parts():
    speaker, lights = FakeSpeaker(), FakeLights()
    return speaker, lights, Greeter(speaker, lights)


class TestWelcome:
    def test_a_known_person_is_named(self, parts):
        speaker, lights, greeter = parts
        assert greeter.welcome("Sebastian") is True
        assert speaker.said == ["Welcome home, Sebastian"]
        assert lights.scenes == ["welcome"]

    def test_an_unknown_device_gets_light_but_no_voice(self, parts):
        # Somebody walked in either way, so the lights go on. There is no
        # name to read out that would not be a guess.
        speaker, lights, greeter = parts
        assert greeter.welcome(None) is False
        assert speaker.said == []
        assert lights.scenes == ["welcome"]

    def test_the_scene_can_be_changed(self):
        speaker, lights = FakeSpeaker(), FakeLights()
        Greeter(speaker, lights, scene="evening").welcome("Sebastian")
        assert lights.scenes == ["evening"]


class TestQuietHours:
    @pytest.mark.parametrize("hour,quiet", [(22, True), (23, True), (2, True),
                                            (6, True), (7, False), (12, False),
                                            (21, False)])
    def test_overnight_window_wraps_past_midnight(self, hour, quiet):
        assert QuietHours(22, 7).covers(hour) is quiet

    @pytest.mark.parametrize("hour,quiet", [(9, True), (12, True), (17, False), (8, False)])
    def test_a_daytime_window_does_not_wrap(self, hour, quiet):
        assert QuietHours(9, 17).covers(hour) is quiet

    def test_an_empty_window_covers_nothing(self):
        assert not any(QuietHours(3, 3).covers(h) for h in range(24))

    def test_the_house_stays_silent_at_night_but_still_lights_up(self):
        speaker, lights = FakeSpeaker(), FakeLights()
        greeter = Greeter(speaker, lights, quiet_hours=QuietHours(22, 7))
        assert greeter.welcome("Sebastian", hour=3) is False
        assert speaker.said == []
        assert lights.scenes == ["welcome"]

    def test_daytime_still_speaks(self):
        speaker, lights = FakeSpeaker(), FakeLights()
        greeter = Greeter(speaker, lights, quiet_hours=QuietHours(22, 7))
        assert greeter.welcome("Sebastian", hour=14) is True
        assert speaker.said == ["Welcome home, Sebastian"]

    def test_the_hour_defaults_to_now_so_quiet_hours_still_apply(self):
        # The live caller passes no hour. This used to mean quiet hours were
        # skipped for every real greeting while the tests looked fine.
        speaker, lights = FakeSpeaker(), FakeLights()
        greeter = Greeter(speaker, lights, quiet_hours=QuietHours(22, 7),
                          clock=lambda: _At(3))
        assert greeter.welcome("Sebastian") is False
        assert speaker.said == []
        assert lights.scenes == ["welcome"]

    def test_the_hour_defaults_to_now_and_speaks_in_the_daytime(self):
        speaker, lights = FakeSpeaker(), FakeLights()
        greeter = Greeter(speaker, lights, quiet_hours=QuietHours(22, 7),
                          clock=lambda: _At(14))
        assert greeter.welcome("Sebastian") is True
        assert speaker.said == ["Welcome home, Sebastian"]
