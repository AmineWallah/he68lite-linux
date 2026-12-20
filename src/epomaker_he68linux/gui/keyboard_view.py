"""Drawn HE68 Lite keyboard with per-key selection.

Click: select one key.  Ctrl+click: toggle.  Shift+click: add.
Drag: rubber-band selection (with Ctrl/Shift it adds to the selection).
"""

from __future__ import annotations

import colorsys
import math

from gi.repository import Gdk, GObject, Gtk, Pango, PangoCairo

from ..layout import LAYOUT, LAYOUT_HEIGHT_U, LAYOUT_WIDTH_U
from ..protocol import ACTUATION_MAX_MM, ACTUATION_MIN_MM
from ..state import KeyboardState

VIEW_LIGHTING = "lighting"
VIEW_ACTUATION = "actuation"

CASE = (0.905, 0.905, 0.895)
CASE_EDGE = (0.78, 0.78, 0.77)
KEY_SIDE = (0.84, 0.84, 0.83)
KEY_FACE = (0.985, 0.985, 0.98)
LEGEND = (0.25, 0.25, 0.27)
ACCENT = (0.21, 0.52, 0.89)

# actuation color ramp: short travel = warm, the 2.0 mm default = neutral, deep = cool
def _t(mm):
    return (mm - ACTUATION_MIN_MM) / (ACTUATION_MAX_MM - ACTUATION_MIN_MM)


RAMP = [(0.0, (0.90, 0.30, 0.05)), (_t(1.0), (0.97, 0.80, 0.20)),
        (_t(2.0), (0.80, 0.80, 0.79)), (1.0, (0.21, 0.52, 0.89))]


def actuation_color(mm: float) -> tuple[float, float, float]:
    t = (mm - ACTUATION_MIN_MM) / (ACTUATION_MAX_MM - ACTUATION_MIN_MM)
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(RAMP, RAMP[1:]):
        if t <= t1:
            f = (t - t0) / (t1 - t0)
            return tuple(a + (b - a) * f for a, b in zip(c0, c1))
    return RAMP[-1][1]


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


