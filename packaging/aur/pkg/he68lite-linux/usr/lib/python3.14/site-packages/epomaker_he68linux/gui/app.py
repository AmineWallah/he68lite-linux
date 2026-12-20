"""GTK4 configurator for the Epomaker HE68 Lite.

Run: he68lite-gui            (or: python3 main.py --gui)
     he68lite-gui --demo     (no keyboard needed, nothing is sent)
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from .. import protocol  # noqa: E402
from .. import state as st  # noqa: E402
from ..device import (DeviceNotFound, DevicePermissionError, FakeTransport,  # noqa: E402
                      HE68Lite, UsbTransport)
from ..layout import KEYS, MODES, UNTESTED_MODES, mode_display_name  # noqa: E402
from .color_wheel import ColorWheel  # noqa: E402
from .switch_view import SwitchView  # noqa: E402
from .keyboard_view import (VIEW_ACTUATION, VIEW_LIGHTING, KeyboardView,  # noqa: E402
                            actuation_color, rounded_rect)
from .worker import DeviceWorker  # noqa: E402

APP_ID = "io.github.aminewallah.HE68Lite"
PER_KEY = "per_key"

MODE_ENTRIES = (
    [(mode_display_name(v), v) for v in MODES.values()]
    + [(mode_display_name(v) + " (untested)", v) for v in UNTESTED_MODES.values()]
    + [("Per-key colors (experimental)", PER_KEY)]
)

QUICK_COLORS = [(255, 0, 0), (255, 96, 0), (255, 200, 0), (0, 220, 60), (0, 200, 255),
                (0, 64, 255), (140, 0, 255), (255, 0, 170), (255, 255, 255)]

CSS = """
.section-title { font-weight: bold; font-size: 0.78em; opacity: 0.55; }
.panel { background-color: alpha(currentColor, 0.05); border-radius: 12px; padding: 16px; }
.swatch { min-width: 24px; min-height: 24px; padding: 0; border-radius: 999px;
          border: 1px solid alpha(black, 0.25); box-shadow: none; }
