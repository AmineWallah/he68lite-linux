"""Physical layout, key IDs and lighting modes of the HE68 Lite.

Key IDs follow the switch matrix: id = 6 * column + row + 1, with rows
0 = number row ... 4 = bottom row (there is an unused 6th row slot).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Key:
    name: str            # identifier used by the CLI, presets and config files
    key_id: int          # matrix ID sent to the keyboard
    label: str           # main legend
    shift_label: str = ""  # small legend above the main one
    x: float = 0.0       # position and size in key units (1u = one alpha key)
    y: float = 0.0
    w: float = 1.0


# (name, key_id, label, shift_label, width) per row, left to right.
_ROWS = [
    [("esc", 0x01, "Esc", "", 1), ("1", 0x07, "1", "!", 1), ("2", 0x0D, "2", "@", 1),
     ("3", 0x13, "3", "#", 1), ("4", 0x19, "4", "$", 1), ("5", 0x1F, "5", "%", 1),
     ("6", 0x25, "6", "^", 1), ("7", 0x2B, "7", "&", 1), ("8", 0x31, "8", "*", 1),
     ("9", 0x37, "9", "(", 1), ("0", 0x3D, "0", ")", 1), ("-", 0x43, "-", "_", 1),
     ("=", 0x49, "=", "+", 1), ("backspace", 0x4F, "⟵", "", 2), ("home", 0x55, "Home", "", 1)],
    [("tab", 0x02, "Tab", "", 1.5), ("q", 0x08, "Q", "", 1), ("w", 0x0E, "W", "", 1),
     ("e", 0x14, "E", "", 1), ("r", 0x1A, "R", "", 1), ("t", 0x20, "T", "", 1),
     ("y", 0x26, "Y", "", 1), ("u", 0x2C, "U", "", 1), ("i", 0x32, "I", "", 1),
     ("o", 0x38, "O", "", 1), ("p", 0x3E, "P", "", 1), ("[", 0x44, "[", "{", 1),
     ("]", 0x4A, "]", "}", 1), ("\\", 0x50, "\\", "|", 1.5), ("del", 0x56, "Del", "", 1)],
    [("caps", 0x03, "Caps", "", 1.75), ("a", 0x09, "A", "", 1), ("s", 0x0F, "S", "", 1),
     ("d", 0x15, "D", "", 1), ("f", 0x1B, "F", "", 1), ("g", 0x21, "G", "", 1),
     ("h", 0x27, "H", "", 1), ("j", 0x2D, "J", "", 1), ("k", 0x33, "K", "", 1),
     ("l", 0x39, "L", "", 1), (";", 0x3F, ";", ":", 1), ("'", 0x45, "'", '"', 1),
     ("enter", 0x51, "Enter", "", 2.25), ("pgup", 0x57, "PgUp", "", 1)],
    [("lshift", 0x04, "Shift", "", 2.25), ("z", 0x10, "Z", "", 1), ("x", 0x16, "X", "", 1),
     ("c", 0x1C, "C", "", 1), ("v", 0x22, "V", "", 1), ("b", 0x28, "B", "", 1),
     ("n", 0x2E, "N", "", 1), ("m", 0x34, "M", "", 1), (",", 0x3A, ",", "<", 1),
     (".", 0x40, ".", ">", 1), ("/", 0x46, "/", "?", 1), ("rshift", 0x4C, "Shift", "", 1.75),
     ("up", 0x52, "▲", "", 1), ("pgdn", 0x58, "PgDn", "", 1)],
    [("lctrl", 0x05, "Ctrl", "", 1.25), ("win", 0x0B, "Win", "", 1.25),
     ("lalt", 0x11, "Alt", "", 1.25), ("space", 0x29, "", "", 6.25),
     ("ralt", 0x3B, "Alt", "", 1), ("fn", 0x41, "Fn", "", 1), ("rctrl", 0x47, "Ctrl", "", 1),
     ("left", 0x4D, "◀", "", 1), ("down", 0x53, "▼", "", 1), ("right", 0x59, "▶", "", 1)],
]

LAYOUT_WIDTH_U = 16.0
LAYOUT_HEIGHT_U = 5.0


def _build() -> list[Key]:
    keys = []
    for row_index, row in enumerate(_ROWS):
        x = 0.0
        for name, key_id, label, shift, width in row:
            keys.append(Key(name, key_id, label, shift, x, float(row_index), float(width)))
            x += width
        assert abs(x - LAYOUT_WIDTH_U) < 1e-9, f"row {row_index} is {x}u wide"
    return keys


LAYOUT: list[Key] = _build()
KEYS: dict[str, int] = {k.name: k.key_id for k in LAYOUT}
KEY_BY_NAME: dict[str, Key] = {k.name: k for k in LAYOUT}

assert len(LAYOUT) == 68
assert len(set(KEYS.values())) == 68
assert all(k.key_id == 6 * ((k.key_id - 1) // 6) + (k.key_id - 1) % 6 + 1 for k in LAYOUT)


# Lighting modes. The first 13 are the ones confirmed on the HE68 Lite and keep
# the 1-13 numbering the CLI has always used.
MODES: dict[str, int] = {
    "colorful_cross": 0x03, "wave": 0x04, "ripple": 0x05,
    "starlight": 0x06, "stream": 0x07, "shadow": 0x08,
    "mountain_wave": 0x09, "sine_wave": 0x0A, "color_spring": 0x0B,
    "flower_wave": 0x0C, "kill_two_birds": 0x0E,
    "circle_wave": 0x0F, "snow_trace": 0x13,
}

# Seen on other Epomaker boards using the same protocol; not yet tested here.
UNTESTED_MODES: dict[str, int] = {
    "static": 0x01, "breathing": 0x02, "inclined_rain": 0x10,
    "snow": 0x11, "meteor": 0x12, "light_shadow": 0x15,
}

ALL_MODES: dict[str, int] = {**MODES, **UNTESTED_MODES}
MODE_NAMES: dict[int, str] = {v: k for k, v in ALL_MODES.items()}
DEFAULT_MODE = MODES["shadow"]


def resolve_mode(value) -> int:
    """Accept a 1-13 index (CLI numbering) or a mode name; return the hardware ID."""
    text = str(value).strip().lower().replace(" ", "_").replace("-", "_")
    if text.isdigit():
        index = int(text) - 1
        names = list(MODES)
        if 0 <= index < len(names):
            return MODES[names[index]]
        raise ValueError(f"mode number must be 1-{len(names)}")
    if text in ALL_MODES:
        return ALL_MODES[text]
    raise ValueError(f"unknown mode '{value}'. Available: {', '.join(ALL_MODES)}")


def mode_display_name(mode_id: int) -> str:
    name = MODE_NAMES.get(mode_id, f"mode {mode_id:#04x}")
    return name.replace("_", " ").capitalize()
