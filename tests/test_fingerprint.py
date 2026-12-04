import pytest

from pitracker.fingerprint import (
    Advertisement,
    KnownDevices,
    address_kind,
    fingerprint,
    is_stable_address,
)

# The top two bits of the first byte say which kind of random address it is.
PUBLIC = "AC:DE:48:00:11:22"
STATIC = "C0:11:22:33:44:55"        # 0b11 in the top two bits
RESOLVABLE = "7F:11:22:33:44:55"    # 0b01
NON_RESOLVABLE = "3F:11:22:33:44:55"  # 0b00


class TestAddressKind:
    def test_public_is_public_whatever_the_bits_say(self):
        assert address_kind(RESOLVABLE, is_public=True) == "public"

    @pytest.mark.parametrize(
        "address,expected",
        [
            (STATIC, "static"),
            (RESOLVABLE, "resolvable"),
            (NON_RESOLVABLE, "non-resolvable"),
        ],
    )
    def test_random_kinds_are_read_off_the_top_bits(self, address, expected):
        assert address_kind(address, is_public=False) == expected

    def test_reserved_bit_pattern_is_not_guessed_at(self):
        assert address_kind("80:11:22:33:44:55", is_public=False) == "unknown"

    def test_rubbish_input_does_not_raise(self):
        assert address_kind("not-an-address", is_public=False) == "unknown"


class TestStability:
    def test_public_and_static_are_stable(self):
        assert is_stable_address(PUBLIC, True)
        assert is_stable_address(STATIC, False)

    def test_rotating_addresses_are_not_stable(self):
        # This is the whole problem: a phone changes this every 15 minutes.
        assert not is_stable_address(RESOLVABLE, False)
        assert not is_stable_address(NON_RESOLVABLE, False)


class TestFingerprint:
    def test_a_stable_address_is_the_identity(self):
        fp = fingerprint(Advertisement(address=PUBLIC, rssi=-60, is_public=True))
        assert fp.key == "addr:ac:de:48:00:11:22"
        assert fp.stable and fp.trustworthy

    def test_address_case_does_not_change_the_key(self):
        upper = fingerprint(Advertisement(address=PUBLIC, rssi=-60, is_public=True))
        lower = fingerprint(Advertisement(address=PUBLIC.lower(), rssi=-60, is_public=True))
        assert upper.key == lower.key

    def test_a_rotating_address_falls_back_to_the_advert_shape(self):
        fp = fingerprint(
            Advertisement(
                address=RESOLVABLE, rssi=-60, service_uuids=("180f", "180a"),
                manufacturer_ids=(76,), tx_power=12,
            )
        )
        assert fp.key.startswith("soft:")
        assert not fp.stable and not fp.trustworthy

    def test_the_same_device_gives_the_same_soft_key_as_its_address_rotates(self):
        def advert(address):
            return Advertisement(
                address=address, rssi=-60, service_uuids=("180f", "180a"),
                manufacturer_ids=(76,), tx_power=12,
            )

        first = fingerprint(advert("7F:11:22:33:44:55"))
        later = fingerprint(advert("6A:99:88:77:66:55"))  # same phone, new address
        assert first.key == later.key

    def test_service_order_does_not_change_the_key(self):
        # Scanners make no promise about ordering.
        a = fingerprint(Advertisement(RESOLVABLE, -60, service_uuids=("180f", "180a")))
        b = fingerprint(Advertisement(RESOLVABLE, -60, service_uuids=("180A", "180F")))
        assert a.key == b.key

    def test_different_devices_get_different_soft_keys(self):
        a = fingerprint(Advertisement(RESOLVABLE, -60, manufacturer_ids=(76,)))
        b = fingerprint(Advertisement(RESOLVABLE, -60, manufacturer_ids=(6,)))
        assert a.key != b.key

    def test_a_bare_rotating_address_yields_no_usable_identity(self):
        fp = fingerprint(Advertisement(address=RESOLVABLE, rssi=-60))
        assert fp.key.startswith("ephemeral:")
        assert not fp.trustworthy
        assert fp.basis == "address only"


class TestKnownDevices:
    def test_a_stable_fingerprint_can_be_named(self):
        known = KnownDevices()
        fp = fingerprint(Advertisement(PUBLIC, -60, is_public=True))
        known.register(fp, "Sebastian")
        assert known.name_for(fp) == "Sebastian"
        assert len(known) == 1

    def test_naming_an_unstable_fingerprint_is_refused(self):
        # Two of the same handset with the same apps produce the same soft
        # key, so this would greet the wrong person by name.
        known = KnownDevices()
        fp = fingerprint(Advertisement(RESOLVABLE, -60, manufacturer_ids=(76,)))
        with pytest.raises(ValueError, match="unstable fingerprint"):
            known.register(fp, "Sebastian")

    def test_an_unregistered_device_has_no_name(self):
        known = KnownDevices()
        assert known.name_for(fingerprint(Advertisement(PUBLIC, -60, is_public=True))) is None