.swatch:hover { border: 2px solid alpha(currentColor, 0.7); }
.hint { opacity: 0.65; font-size: 0.88em; }
.mono { font-family: monospace; }
.app-title { font-weight: bold; }
.app-subtitle { font-size: 0.82em; opacity: 0.75; }
""" + "".join(
    f".sw-{i} {{ background: rgb({r},{g},{b}); }}\n" for i, (r, g, b) in enumerate(QUICK_COLORS))


def section(title: str) -> Gtk.Label:
    label = Gtk.Label(label=title.upper(), xalign=0)
    label.add_css_class("section-title")
    return label


def hint(text: str = "") -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0, wrap=True)
    label.add_css_class("hint")
    return label


def linked(*widgets) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    box.add_css_class("linked")
    for w in widgets:
        box.append(w)
    return box


def scale(lo, hi, step, marks=None, digits=0) -> Gtk.Scale:
    s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
    s.set_digits(digits)
    s.set_draw_value(False)
    s.set_hexpand(True)
    for value, text in (marks or []):
        s.add_mark(value, Gtk.PositionType.BOTTOM, text)
    return s


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, demo: bool = False):
        super().__init__(application=app, title="HE68 Lite")
        self.set_default_size(1180, 800)
        self.demo = demo
        self.state = st.KeyboardState.load()
        self.kb: HE68Lite | None = None
        self.online = False
        self._updating = False
        self._save_source = 0
        self._job = 0
        self._rgb = tuple(self.state.color)
        self.worker = DeviceWorker(self._on_device_error)

        self._build_ui()
        self._connect_device()
        self._refresh_presets()
        self._sync_widgets()
        self.connect("close-request", self._on_close)

    # ================================================================ UI
    def _build_ui(self):
        # header bar
        header = Gtk.HeaderBar()
        self.set_titlebar(header)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        t = Gtk.Label(label="Epomaker HE68 Lite")
        t.add_css_class("app-title")
        self.conn_label = Gtk.Label()
        self.conn_label.add_css_class("app-subtitle")
        title_box.append(t)
        title_box.append(self.conn_label)
        header.set_title_widget(title_box)

        self.preset_model = Gtk.StringList()
        self.preset_dd = Gtk.DropDown(model=self.preset_model)
        self.preset_dd.set_tooltip_text("Saved presets")
        self.preset_apply = Gtk.Button(icon_name="document-open-symbolic",
                                       tooltip_text="Apply preset to the keyboard")
        self.preset_save = Gtk.Button(icon_name="document-save-as-symbolic",
                                      tooltip_text="Save current settings as a preset…")
        self.preset_delete = Gtk.Button(icon_name="user-trash-symbolic",
                                        tooltip_text="Delete preset")
        self.preset_apply.connect("clicked", self._on_preset_apply)
        self.preset_save.connect("clicked", self._on_preset_save)
        self.preset_delete.connect("clicked", self._on_preset_delete)
        header.pack_start(linked(self.preset_dd, self.preset_apply, self.preset_save,
                                 self.preset_delete))

        reconnect = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reconnect keyboard")
        reconnect.connect("clicked", lambda *_: self._connect_device())
        header.pack_end(reconnect)

        # body
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                       margin_top=14, margin_bottom=12, margin_start=18, margin_end=18)
        self.set_child(root)

        top = Gtk.Box(spacing=12)
        self.btn_lighting = Gtk.ToggleButton(label="Lighting", active=True)
        self.btn_actuation = Gtk.ToggleButton(label="Actuation", group=self.btn_lighting)
        self.btn_lighting.connect("toggled", self._on_view_toggled)
        top.append(linked(self.btn_lighting, self.btn_actuation))
        top.append(Gtk.Box(hexpand=True))
        self.sel_label = hint()
        self.sel_label.set_wrap(False)
        top.append(self.sel_label)
        b_all, b_none, b_inv = (Gtk.Button(label=x) for x in ("All", "None", "Invert"))
        b_all.connect("clicked", lambda *_: self.kview.set_selection(KEYS))
        b_none.connect("clicked", lambda *_: self.kview.set_selection(()))
        b_inv.connect("clicked",
                      lambda *_: self.kview.set_selection(set(KEYS) - self.kview.selected))
        top.append(linked(b_all, b_none, b_inv))
        root.append(top)

        self.kview = KeyboardView(self.state)
        self.kview.set_size_request(-1, 300)
        self.kview.connect("selection-changed", self._on_selection_changed)
        root.append(self.kview)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                               vhomogeneous=False)
        self.stack.add_named(self._build_lighting_page(), VIEW_LIGHTING)
        self.stack.add_named(self._build_actuation_page(), VIEW_ACTUATION)
        root.append(self.stack)

        bottom = Gtk.Box(spacing=12)
        self.status_label = hint()
        self.status_label.set_hexpand(True)
        self.progress = Gtk.ProgressBar(visible=False, valign=Gtk.Align.CENTER)
        self.progress.set_size_request(220, -1)
        bottom.append(self.status_label)
        bottom.append(self.progress)
        root.append(bottom)

        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut(
            trigger=Gtk.ShortcutTrigger.parse_string("<Control>a"),
            action=Gtk.CallbackAction.new(lambda *a: self.kview.set_selection(KEYS) or True)))
        keys.add_shortcut(Gtk.Shortcut(
            trigger=Gtk.ShortcutTrigger.parse_string("Escape"),
            action=Gtk.CallbackAction.new(lambda *a: self.kview.set_selection(()) or True)))
        self.add_controller(keys)

    def _build_lighting_page(self) -> Gtk.Widget:
        page = Gtk.Box(spacing=16)

        # --- color panel
        color = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        color.add_css_class("panel")
        color.append(section("Color"))
        self.target_label = hint()
        color.append(self.target_label)

        row = Gtk.Box(spacing=18)
        self.wheel = ColorWheel(210)
        self.wheel.connect("changed", self._on_wheel_changed)
        row.append(self.wheel)

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        self.preview = Gtk.DrawingArea(content_width=170, content_height=56)
        self.preview.set_draw_func(self._draw_preview)
        side.append(self.preview)
        self.hex_entry = Gtk.Entry(width_chars=9, max_length=7, placeholder_text="#rrggbb")
        self.hex_entry.add_css_class("mono")
        self.hex_entry.connect("activate", self._on_hex_activate)
        side.append(self.hex_entry)
        self.rgb_label = hint()
        self.rgb_label.add_css_class("mono")
        side.append(self.rgb_label)
        side.append(Gtk.Label(label="Value", xalign=0))
        self.value_scale = scale(0, 100, 1)
        self.value_scale.set_hexpand(False)
        self.value_scale.set_size_request(170, -1)
        self.value_scale.connect("value-changed", self._on_value_changed)
        side.append(self.value_scale)
        row.append(side)
        color.append(row)

        swatches = Gtk.Box(spacing=6)
        for i, rgb in enumerate(QUICK_COLORS):
            b = Gtk.Button(tooltip_text="#%02x%02x%02x" % rgb)
            b.add_css_class("swatch")
            b.add_css_class(f"sw-{i}")
            b.connect("clicked", self._on_swatch, rgb)
            swatches.append(b)
        color.append(swatches)
        page.append(color)

        # --- effect panel
        effect = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True)
        effect.add_css_class("panel")
        effect.append(section("Effect"))
        grid = Gtk.Grid(column_spacing=16, row_spacing=14)

        self.mode_dd = Gtk.DropDown.new_from_strings([label for label, _ in MODE_ENTRIES])
        self.mode_dd.connect("notify::selected", self._on_mode_changed)
        self.speed_scale = scale(0, 4, 1, [(i, str(i)) for i in range(5)])
        self.speed_scale.connect("value-changed", self._on_speed_changed)
        self.bright_scale = scale(0, 4, 1, [(0, "off"), (1, "1"), (2, "2"), (3, "3"), (4, "max")])
        self.bright_scale.connect("value-changed", self._on_brightness_changed)
        self.rainbow_switch = Gtk.Switch(halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        self.rainbow_switch.connect("notify::active", self._on_rainbow_changed)

        for r, (text, widget) in enumerate([("Mode", self.mode_dd), ("Speed", self.speed_scale),
                                            ("Brightness", self.bright_scale),
                                            ("Rainbow", self.rainbow_switch)]):
            grid.attach(Gtk.Label(label=text, xalign=0), 0, r, 1, 1)
            grid.attach(widget, 1, r, 1, 1)
        effect.append(grid)

        self.perkey_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        fill_all = Gtk.Button(label="Fill all keys with this color", halign=Gtk.Align.START)
        fill_all.connect("clicked", self._on_fill_all)
        self.perkey_box.append(fill_all)
        effect.append(self.perkey_box)
        page.append(effect)
        return page

    def _build_actuation_page(self) -> Gtk.Widget:
        page = Gtk.Box(spacing=16)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        panel.add_css_class("panel")
        panel.append(section("Actuation point"))
        self.act_label = hint()
        panel.append(self.act_label)

        row = Gtk.Box(spacing=12)
        lo, hi = protocol.ACTUATION_MIN_MM, protocol.ACTUATION_MAX_MM
        self.act_scale = scale(lo, hi, 0.05, [(lo, f"{lo}"), (1.0, "1.0"), (2.0, "2.0"),
                                              (hi, f"{hi} mm")], digits=2)
        self.act_spin = Gtk.SpinButton.new_with_range(lo, hi, 0.05)
        self.act_spin.set_digits(2)
        self.act_spin.set_valign(Gtk.Align.START)
        self.act_scale.get_adjustment().bind_property(
            "value", self.act_spin.get_adjustment(), "value",
            GObject.BindingFlags.BIDIRECTIONAL
            | GObject.BindingFlags.SYNC_CREATE)
        self.act_scale.set_value(st.DEFAULT_ACTUATION_MM)
        self.act_scale.connect("value-changed",
                               lambda s: self.switch_view.set_depth(s.get_value()))
        row.append(self.act_scale)
        row.append(self.act_spin)
        panel.append(row)

        buttons = Gtk.Box(spacing=8)
        self.act_apply = Gtk.Button(label="Apply to selected")
        self.act_apply.add_css_class("suggested-action")
        self.act_apply.connect("clicked", self._on_act_apply_selected)
        apply_all = Gtk.Button(label="Apply to all keys")
        apply_all.connect("clicked", self._on_act_apply_all)
        reset = Gtk.Button(label=f"Reset all to {st.DEFAULT_ACTUATION_MM:.1f} mm")
        reset.connect("clicked", self._on_act_reset)
        for b in (self.act_apply, apply_all, reset):
            buttons.append(b)
        panel.append(buttons)
        page.append(panel)

        legend = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        legend.add_css_class("panel")
        legend.set_size_request(360, -1)
        legend.append(section("Switch travel"))
        self.switch_view = SwitchView()
        legend.append(self.switch_view)
        ramp = Gtk.DrawingArea(content_height=16, hexpand=True)
        ramp.set_draw_func(self._draw_ramp)
        legend.append(ramp)
        ends = Gtk.Box()
        ends.append(hint(f"{lo} mm · hair trigger"))
        ends.append(Gtk.Box(hexpand=True))
        ends.append(hint(f"{hi} mm · deep"))
        legend.append(ends)
        legend.append(hint("Known issue: some keys don't take the new actuation point yet."))
        page.append(legend)
        return page

    # ============================================================ drawing
    def _draw_preview(self, area, cr, w, h):
        rounded_rect(cr, 0.5, 0.5, w - 1, h - 1, 10)
        cr.set_source_rgb(*(c / 255 for c in self._rgb))
        cr.fill_preserve()
        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.set_line_width(1)
        cr.stroke()

    def _draw_ramp(self, area, cr, w, h):
        lo, hi = protocol.ACTUATION_MIN_MM, protocol.ACTUATION_MAX_MM
        steps = max(1, w)
        for i in range(steps):
            cr.set_source_rgb(*actuation_color(lo + (hi - lo) * i / steps))
            cr.rectangle(i, 0, 1.5, h)
            cr.fill()

    # ============================================================ device
    def _connect_device(self):
        self.worker.clear()
        if self.kb is not None:
            kb, self.kb = self.kb, None
            self.worker.submit("close", kb.close)
        message = None
        transport = None
        if self.demo:
            message = "Demo"
        else:
            try:
                transport = UsbTransport()
            except DevicePermissionError:
                message = "No USB permission (udev rule missing)"
            except DeviceNotFound:
                message = "Not found"
            except Exception as e:  # noqa: BLE001
                message = f"USB error: {e}"
        self.online = transport is not None
        self.kb = HE68Lite(transport or FakeTransport(), self.state)
        self._set_connection(message)

    def _set_connection(self, message=None):
        if self.online:
            text, color = "Connected", "#2ec27e"
        else:
            text, color = message or "Offline", "#e5a50a" if self.demo else "#e01b24"
        self.conn_label.set_markup(f"<span foreground='{color}'>●</span> {text}")

    def _on_device_error(self, error):
        self.online = False
        self.kb = HE68Lite(FakeTransport(), self.state)
        self._set_connection("Disconnected")
        self.progress.set_visible(False)

    def _send(self, key, packets, done=None, progress=False):
        kb = self.kb
        if progress:
            self.progress.set_fraction(0)
            self.progress.set_visible(True)

            def report(i, total):
                GLib.idle_add(self._set_progress, i / total)
            fn = lambda: kb.send_packets(packets, report)  # noqa: E731
        else:
            fn = lambda: kb.send_packets(packets)  # noqa: E731
        self.worker.submit(key, fn, done)

    def _set_progress(self, fraction):
        self.progress.set_fraction(fraction)
        if fraction >= 1:
            GLib.timeout_add(600, lambda: self.progress.set_visible(False) or False)
        return False

    def _push_lighting(self):
        s = self.state
        if s.per_key:
            packets = protocol.per_key_rgb_packets(
                {KEYS[n]: c for n, c in s.key_colors.items()})
        else:
            packets = [protocol.lighting_packet(s.mode, s.speed, s.brightness, s.rainbow,
                                                s.color)]
        self._send("lighting", packets)  # same key: only the latest lighting is sent
        self.kview.queue_draw()
        self._schedule_save()

    def _push_actuations(self, values: dict[str, float], done_message: str):
        packets = []
        for name, mm in values.items():
            mm = protocol.clamp_actuation(mm)
            self.state.actuations[name] = mm
            packets += protocol.actuation_packets(KEYS[name], mm)
        self._job += 1
        self._send(f"actuation-{self._job}", packets,
                   done=lambda: self._status(done_message), progress=len(packets) > 4)
        self.kview.queue_draw()
        self._update_actuation_label()
        self._schedule_save()

    # ============================================================ state <-> widgets
    def _sync_widgets(self):
        s = self.state
        self._updating = True
        try:
            target = PER_KEY if s.per_key else s.mode
            index = next((i for i, (_, v) in enumerate(MODE_ENTRIES) if v == target), 0)
            self.mode_dd.set_selected(index)
            self.speed_scale.set_value(s.speed)
            self.bright_scale.set_value(s.brightness)
            self.rainbow_switch.set_active(s.rainbow)
            self._show_color(s.color)
        finally:
            self._updating = False
        self.kview.set_state(s)
        self._update_sensitivity()
        self._on_selection_changed(self.kview)

    def _show_color(self, rgb, move_wheel=True):
        self._rgb = tuple(rgb)
        was = self._updating
        self._updating = True
        try:
            if move_wheel:
                self.wheel.set_rgb(rgb)
                self.value_scale.set_value(round(self.wheel.v * 100))
            self.hex_entry.set_text("#%02x%02x%02x" % self._rgb)
            self.rgb_label.set_text("R %3d  G %3d  B %3d" % self._rgb)
        finally:
            self._updating = was
        self.preview.queue_draw()

    def _update_sensitivity(self):
        per_key = self.state.per_key
        self.speed_scale.set_sensitive(not per_key)
        self.rainbow_switch.set_sensitive(not per_key)
        self.perkey_box.set_visible(per_key)
        self._update_target_label()

    def _update_target_label(self):
        n = len(self.kview.selected)
        if not self.state.per_key:
            text = "Editing the effect color"
            if self.state.rainbow:
                text += " (rainbow is on, so the color is ignored)"
        elif n == 0:
            text = "Per-key mode: select keys above to paint them"
        else:
            text = f"Painting {n} selected key{'s' if n != 1 else ''}"
        self.target_label.set_text(text)

    def _update_actuation_label(self):
        sel = self.kview.selected
        if not sel:
            self.act_label.set_text("No keys selected")
            self.act_apply.set_sensitive(False)
            self.switch_view.set_current(None)
            return
        self.act_apply.set_sensitive(True)
        values = sorted({self.state.actuations[n] for n in sel})
        names = ", ".join(sorted(n.upper() for n in sel)) if len(sel) <= 6 else f"{len(sel)} keys"
        self.switch_view.set_current(values[0] if len(values) == 1 else None)
        if len(values) == 1:
            self.act_label.set_text(f"{names}: currently {values[0]:.2f} mm")
        else:
            self.act_label.set_text(f"{names}: mixed, {values[0]:.2f} to {values[-1]:.2f} mm")

    def _status(self, text):
        self.status_label.set_text(text)
        return False

    def _schedule_save(self):
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(700, self._save_now)

    def _save_now(self):
        self._save_source = 0
        try:
            self.state.save()
        except OSError as e:
            self._status(f"Could not save settings: {e}")
        return False

    # ============================================================ handlers
    def _on_view_toggled(self, button):
        view = VIEW_LIGHTING if self.btn_lighting.get_active() else VIEW_ACTUATION
        self.stack.set_visible_child_name(view)
        self.kview.set_view(view)

    def _on_selection_changed(self, view):
        sel = self.kview.selected
        n = len(sel)
        self.sel_label.set_text("No keys selected" if n == 0 else
                                f"{n} key{'s' if n != 1 else ''} selected")
        # show the color of a single selected key so it can be tweaked
        if self.state.per_key and n == 1:
            self._show_color(self.state.key_colors[next(iter(sel))])
        # preload the actuation slider when all selected keys share a value
        values = {self.state.actuations[k] for k in sel}
        if len(values) == 1:
            self.act_scale.set_value(values.pop())
        self._update_target_label()
        self._update_actuation_label()

    def _apply_color(self, rgb):
        self._show_color(rgb, move_wheel=False)
        s = self.state
        if s.per_key:
            if not self.kview.selected:
                self._status("Select keys to paint them with this color")
                return
            for name in self.kview.selected:
                s.key_colors[name] = tuple(rgb)
        else:
            s.color = tuple(rgb)
            if s.rainbow:
                s.rainbow = False
                self._updating = True
                self.rainbow_switch.set_active(False)
                self._updating = False
                self._update_target_label()
        self._push_lighting()

    def _on_wheel_changed(self, wheel):
        if self._updating:
            return
        self._apply_color(wheel.get_rgb())

    def _on_value_changed(self, scale_):
        if self._updating:
            return
        self.wheel.set_value(scale_.get_value() / 100)  # emits "changed"

    def _on_hex_activate(self, entry):
        text = entry.get_text().strip().lstrip("#")
        try:
            if len(text) == 3:
                text = "".join(c * 2 for c in text)
            rgb = tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
            if len(text) != 6:
                raise ValueError
        except ValueError:
            self._status("Colors look like #ff0080")
            return
        self._show_color(rgb)
        self._apply_color(rgb)

    def _on_swatch(self, button, rgb):
        self._show_color(rgb)
        self._apply_color(rgb)

    def _on_fill_all(self, button):
        for name in KEYS:
            self.state.key_colors[name] = tuple(self._rgb)
        self._push_lighting()

    def _on_mode_changed(self, dd, _pspec):
        if self._updating:
            return
        _, value = MODE_ENTRIES[dd.get_selected()]
        if value == PER_KEY:
            self.state.per_key = True
        else:
            self.state.per_key = False
            self.state.mode = value
            self._show_color(self.state.color)
        self._update_sensitivity()
        self._push_lighting()

    def _on_speed_changed(self, s):
        if not self._updating:
            self.state.speed = int(round(s.get_value()))
            self._push_lighting()

    def _on_brightness_changed(self, s):
        if not self._updating:
            self.state.brightness = int(round(s.get_value()))
            self._push_lighting()

    def _on_rainbow_changed(self, switch, _pspec):
        if not self._updating:
            self.state.rainbow = switch.get_active()
            self._update_target_label()
            self._push_lighting()

    def _on_act_apply_selected(self, button):
        sel = sorted(self.kview.selected)
        if not sel:
            return
        mm = protocol.clamp_actuation(self.act_spin.get_value())
        self._push_actuations({n: mm for n in sel},
                              f"Set {len(sel)} key{'s' if len(sel) != 1 else ''} to {mm:.2f} mm")

    def _on_act_apply_all(self, button):
        mm = protocol.clamp_actuation(self.act_spin.get_value())
        self._push_actuations({n: mm for n in KEYS}, f"Set all keys to {mm:.2f} mm")

    def _on_act_reset(self, button):
        self.act_scale.set_value(st.DEFAULT_ACTUATION_MM)
        self._push_actuations({n: st.DEFAULT_ACTUATION_MM for n in KEYS},
                              f"Reset all keys to {st.DEFAULT_ACTUATION_MM:.2f} mm")

    # ============================================================ presets
    def _refresh_presets(self, select: str | None = None):
        names = st.list_presets()
        self.preset_model.splice(0, self.preset_model.get_n_items(), names or ["No presets"])
        has = bool(names)
        self.preset_dd.set_sensitive(has)
        self.preset_apply.set_sensitive(has)
        self.preset_delete.set_sensitive(has)
        if select in names:
            self.preset_dd.set_selected(names.index(select))

    def _selected_preset(self):
        if not st.list_presets():
            return None
        item = self.preset_dd.get_selected_item()
        return item.get_string() if item else None

    def _on_preset_apply(self, button):
        name = self._selected_preset()
        if not name:
            return
        try:
            new = st.load_preset(name)
        except (OSError, ValueError) as e:
            self._status(f"Could not load '{name}': {e}")
            return
        for f in dataclasses.fields(st.KeyboardState):  # update in place: views share it
            setattr(self.state, f.name, getattr(new, f.name))
        self._sync_widgets()
        self._push_lighting()
        self._push_actuations(dict(self.state.actuations), f"Applied preset '{name}'")

    def _on_preset_save(self, button):
        dialog = Gtk.Window(title="Save preset", transient_for=self, modal=True,
                            resizable=False, default_width=360)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=18,
                      margin_bottom=18, margin_start=18, margin_end=18)
        box.append(Gtk.Label(label="Save the current lighting, key colors and actuation "
                                   "points as:", xalign=0, wrap=True))
        entry = Gtk.Entry(placeholder_text="Preset name", activates_default=True)
        current = self._selected_preset()
        if current:
            entry.set_text(current)
        box.append(entry)
        error = hint()
        box.append(error)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Cancel")
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        buttons.append(cancel)
        buttons.append(save)
        box.append(buttons)
        dialog.set_child(box)
        dialog.set_default_widget(save)

        def do_save(*_):
            name = entry.get_text().strip()
            try:
                existed = name in st.list_presets()
                st.save_preset(name, self.state)
            except (ValueError, OSError) as e:
                error.set_text(str(e))
                return
            self._refresh_presets(select=name)
            self._status(f"{'Updated' if existed else 'Saved'} preset '{name}'")
            dialog.close()

        save.connect("clicked", do_save)
        cancel.connect("clicked", lambda *_: dialog.close())
        dialog.present()
        entry.grab_focus()

    def _on_preset_delete(self, button):
        name = self._selected_preset()
        if not name:
            return

        def delete():
            st.delete_preset(name)
            self._refresh_presets()
            self._status(f"Deleted preset '{name}'")

        if not hasattr(Gtk, "AlertDialog"):  # GTK < 4.10
            delete()
            return
        alert = Gtk.AlertDialog(message=f"Delete preset '{name}'?",
                                detail="This can't be undone.", buttons=["Cancel", "Delete"],
                                cancel_button=0, default_button=0)

        def on_choice(dialog, result):
            try:
                if dialog.choose_finish(result) == 1:
                    delete()
            except GLib.Error:
                pass
        alert.choose(self, None, on_choice)

    # ============================================================ shutdown
    def _on_close(self, *_):
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
        self._save_now()
        kb = self.kb
        if kb is not None:
            self.worker.submit("close", kb.close)
        self.worker.stop()
        return False


class HE68App(Gtk.Application):
    def __init__(self, demo: bool = False):
        flags = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", Gio.ApplicationFlags.FLAGS_NONE)
        super().__init__(application_id=APP_ID, flags=flags)
        self.demo = demo

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        if hasattr(provider, "load_from_string"):  # GTK >= 4.12
            provider.load_from_string(CSS)
        else:
            provider.load_from_data(CSS, -1)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        win = self.get_active_window() or MainWindow(self, self.demo)
        win.present()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="he68lite-gui", description="HE68 Lite configurator")
    parser.add_argument("--demo", action="store_true", help="run without a keyboard")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if os.geteuid() == 0:
        print("Note: running a GTK app as root is not recommended; install the udev rule "
              "instead (see README).", file=sys.stderr)
    return HE68App(args.demo).run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
