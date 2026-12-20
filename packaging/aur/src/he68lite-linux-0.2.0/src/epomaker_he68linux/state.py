"""Persistent state (last applied settings) and named presets.

Files live in ~/.config/he68lite/ of the real user, even when run through sudo:
    state.json          last applied settings, shared by the CLI and the GUI
    presets/<name>.json saved presets (same format as state.json)
"""

from __future__ import annotations

import json
import os
import pwd
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .layout import ALL_MODES, DEFAULT_MODE, KEYS
from .protocol import clamp, clamp_actuation

DEFAULT_ACTUATION_MM = 2.0
DEFAULT_KEY_COLOR = (255, 255, 255)


def config_dir() -> Path:
    sudo_user = os.environ.get("SUDO_USER")
    if sudo_user and os.getuid() == 0:
        return Path(pwd.getpwnam(sudo_user).pw_dir) / ".config" / "he68lite"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "he68lite"


def _rgb(value, default) -> tuple[int, int, int]:
    try:
        r, g, b = (clamp(int(c), 0, 255) for c in value)
        return (r, g, b)
    except (TypeError, ValueError):
        return tuple(default)


@dataclass
class KeyboardState:
    mode: int = DEFAULT_MODE
    speed: int = 2
    brightness: int = 4
    rainbow: bool = False
    color: tuple[int, int, int] = (255, 0, 0)
    per_key: bool = False   # show key_colors instead of the global effect (experimental)
    actuations: dict[str, float] = field(
        default_factory=lambda: {k: DEFAULT_ACTUATION_MM for k in KEYS})
    key_colors: dict[str, tuple[int, int, int]] = field(
        default_factory=lambda: {k: DEFAULT_KEY_COLOR for k in KEYS})

    # --- serialization -------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        d["color"] = list(self.color)
        d["is_rainbow"] = d.pop("rainbow")  # keep the key name the old script used
        d["key_colors"] = {k: list(v) for k, v in self.key_colors.items()}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "KeyboardState":
        s = cls()
        mode = d.get("mode", s.mode)
        s.mode = mode if mode in ALL_MODES.values() else s.mode
        s.speed = clamp(int(d.get("speed", s.speed)), 0, 4)
        s.brightness = clamp(int(d.get("brightness", s.brightness)), 0, 4)
        s.rainbow = bool(d.get("is_rainbow", d.get("rainbow", s.rainbow)))
        s.color = _rgb(d.get("color"), s.color)
        s.per_key = bool(d.get("per_key", False))
        for name, mm in (d.get("actuations") or {}).items():
            if name in KEYS:
                try:
                    s.actuations[name] = clamp_actuation(mm)
                except (TypeError, ValueError):
                    pass
        for name, rgb in (d.get("key_colors") or {}).items():
            if name in KEYS:
                s.key_colors[name] = _rgb(rgb, DEFAULT_KEY_COLOR)
        return s

    def copy(self) -> "KeyboardState":
        return KeyboardState.from_dict(self.to_dict())

    # --- files ---------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None) -> "KeyboardState":
        path = path or state_file()
        try:
            return cls.from_dict(json.loads(path.read_text()))
        except (OSError, ValueError, TypeError, AttributeError):
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=4))
        tmp.replace(path)
        _chown_to_sudo_user(path)


def state_file() -> Path:
    return config_dir() / "state.json"


def presets_dir() -> Path:
    return config_dir() / "presets"


_PRESET_NAME = re.compile(r"^[\w][\w .-]{0,63}$")


def _preset_path(name: str) -> Path:
    name = name.strip()
    if not _PRESET_NAME.match(name):
        raise ValueError("preset names may use letters, digits, spaces, '.', '-' and '_'")
    return presets_dir() / f"{name}.json"


def list_presets() -> list[str]:
    d = presets_dir()
    if not d.is_dir():
        return []
    return sorted((p.stem for p in d.glob("*.json")), key=str.lower)


def save_preset(name: str, state: KeyboardState) -> None:
    state.save(_preset_path(name))


def load_preset(name: str) -> KeyboardState:
    path = _preset_path(name)
    if not path.exists():
        raise FileNotFoundError(f"no preset named '{name}'")
    return KeyboardState.load(path)


def delete_preset(name: str) -> None:
    _preset_path(name).unlink(missing_ok=True)


def _chown_to_sudo_user(path: Path) -> None:
    """When run through sudo, keep config files owned by the real user."""
    sudo_user = os.environ.get("SUDO_USER")
    if not (sudo_user and os.getuid() == 0):
        return
    pw = pwd.getpwnam(sudo_user)
    root = config_dir()
    for p in (path, *path.parents):
        if p != root and root not in p.parents:
            break
        try:
            os.chown(p, pw.pw_uid, pw.pw_gid)
        except OSError:
            pass
