"""Packet builders for the Epomaker HE68 Lite (USB 3151:5029, interface 2).

Everything here is pure: functions take values and return 64-byte reports.
Nothing touches USB, so packets can be unit-tested and printed in dry-run mode.

All reports are sent as HID SET_REPORT (feature, report ID 0) to interface 2.
Most commands end their header with a checksum byte: 0xFF - (sum(header) & 0xFF).
"""

from __future__ import annotations

REPORT_LEN = 64

# Lighting command (0x07)
CMD_LIGHTING = 0x07
COLOR_FIXED = 0x07       # use the RGB bytes that follow
COLOR_RAINBOW = 0x08     # cycle colors automatically
RAINBOW_FILLER = (0xFA, 0xFF, 0xFA)  # what the official app sends in rainbow mode

# Per-key actuation command (0x65)
CMD_ACTUATION = 0x65
ACTUATION_STEP_MM = 0.005
ACTUATION_MIN_MM = 0.1
ACTUATION_MAX_MM = 3.4   # Epomaker spec: 0.1-3.4 mm

# Per-key RGB upload (0x18 start + 7 x 0x19 data). EXPERIMENTAL on the HE68 Lite:
# format taken from epomaker-controller (MIT), which drives other Epomaker
# boards that share this vendor protocol. Each key occupies 3 bytes (R, G, B)
# at offset key_id * 3 in a 7 * 56 = 392 byte buffer.
CMD_RGB_START = 0x18
CMD_RGB_DATA = 0x19
RGB_DATA_REPORTS = 7
RGB_HEADER_LEN = 8
RGB_CHUNK = REPORT_LEN - RGB_HEADER_LEN  # 56 bytes of color data per report


def checksum(data) -> int:
    return 0xFF - (sum(data) & 0xFF)


def pad(data) -> bytes:
    data = bytes(data)
    if len(data) > REPORT_LEN:
        raise ValueError(f"report too long: {len(data)} > {REPORT_LEN}")
    return data + bytes(REPORT_LEN - len(data))


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


def lighting_packet(mode: int, speed: int, brightness: int, rainbow: bool,
                    rgb: tuple[int, int, int]) -> bytes:
    """Global lighting effect. speed and brightness are 0-4 (4 = fastest/brightest)."""
    speed = clamp(int(speed), 0, 4)
    brightness = clamp(int(brightness), 0, 4)
    hardware_speed = 4 - speed  # the firmware counts speed the other way round
    if rainbow:
        toggle, color = COLOR_RAINBOW, list(RAINBOW_FILLER)
    else:
        toggle, color = COLOR_FIXED, [clamp(int(c), 0, 255) for c in rgb]
    payload = [CMD_LIGHTING, mode & 0xFF, hardware_speed, brightness, toggle] + color
    payload.append(checksum(payload))
    return pad(payload)


def clamp_actuation(distance_mm: float) -> float:
    return clamp(float(distance_mm), ACTUATION_MIN_MM, ACTUATION_MAX_MM)


def actuation_packets(key_id: int, distance_mm: float) -> list[bytes]:
    """Two reports per key: report type 0x00 (press) and 0x01 (release / rapid trigger)."""
    distance = round(clamp_actuation(distance_mm) / ACTUATION_STEP_MM)
    lsb, msb = distance & 0xFF, (distance >> 8) & 0xFF
    packets = []
    for report_type in (0x00, 0x01):
        payload = [CMD_ACTUATION, report_type, 0x00, key_id, report_type, 0x00, 0x00]
        payload.append(checksum(payload))
        payload += [lsb, msb]
        packets.append(pad(payload))
    return packets


def per_key_rgb_packets(colors: dict[int, tuple[int, int, int]]) -> list[bytes]:
    """Static per-key color frame: {key_id: (r, g, b)} -> 8 reports. Experimental."""
    buf = bytearray(RGB_DATA_REPORTS * RGB_CHUNK)
    for key_id, rgb in colors.items():
        offset = key_id * 3
        if offset + 3 > len(buf):
            raise ValueError(f"key id {key_id:#x} does not fit in the RGB buffer")
        buf[offset:offset + 3] = bytes(clamp(int(c), 0, 255) for c in rgb)

    start = [CMD_RGB_START, 0, 0, 0, 0, 0, 0]
    start.append(checksum(start))  # = 0xE7
    packets = [pad(start)]
    frame_index, total_frames, frame_time = 0, 1, 0
    for i in range(RGB_DATA_REPORTS):
        header = [CMD_RGB_DATA, i, frame_index, total_frames, frame_time, 0, 0]
        header.append(checksum(header))
        packets.append(pad(header + list(buf[i * RGB_CHUNK:(i + 1) * RGB_CHUNK])))
    return packets
