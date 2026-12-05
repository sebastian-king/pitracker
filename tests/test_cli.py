import json

import pytest

from pitracker.cli import build_tracker, main, parse_known
from pitracker.greeter import EspeakSpeaker


class Args:
    known = []
    calibrate = []
    silent = True
    voice = "en-gb"
    scene = "welcome"
    quiet_from = 22
    quiet_until = 7


class TestParseKnown:
    def test_parses_a_pair(self):
        assert parse_known(["Sebastian=AC:DE:48:00:11:22"]) == [
            ("Sebastian", "AC:DE:48:00:11:22")
        ]

    def test_strips_whitespace(self):
        assert parse_known([" Seb = AA:BB:CC:DD:EE:FF "]) == [("Seb", "AA:BB:CC:DD:EE:FF")]

    def test_a_missing_equals_is_an_error(self):
        with pytest.raises(Exception, match="Name="):
            parse_known(["Sebastian"])


class TestBuildTracker:
    def test_a_named_device_is_registered(self):
        args = Args()
        args.known = ["Sebastian=AC:DE:48:00:11:22"]
        assert len(build_tracker(args).known) == 1

    def test_calibration_is_applied(self):
        args = Args()
        args.known = []
        args.calibrate = ["AC:DE:48:00:11:22=-52"]
        tracker = build_tracker(args)
        assert tracker.calibration.get("addr:ac:de:48:00:11:22") == -52

    def test_silent_does_not_shell_out(self, monkeypatch):
        calls = []
        monkeypatch.setattr("subprocess.run", lambda *a, **k: calls.append(a))
        args = Args()
        args.silent = True
        build_tracker(args).greeter.speaker.say("Welcome home, Sebastian")
        assert calls == []

    def test_without_silent_it_uses_espeak(self):
        args = Args()
        args.silent = False
        assert isinstance(build_tracker(args).greeter.speaker, EspeakSpeaker)


class TestReplayRun:
    def test_a_capture_runs_end_to_end(self, tmp_path, caplog):
        capture = tmp_path / "capture.jsonl"
        with capture.open("w", encoding="utf8") as handle:
            # The smoother needs a run of readings before it will agree
            # somebody has arrived, which is the point of it.
            for rssi in [-95, -90, -80, -70, -60] + [-50] * 10:
                handle.write(json.dumps(
                    {"address": "AC:DE:48:00:11:22", "rssi": rssi, "is_public": True}
                ) + "\n")
        with caplog.at_level("INFO", logger="pitracker"):
            code = main([
                "--replay", str(capture),
                "--known", "Sebastian=AC:DE:48:00:11:22",
                "--silent",
                # Quiet hours default to 22:00-07:00 and are read from the
                # clock, so without pinning this the test passes in the
                # afternoon and fails overnight. An empty window covers
                # nothing. TestQuietHours covers the window itself.
                "--quiet-from", "0", "--quiet-until", "0",
            ])
        assert code == 0
        assert "would say: Welcome home, Sebastian" in caplog.text
