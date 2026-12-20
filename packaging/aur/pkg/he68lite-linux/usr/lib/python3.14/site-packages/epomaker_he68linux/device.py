"""USB transport and the high-level HE68Lite controller."""

from __future__ import annotations

import errno
import time
from typing import Callable

from . import protocol
from .layout import KEYS
from .state import KeyboardState

VENDOR_ID = 0x3151
PRODUCT_ID = 0x5029
INTERFACE = 2
PACKET_GAP_S = 0.004  # pause between reports of a multi-report command

UDEV_HINT = (
    "No permission to talk to the keyboard. Install the udev rule once:\n"
    "  sudo cp udev/70-epomaker-he68lite.rules /etc/udev/rules.d/\n"
    "  sudo udevadm control --reload-rules && sudo udevadm trigger\n"
    "then unplug and replug the keyboard (or run with sudo)."
)


class DeviceNotFound(RuntimeError):
    pass


class DevicePermissionError(RuntimeError):
    pass


class UsbTransport:
    """Sends 64-byte feature reports to interface 2 via pyusb."""

    def __init__(self):
        try:
            import usb.core
        except ImportError as e:
            raise RuntimeError("pyusb is not installed (pip install pyusb)") from e
        self._usb = usb
        self.device = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
        if self.device is None:
            raise DeviceNotFound("Epomaker HE68 Lite not found (is it plugged in by cable?)")
        self._detached = False
        try:
            if self.device.is_kernel_driver_active(INTERFACE):
                self.device.detach_kernel_driver(INTERFACE)
                self._detached = True
        except usb.core.USBError as e:
            if e.errno in (errno.EACCES, errno.EPERM):
                raise DevicePermissionError(UDEV_HINT) from e
            raise

    def send(self, packet: bytes) -> None:
        try:
            self.device.ctrl_transfer(
                bmRequestType=0x21,  # host-to-device | class | interface
                bRequest=0x09,       # SET_REPORT
                wValue=0x0300,       # feature report, ID 0
                wIndex=INTERFACE,
                data_or_wLength=packet,
            )
        except self._usb.core.USBError as e:
            if e.errno in (errno.EACCES, errno.EPERM):
                raise DevicePermissionError(UDEV_HINT) from e
            raise

    def close(self) -> None:
        import usb.util
        usb.util.dispose_resources(self.device)
        if self._detached:
            try:
                self.device.attach_kernel_driver(INTERFACE)
            except self._usb.core.USBError:
                pass


class FakeTransport:
    """Records packets instead of sending them (dry runs, GUI offline mode, tests)."""

    def __init__(self, echo: bool = False):
        self.sent: list[bytes] = []
        self.echo = echo

    def send(self, packet: bytes) -> None:
        self.sent.append(bytes(packet))
        if self.echo:
            used = packet.rstrip(b"\x00") or packet[:1]
            print("would send:", used.hex(" "))

    def close(self) -> None:
        pass


class HE68Lite:
    """Applies a KeyboardState (or parts of it) to the keyboard."""

    def __init__(self, transport=None, state: KeyboardState | None = None):
        self.transport = transport if transport is not None else UsbTransport()
        self.state = state if state is not None else KeyboardState.load()

    # context manager so the kernel driver is always reattached
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self.transport.close()

    def send_packets(self, packets, progress: Callable[[int, int], None] | None = None):
        total = len(packets)
        for i, packet in enumerate(packets):
            self.transport.send(packet)
            if progress:
                progress(i + 1, total)
            if i + 1 < total:
                time.sleep(PACKET_GAP_S)

    # --- lighting ------------------------------------------------------
    def apply_lighting(self) -> None:
        s = self.state
        self.transport.send(protocol.lighting_packet(s.mode, s.speed, s.brightness,
                                                     s.rainbow, s.color))

    def set_mode(self, mode_id: int) -> None:
        self.state.mode = mode_id
        self.apply_lighting()

    def set_color(self, r: int, g: int, b: int) -> None:
        self.state.color = tuple(protocol.clamp(int(c), 0, 255) for c in (r, g, b))
        self.state.rainbow = False
        self.apply_lighting()

    def set_rainbow(self, enable: bool = True) -> None:
        self.state.rainbow = enable
        self.apply_lighting()

    def set_brightness(self, level: int) -> None:
        self.state.brightness = protocol.clamp(int(level), 0, 4)
        self.apply_lighting()

    def set_speed(self, level: int) -> None:
        self.state.speed = protocol.clamp(int(level), 0, 4)
        self.apply_lighting()

    # --- per-key RGB (experimental) -------------------------------------
    def apply_key_colors(self) -> None:
        colors = {KEYS[name]: rgb for name, rgb in self.state.key_colors.items()}
        self.send_packets(protocol.per_key_rgb_packets(colors))

    # --- actuation -----------------------------------------------------
    def set_key_actuation(self, key_name: str, distance_mm: float) -> float:
        key_name = str(key_name).lower()
        if key_name not in KEYS:
            raise KeyError(f"invalid key name: {key_name}")
        mm = protocol.clamp_actuation(distance_mm)
        self.send_packets(protocol.actuation_packets(KEYS[key_name], mm))
        self.state.actuations[key_name] = mm
        return mm

    def set_actuations(self, values: dict[str, float],
                       progress: Callable[[int, int], None] | None = None) -> None:
        """Send several keys in one go (2 reports per key)."""
        packets = []
        for name, mm in values.items():
            if name not in KEYS:
                raise KeyError(f"invalid key name: {name}")
            packets += protocol.actuation_packets(KEYS[name], mm)
        self.send_packets(packets, progress)
        for name, mm in values.items():
            self.state.actuations[name] = protocol.clamp_actuation(mm)

    def set_all_actuation(self, distance_mm: float, progress=None) -> None:
        self.set_actuations({name: distance_mm for name in KEYS}, progress)

    # --- everything ----------------------------------------------------
    def apply_state(self, state: KeyboardState, actuation=True, progress=None) -> None:
        """Apply a full state, e.g. a preset."""
        self.state = state.copy()
        if self.state.per_key:
            self.apply_key_colors()
        else:
            self.apply_lighting()
        if actuation:
            self.set_actuations(dict(self.state.actuations), progress)
