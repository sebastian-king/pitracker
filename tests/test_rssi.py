import pytest

from pitracker.rssi import (
    DEFAULT_RSSI_AT_ONE_METRE,
    Calibration,
    Smoother,
    estimate_distance,
)


class TestSmoother:
    def test_first_reading_passes_through(self):
        assert Smoother().update(-60) == -60

    def test_a_steady_signal_settles_on_its_value(self):
        s = Smoother()
        for _ in range(50):
            s.update(-60)
        assert s.value == pytest.approx(-60, abs=0.01)

    def test_one_wild_outlier_barely_moves_the_output(self):
        # A single -100 among steady -60s is the case a plain exponential
        # average drags along for several readings.
        s = Smoother()
        for _ in range(10):
            s.update(-60)
        s.update(-100)
        assert s.value == pytest.approx(-60, abs=1.0)

    def test_a_real_move_is_followed(self):
        s = Smoother()
        for _ in range(10):
            s.update(-60)
        for _ in range(20):
            s.update(-80)
        assert s.value == pytest.approx(-80, abs=1.0)

    def test_output_stays_within_the_readings_seen_so_far(self):
        # Against the running min and max, not the whole list: bounding by
        # the final range is satisfied by an identity function.
        s = Smoother()
        seen = []
        for r in [-70, -55, -90, -61, -66]:
            seen.append(r)
            assert min(seen) <= s.update(r) <= max(seen)

    def test_reset_clears_history(self):
        s = Smoother()
        s.update(-60)
        s.reset()
        assert s.value is None
        assert s.update(-90) == -90

    @pytest.mark.parametrize("kwargs", [{"window": 0}, {"alpha": 0}, {"alpha": 1.5}])
    def test_bad_settings_are_rejected(self, kwargs):
        with pytest.raises(ValueError):
            Smoother(**kwargs)


class TestCalibration:
    def test_an_uncalibrated_device_gets_the_default(self):
        assert Calibration().get("phone") == DEFAULT_RSSI_AT_ONE_METRE

    def test_a_measured_value_is_used_once_set(self):
        c = Calibration()
        c.set("phone", -52)
        assert c.get("phone") == -52
        assert c.is_calibrated("phone")

    def test_devices_do_not_share_calibration(self):
        c = Calibration()
        c.set("a", -52)
        assert c.get("b") == DEFAULT_RSSI_AT_ONE_METRE


class TestDistance:
    def test_a_reading_at_the_reference_is_one_metre(self):
        assert estimate_distance(-59, -59) == pytest.approx(1.0)

    def test_a_stronger_signal_is_nearer(self):
        assert estimate_distance(-50, -59) < 1.0

    def test_a_weaker_signal_is_further(self):
        assert estimate_distance(-80, -59) > 1.0

    def test_distance_grows_as_signal_falls(self):
        readings = [-50, -60, -70, -80]
        distances = [estimate_distance(r) for r in readings]
        assert distances == sorted(distances)

    def test_matches_the_path_loss_formula(self):
        # 10 dB below the 1m reference at n=2.5 is 10^(10/25).
        assert estimate_distance(-69, -59, path_loss=2.5) == pytest.approx(10 ** 0.4)

    def test_calibration_shifts_the_answer(self):
        # The same raw reading means different distances for two handsets,
        # which is the reason the per-device figure exists.
        assert estimate_distance(-70, -59) != estimate_distance(-70, -52)

    def test_a_nonsense_path_loss_is_rejected(self):
        with pytest.raises(ValueError):
            estimate_distance(-70, -59, path_loss=0)
