"""Work out which device an advertisement came from.

The hard part of recognising a phone over BLE is that you cannot trust its
address. BLE has had resolvable private addresses since Bluetooth 4.0, and 4.2 moved
resolving them into the controller. A phone rotates its address on a timer
the spec recommends at fifteen minutes, specifically to stop what this module
is doing, and iOS and Android both do it by default.

So the address is only usable as an identity when it is a public one. For
everything else the identity has to come from the shape of the advertisement:
which services it offers, who made it, and what power it claims to transmit
at. That is weaker than an address and it is worth being honest about how
weak: it tells one model of phone from another far better than it tells two
of the same phone apart.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# The two most significant bits of the most significant byte say which kind
# of random address this is. Core spec vol 6, part B, section 1.3.2.
_RANDOM_KIND = {
    0b00: "non-resolvable",
    0b01: "resolvable",
    0b11: "static",
}


def address_kind(address: str, is_public: bool) -> str:
    """Classify an address as public, or which flavour of random it is."""
    if is_public:
        return "public"
    try:
        top = int(address.split(":")[0], 16)
    except (ValueError, IndexError):
        return "unknown"
    return _RANDOM_KIND.get(top >> 6, "unknown")


def is_stable_address(address: str, is_public: bool) -> bool:
    """True when this address will still identify the device in an hour.

    A public address is a fixed identity address and never rotates. A static
    random address may not change while the device is powered, so it holds
    until a power cycle, which is good enough for a house. Resolvable and
    non-resolvable addresses rotate and cannot be used as an identity.
    """
    return address_kind(address, is_public) in ("public", "static")


@dataclass(frozen=True)
class Advertisement:
    """One BLE advertisement, as a scanner hands it over."""

    address: str
    rssi: int
    is_public: bool = False
    name: Optional[str] = None
    tx_power: Optional[int] = None
    service_uuids: Tuple[str, ...] = ()
    manufacturer_ids: Tuple[int, ...] = ()


@dataclass(frozen=True)
class Fingerprint:
    """A device identity, and how much the identity is worth."""

    key: str
    stable: bool
    basis: str

    @property
    def trustworthy(self) -> bool:
        """Whether this is safe to hang a person's name on.

        A soft fingerprint is not safe for deciding who just walked in: two
        of the same handset with the same apps installed produce the same key.
        Most iPhones advertise no service UUIDs, no name and no tx power, so
        in practice they all collapse onto one manufacturer-only key.
        """
        return self.stable


def fingerprint(advert: Advertisement) -> Fingerprint:
    """Derive an identity for one advertisement."""
    if is_stable_address(advert.address, advert.is_public):
        return Fingerprint(
            key=f"addr:{advert.address.lower()}",
            stable=True,
            basis=address_kind(advert.address, advert.is_public) + " address",
        )

    # Rotating address, so fall back to the shape of the advertisement.
    # Sorted, because scanners do not promise an order and the key has to be
    # the same every time.
    parts: List[str] = []
    if advert.service_uuids:
        parts.append("svc=" + ",".join(sorted(u.lower() for u in advert.service_uuids)))
    if advert.manufacturer_ids:
        parts.append("mfr=" + ",".join(str(m) for m in sorted(advert.manufacturer_ids)))
    if advert.tx_power is not None:
        parts.append(f"tx={advert.tx_power}")
    if advert.name:
        parts.append(f"name={advert.name}")

    if not parts:
        # Nothing but a rotating address. There is no identity to be had.
        return Fingerprint(
            key=f"ephemeral:{advert.address.lower()}", stable=False, basis="address only"
        )

    blob = "|".join(parts)
    digest = hashlib.sha256(blob.encode()).hexdigest()[:16]
    return Fingerprint(key=f"soft:{digest}", stable=False, basis=blob)


@dataclass
class KnownDevices:
    """The people the house has been told about.

    Only stable fingerprints can be registered. Letting a soft fingerprint
    name a person is how you end up greeting a flatmate by the wrong name
    because they bought the same phone.
    """

    # init=False so the refusal in register() cannot be stepped around by
    # constructing KnownDevices(_names={...}) directly.
    _names: Dict[str, str] = field(default_factory=dict, init=False)

    def register(self, fp: Fingerprint, name: str) -> None:
        if not fp.trustworthy:
            raise ValueError(
                f"refusing to name {name!r} against an unstable fingerprint "
                f"({fp.basis}): it will not be the same device tomorrow"
            )
        self._names[fp.key] = name

    def name_for(self, fp: Fingerprint) -> Optional[str]:
        """The registered name, or None.

        Checked again here rather than trusting the key alone, so a soft key
        that happens to collide with a registered one still gets no name.
        """
        if not fp.trustworthy:
            return None
        return self._names.get(fp.key)

    def __len__(self) -> int:
        return len(self._names)
