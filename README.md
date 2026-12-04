# PiTracker

Bluetooth presence detection on a Raspberry Pi. It watches for BLE
advertisements, works out which of them it recognises, and when someone it
knows gets home it says so out loud and puts the hall lights on.

## About this repository

The original PiTracker was a HackUNT 2021 project and came third. That code
is lost. I have been through GitHub, every machine I still own and every
backup I could find, and it is gone. The write-up survives on
[Devpost](https://devpost.com/software/bt-device-identifier-tracker).

So this is a rebuild, written in December 2026 from the description of what
the original did. The idea and the hardware are the same. None of the code
is the 2021 code, and the commit dates say what they say.

## The part that is actually hard

Recognising a phone over BLE sounds like reading its address. The address is
designed to defeat exactly that, so it rarely works.

BLE has had resolvable private addresses since Bluetooth 4.0, and 4.2 moved
resolving them into the controller. A phone rotates its address on a timer
the spec recommends at fifteen minutes. iOS and Android both do it out of
the box, and it exists to stop shops tracking you around a shopping centre.
It stops this too.

What you can tell from the address is which kind it is. The top two bits of
the first byte say so:

| Bits | Kind           | Useful as an identity            |
|------|----------------|----------------------------------|
| n/a  | public         | yes, it is a fixed identity      |
| 0b11 | static random  | yes, until a power cycle         |
| 0b01 | resolvable     | no, it rotates                   |
| 0b00 | non-resolvable | no, it rotates                   |
| 0b10 | reserved       | unknown, so treated as rotating  |

Those bits only mean anything once you know the address is random. A public
address can carry any pattern, so BlueZ's `AddressType` is what actually
decides, and anything it does not report is treated as random.

For the two that rotate, `fingerprint.py` falls back to the shape of the
advertisement instead: which services it offers, the manufacturer ID, the
transmit power it claims, the local name. That is a much weaker signal and
the code says so. It tells one model of phone from another well, but it does
a poor job on two handsets of the same model, so `KnownDevices.register`
refuses to attach a person's name to one. Greeting your flatmate by your own
name because you both bought the same handset is worse than saying nothing.

## The other part that is hard

RSSI is noisy. A phone lying still on a table varies by about 10 dBm between
one reading and the next. Put a hand over it and the number moves further
than if you had carried it into the next room.

Three things deal with that.

Readings go through a median filter and then an exponential average, in
`rssi.py`. The median throws away the single wild outlier that an average on
its own would drag along for several readings.

Every device also gets its own reference figure for what it reads at one
metre, as two handsets side by side will report different numbers. Without
it, each distance estimate is out by a fixed amount that differs per person.

Arrival and departure use two thresholds, in `presence.py`. With only one,
somebody standing in the hall at the edge of range crosses it back and
forth, and every crossing is a greeting. Departure works on a timeout, as
missed advertisements are normal and a device that goes quiet for a few
seconds has almost certainly stayed put. It takes 45 seconds of silence
before anyone is called away.

The smoothing costs something, and the trade is worth it. The filter wants a
run of readings before it will agree you have arrived, so the greeting comes
a second or two after you are through the door. Tune it the other way and
the house welcomes you while you are still at the end of the garden.

## Running it

With no Bluetooth hardware at all:

```
python demo.py
```

That walks a known phone towards the house and away again, with noise on the
readings, and prints what the tracker makes of it.

On a Pi with a real adapter:

```
pip install -r requirements.txt
python -m pitracker.cli --known "Sebastian=AC:DE:48:00:11:22" --calibrate "AC:DE:48:00:11:22=-54"
```

`--silent` logs what it would have said instead of speaking, which is what
you want while you are still working out your thresholds. Quiet hours are on
by default between 22:00 and 07:00: the lights still come on, the house just
does not talk to you at three in the morning.

To replay a capture rather than scan:

```
python -m pitracker.cli --replay capture.jsonl
```

### Finding your own address and calibration figure

```
bluetoothctl scan on
```

(`hcitool` is the older answer, and it is deprecated and no longer built by
default.)

For the calibration figure, stand one metre from the Pi, watch the reported
RSSI for a few seconds and take the middle of it. Pass that to
`--calibrate`.

## Tests

```
pip install -r requirements-dev.txt
pytest
```

Everything except the scanner and the speaker is a plain function over
numbers and strings, so the suite runs with no Pi, no Bluetooth and no
speaker. The hardware sits behind two small interfaces and the tests pass in
fakes.

## What it will not do

Distance is an estimate from a path loss model, and indoors that model is
wrong the moment a wall or a person is in the way. It can tell "in this room" from
"somewhere in the house", and it could never tell you which chair.

A device with a rotating address and nothing else distinctive in its
advertisement cannot be identified at all, and the code reports that rather
than guessing. Most iPhones advertise no service UUIDs, no name and no
transmit power, so in practice every one of them collapses onto a single
manufacturer-only key.

It only sees a phone that is advertising. A locked handset with nothing
running that wants to advertise is silent, and silence is indistinguishable
from being out.

Anyone can broadcast any advertisement they like, so what this recognises is
a device carried by somebody it guesses is you. Fine for turning the lights
on. Never wire it to a lock.

## Hardware

- Raspberry Pi with onboard Bluetooth, or any BlueZ-supported adapter
- A speaker on the 3.5mm jack or over HDMI
- `espeak-ng` for the voice: `sudo apt install espeak-ng`
- A light bridge. `LoggingLights` just logs the scene change, so swap in
  something that talks to yours.
