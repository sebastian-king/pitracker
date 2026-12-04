"""Say hello and put the lights on.

Both effects sit behind small interfaces. A speaker and a light bridge are
the two things in this project that are least convenient to have in a test,
and the most annoying to get wrong: a bug here is the house shouting at
somebody at four in the morning.
"""
from __future__ import annotations

import datetime
import logging
import subprocess
from dataclasses import dataclass
from typing import Callable, List, Optional, Protocol

log = logging.getLogger(__name__)


class Speaker(Protocol):
    def say(self, text: str) -> None: ...


class Lights(Protocol):
    def set_scene(self, scene: str) -> None: ...


class EspeakSpeaker:
    """Text to speech through espeak-ng, which is already on most Pi images."""

    def __init__(self, voice: str = "en-gb", words_per_minute: int = 150):
        self.voice = voice
        self.words_per_minute = words_per_minute

    def say(self, text: str) -> None:
        subprocess.run(
            ["espeak-ng", "-v", self.voice, "-s", str(self.words_per_minute), text],
            check=False,
        )


class LoggingLights:
    """Stand-in for a real bridge, so the rest can be run without one."""

    def set_scene(self, scene: str) -> None:
        log.info("lights: %s", scene)


@dataclass
class QuietHours:
    """A window where the house stays silent.

    Lights still move, because a light coming on at 2am is helpful and a
    voice at 2am is not.
    """

    start_hour: int = 22
    end_hour: int = 7

    def covers(self, hour: int) -> bool:
        if self.start_hour == self.end_hour:
            return False
        if self.start_hour < self.end_hour:
            return self.start_hour <= hour < self.end_hour
        # The window runs over midnight.
        return hour >= self.start_hour or hour < self.end_hour


class Greeter:
    """Welcomes a known person home."""

    def __init__(
        self,
        speaker: Speaker,
        lights: Lights,
        scene: str = "welcome",
        quiet_hours: Optional[QuietHours] = None,
        clock: Callable[[], datetime.datetime] = datetime.datetime.now,
    ):
        self.speaker = speaker
        self.lights = lights
        self.scene = scene
        self.quiet_hours = quiet_hours
        self.clock = clock
        self.spoken: List[str] = []

    def welcome(self, name: Optional[str], hour: Optional[int] = None) -> bool:
        """Greet someone. Returns whether anything was said out loud.

        An unknown device still gets the lights, because somebody has walked
        in either way. It does not get a name read out, since the only name
        available for an unrecognised device would be a guess.

        hour defaults to now. It used to default to None, which meant quiet
        hours were skipped entirely for every real caller.
        """
        self.lights.set_scene(self.scene)
        if name is None:
            return False
        if hour is None:
            hour = self.clock().hour
        if self.quiet_hours and self.quiet_hours.covers(hour):
            log.info("quiet hours, not announcing %s", name)
            return False
        text = f"Welcome home, {name}"
        self.speaker.say(text)
        self.spoken.append(text)
        return True
