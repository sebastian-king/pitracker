import json

import pytest

from pitracker.fingerprint import Advertisement
from pitracker.scanner import ReplaySource, from_bleak, walk_towards


class FakeDevice:
    def __init__(self, address, name=None):
        self.address = address
        self.name = name


class FakeAdvertData:
    def __init__(self, rssi=-60, local_name=None, tx_power=None,
                 service_uuids=None, manufacturer_data=None):
        self.rssi = rssi
        self.local_name = local_name
        self.tx_power = tx_power
        self.service_uuids = service_uuids
        self.manufacturer_data = manufacturer_data


class TestFromBleak:
    def test_reads_the_fields_we_need(self):
        a = from_bleak(
            FakeDevice("7F:11:22:33:44:55"),
            FakeAdvertData(rssi=-61, local_name="Pixel", tx_power=9,
                           service_uuids=["180f"], manufacturer_data={76: b"\x01"}),
        )
        assert a.address == "7F:11:22:33:44:55"
        assert a.rssi == -61 and a.name == "Pixel" and a.tx_power == 9
        assert a.service_uuids == ("180f",) and a.manufacturer_ids == (76,)

    def test_missing_fields_do_not_raise(self):
        a = from_bleak(FakeDevice("7F:11:22:33:44:55"), FakeAdvertData())
        assert a.service_uuids == () and a.manufacturer_ids == () and a.tx_power is None

    def test_addresses_are_assumed_random_which_is_the_cautious_guess(self):
        # Treating a random address as public would let it be named, and the
        # name would attach to an address that rotates in 15 minutes.
        assert from_bleak(FakeDevice("AC:DE:48:00:11:22"), FakeAdvertData()).is_public is False


class TestReplay:
    def test_reads_records_back(self, tmp_path):
        path = tmp_path / "capture.jsonl"
        path.write_text(
            json.dumps({"address": "AC:DE:48:00:11:22", "rssi": -55, "is_public": True})
            + "\n",
            encoding="utf8",
        )
        adverts = list(ReplaySource(str(path)))
        assert adverts == [Advertisement("AC:DE:48:00:11:22", -55, is_public=True)]

    def test_blank_and_broken_lines_are_skipped(self, tmp_path):
        path = tmp_path / "capture.jsonl"
        path.write_text(
            "\n{not json}\n"
            + json.dumps({"address": "AC:DE:48:00:11:22", "rssi": -55})
            + "\n",
            encoding="utf8",
        )
        assert len(list(ReplaySource(str(path)))) == 1


class TestWalkTowards:
    def test_signal_rises_overall(self):
        adverts = walk_towards("AC:DE:48:00:11:22", seed=1)
        assert adverts[0].rssi < adverts[-1].rssi

    def test_is_repeatable_for_a_given_seed(self):
        a = [x.rssi for x in walk_towards("AA:BB:CC:DD:EE:FF", seed=7)]
        b = [x.rssi for x in walk_towards("AA:BB:CC:DD:EE:FF", seed=7)]
        assert a == b

    def test_has_noise_rather_than_a_clean_ramp(self):
        rssis = [x.rssi for x in walk_towards("AA:BB:CC:DD:EE:FF", seed=3)]
        assert rssis != sorted(rssis)  # a clean ramp would already be sorted

    def test_step_count_is_respected(self):
        assert len(walk_towards("AA:BB:CC:DD:EE:FF", steps=12, seed=1)) == 12

    def test_values_stay_inside_what_a_radio_can_report(self):
        for seed in range(20):
            for a in walk_towards("AA:BB:CC:DD:EE:FF", start_rssi=-100,
                                  end_rssi=-30, jitter=12, seed=seed):
                assert -100 <= a.rssi <= -30