def rounded_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class KeyboardView(Gtk.DrawingArea):
    __gsignals__ = {"selection-changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, state: KeyboardState):
        super().__init__()
        self.state = state
        self.view = VIEW_LIGHTING
        self.selected: set[str] = set()
        self.hover: str | None = None
        self._rects: list = []
        self._band = None
        self._press = None
        self._base_selection: set[str] = set()
        self._mods = (False, False)

        self.set_content_width(960)
        self.set_content_height(320)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self._draw)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self._on_tooltip)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", lambda *_: self._set_hover(None))
        self.add_controller(motion)

    # --- public API ----------------------------------------------------
    def set_state(self, state: KeyboardState) -> None:
        self.state = state
        self.queue_draw()

    def set_view(self, view: str) -> None:
        self.view = view
        self.queue_draw()

    def set_selection(self, names) -> None:
        names = set(names)
        if names != self.selected:
            self.selected = names
            self.queue_draw()
            self.emit("selection-changed")

    # --- geometry ------------------------------------------------------
    def _layout(self, width, height):
        pad_u = 0.35
        unit = min(width / (LAYOUT_WIDTH_U + 2 * pad_u), height / (LAYOUT_HEIGHT_U + 2 * pad_u))
        ox = (width - unit * LAYOUT_WIDTH_U) / 2
        oy = (height - unit * LAYOUT_HEIGHT_U) / 2
        gap = unit * 0.06
        rects = [(k, ox + k.x * unit + gap, oy + k.y * unit + gap,
                  k.w * unit - 2 * gap, unit - 2 * gap) for k in LAYOUT]
        return unit, ox, oy, rects

    def _hit(self, x, y):
        for key, kx, ky, kw, kh in self._rects:
            if kx <= x <= kx + kw and ky <= y <= ky + kh:
                return key.name
        return None

    def _keys_in(self, x0, y0, x1, y1):
        lx, hx, ly, hy = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        return {k.name for k, kx, ky, kw, kh in self._rects
                if kx < hx and kx + kw > lx and ky < hy and ky + kh > ly}

    # --- input ---------------------------------------------------------
    @staticmethod
    def _modifiers(gesture):
        state = gesture.get_current_event_state()
        return (bool(state & Gdk.ModifierType.CONTROL_MASK),
                bool(state & Gdk.ModifierType.SHIFT_MASK))

    def _on_drag_begin(self, gesture, x, y):
        self._press = (x, y)
        self._band = None
        ctrl, shift = self._modifiers(gesture)
        self._mods = (ctrl, shift)
        self._base_selection = set(self.selected) if (ctrl or shift) else set()

    def _on_drag_update(self, gesture, dx, dy):
        if self._press is None:
            return
        if self._band is None and math.hypot(dx, dy) < 5:
            return
        x0, y0 = self._press
        self._band = (x0, y0, x0 + dx, y0 + dy)
        new = self._base_selection | self._keys_in(*self._band)
        if new != self.selected:
            self.selected = new
            self.emit("selection-changed")
        self.queue_draw()

    def _on_drag_end(self, gesture, dx, dy):
        if self._press is None:
            return
        if self._band is None:  # it was a click
            key = self._hit(*self._press)
            ctrl, shift = self._mods
            if key is None:
                if not (ctrl or shift):
                    self.set_selection(set())
            elif ctrl:
                self.set_selection(self.selected ^ {key})
            elif shift:
                self.set_selection(self.selected | {key})
            else:
                self.set_selection({key})
        self._band = None
        self._press = None
        self.queue_draw()

    def _set_hover(self, name):
        if name != self.hover:
            self.hover = name
            self.queue_draw()

    def _on_motion(self, controller, x, y):
        self._set_hover(self._hit(x, y))

    def _on_tooltip(self, widget, x, y, keyboard_mode, tooltip):
        name = self._hit(x, y)
        if not name:
            return False
        key = next(k for k in LAYOUT if k.name == name)
        r, g, b = self.state.key_colors[name]
        tooltip.set_text(f"{name}  (id {key.key_id:#04x})\n"
                         f"actuation {self.state.actuations[name]:.2f} mm\n"
                         f"key color #{r:02x}{g:02x}{b:02x}")
        return True

    # --- drawing -------------------------------------------------------
    def _led_color(self, key):
        """What the LED under this key shows in the preview, or None if off."""
        s = self.state
        if s.brightness == 0:
            return None
        if s.per_key:
            return tuple(c / 255 for c in s.key_colors[key.name])
        if s.rainbow:
            return colorsys.hsv_to_rgb(((key.x + key.w / 2) / LAYOUT_WIDTH_U) % 1.0, 0.85, 1.0)
        return tuple(c / 255 for c in s.color)

    def _draw(self, area, cr, width, height):
        unit, ox, oy, self._rects = self._layout(width, height)

        # case
        m = unit * 0.22
        rounded_rect(cr, ox - m, oy - m, unit * LAYOUT_WIDTH_U + 2 * m,
                     unit * LAYOUT_HEIGHT_U + 2 * m, unit * 0.3)
        cr.set_source_rgb(*CASE)
        cr.fill_preserve()
        cr.set_source_rgb(*CASE_EDGE)
        cr.set_line_width(1.2)
        cr.stroke()

        layout = PangoCairo.create_layout(cr)
        brightness = self.state.brightness / 4

        for key, x, y, w, h in self._rects:
            selected = key.name in self.selected
            hovered = key.name == self.hover
            radius = unit * 0.1

            # keycap body (sides) — tinted by the LED in the lighting view
            side = KEY_SIDE
            face = KEY_FACE
            led = self._led_color(key) if self.view == VIEW_LIGHTING else None
            if led is not None:
                side = mix(KEY_SIDE, led, 0.25 + 0.40 * brightness)
                face = mix(KEY_FACE, led, 0.03 + 0.07 * brightness)
            elif self.view == VIEW_ACTUATION:
                c = actuation_color(self.state.actuations[key.name])
                side = mix(KEY_SIDE, c, 0.75)
                face = mix(KEY_FACE, c, 0.30)
            if hovered:
                face = mix(face, (1, 1, 1), 0.5)

            rounded_rect(cr, x, y, w, h, radius)
            cr.set_source_rgb(*side)
            cr.fill()

            inset_x, inset_top, inset_bottom = unit * 0.09, unit * 0.05, unit * 0.15
            fx, fy, fw, fh = x + inset_x, y + inset_top, w - 2 * inset_x, h - inset_top - inset_bottom
            rounded_rect(cr, fx, fy, fw, fh, radius * 0.8)
            cr.set_source_rgb(*face)
            cr.fill_preserve()
            cr.set_source_rgba(0, 0, 0, 0.08)
            cr.set_line_width(1)
            cr.stroke()

            # legends
            self._text(cr, layout, key.label, fx + unit * 0.08, fy + unit * 0.05,
                       unit * 0.21, LEGEND, bold=False)
            if key.shift_label:
                self._text(cr, layout, key.shift_label, fx + unit * 0.38, fy + unit * 0.05,
                           unit * 0.21, mix(LEGEND, face, 0.4), bold=False)
            if self.view == VIEW_ACTUATION:
                txt = f"{self.state.actuations[key.name]:.2f}"
                self._text(cr, layout, txt, fx + fw / 2, fy + fh - unit * 0.06, unit * 0.2,
                           (0.1, 0.1, 0.12), bold=True, anchor="bottom-center")

            if selected:
                rounded_rect(cr, x - 1, y - 1, w + 2, h + 2, radius + 1)
                cr.set_source_rgba(*ACCENT, 0.07)
                cr.fill_preserve()
                cr.set_source_rgb(*ACCENT)
                cr.set_line_width(max(2.0, unit * 0.05))
                cr.stroke()

        if self._band:
            x0, y0, x1, y1 = self._band
            cr.rectangle(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
            cr.set_source_rgba(*ACCENT, 0.12)
            cr.fill_preserve()
            cr.set_source_rgba(*ACCENT, 0.8)
            cr.set_line_width(1)
            cr.stroke()

    @staticmethod
    def _text(cr, layout, text, x, y, size_px, color, bold=False, anchor="top-left"):
        if not text:
            return
        desc = Pango.FontDescription.from_string("Sans Bold" if bold else "Sans")
        desc.set_absolute_size(size_px * Pango.SCALE)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        tw, th = layout.get_pixel_size()
        if anchor == "bottom-center":
            x, y = x - tw / 2, y - th
        cr.move_to(x, y)
        cr.set_source_rgb(*color)
        PangoCairo.show_layout(cr, layout)
