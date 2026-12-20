"""Run with: python3 -m pytest tests/  (or python3 tests/test_protocol.py)"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from epomaker_he68linux import protocol  # noqa: E402
from epomaker_he68linux.device import FakeTransport, HE68Lite  # noqa: E402
from epomaker_he68linux.layout import KEYS, LAYOUT, resolve_mode  # noqa: E402
from epomaker_he68linux.state import KeyboardState  # noqa: E402


# --- reference implementations, copied from the original he68lite.py ---------
def original_lighting(mode, speed, brightness, is_rainbow, r, g, b):
    hardware_speed = 4 - speed
    color_toggle = 0x08 if is_rainbow else 0x07
    color_data = [0xFA, 0xFF, 0xFA] if is_rainbow else [r, g, b]
    payload = [0x07, mode, hardware_speed, brightness, color_toggle] + color_data
    payload.append(0xFF - (sum(payload) & 0xFF))
    return bytes(payload + [0x00] * (64 - len(payload)))


def original_actuation(key_id, distance_mm):
    safe = max(0.1, min(3.4, float(distance_mm)))  # cap raised from 3.0 to the spec
    d = round(safe / 0.005)
    out = []
    for rt in (0x00, 0x01):
        payload = [0x65, rt, 0x00, key_id, rt, 0x00, 0x00]
        payload.append(0xFF - (sum(payload) & 0xFF))
        payload.extend([d & 0xFF, (d >> 8) & 0xFF])
        out.append(bytes(payload + [0x00] * (64 - len(payload))))
    return out


def test_lighting_matches_original():
    for mode in (0x03, 0x08, 0x13):
        for speed in range(5):
            for brightness in range(5):
                for rainbow in (False, True):
                    new = protocol.lighting_packet(mode, speed, brightness, rainbow, (12, 200, 99))
                    assert new == original_lighting(mode, speed, brightness, rainbow, 12, 200, 99)
                    assert len(new) == 64


def test_actuation_matches_original():
    for key_id in KEYS.values():
        for mm in (0.05, 0.1, 1.5, 2.0, 2.995, 3.0, 4.0):
            assert protocol.actuation_packets(key_id, mm) == original_actuation(key_id, mm)


def test_per_key_rgb_layout():
    packets = protocol.per_key_rgb_packets({0x01: (1, 2, 3), 0x59: (7, 8, 9)})
    assert len(packets) == 8 and all(len(p) == 64 for p in packets)
    assert packets[0][:8] == bytes([0x18, 0, 0, 0, 0, 0, 0, 0xE7])
    for i, p in enumerate(packets[1:]):
        assert p[0] == 0x19 and p[1] == i and p[7] == 0xFF - (sum(p[:7]) & 0xFF)
    data = b"".join(p[8:] for p in packets[1:])
    assert data[3:6] == bytes([1, 2, 3])
    assert data[0x59 * 3:0x59 * 3 + 3] == bytes([7, 8, 9])


def test_layout():
    assert len(LAYOUT) == 68
    assert KEYS["w"] == 0x0E and KEYS["right"] == 0x59


def test_modes():
    assert resolve_mode("1") == 0x03
    assert resolve_mode("13") == 0x13
    assert resolve_mode("Sine Wave") == 0x0A
    for bad in ("0", "14", "nope"):
        try:
            resolve_mode(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_controller_and_state_roundtrip():
    t = FakeTransport()
    kb = HE68Lite(t, KeyboardState())
    kb.set_color(1, 2, 3)
    kb.set_all_actuation(1.25)
    assert len(t.sent) == 1 + 2 * 68
    s2 = KeyboardState.from_dict(kb.state.to_dict())
    assert s2.color == (1, 2, 3) and s2.actuations["space"] == 1.25
    # files written by the old script still load
    old = {"color": [9, 9, 9], "brightness": 3, "speed": 1, "mode": 4,
           "is_rainbow": True, "actuations": {"w": 1.5}}
    s3 = KeyboardState.from_dict(old)
    assert s3.rainbow and s3.mode == 4 and s3.actuations["w"] == 1.5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
