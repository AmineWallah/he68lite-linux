"""HSV color wheel: hue = angle, saturation = distance from the center.
Value (darkness) is set from outside, e.g. by a slider under the wheel."""

from __future__ import annotations

import colorsys
import math

import cairo
from gi.repository import Gdk, GObject, Gtk

SEGMENTS = 96


class ColorWheel(Gtk.DrawingArea):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, size: int = 220):
        super().__init__()
        self.h, self.s, self.v = 0.0, 1.0, 1.0
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)
        self.set_cursor(Gdk.Cursor.new_from_name("crosshair"))
        self._origin = (0.0, 0.0)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_begin)
        drag.connect("drag-update", self._on_update)
        self.add_controller(drag)

    # --- public API ----------------------------------------------------
    def get_rgb(self) -> tuple[int, int, int]:
        r, g, b = colorsys.hsv_to_rgb(self.h, self.s, self.v)
        return (round(r * 255), round(g * 255), round(b * 255))

    def set_rgb(self, rgb, emit: bool = False) -> None:
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        if s > 0.001 and v > 0.001:  # keep the hue when the color is gray or black
            self.h = h
        if v > 0.001:
            self.s = s
        self.v = v
        self.queue_draw()
        if emit:
            self.emit("changed")

    def set_value(self, v: float, emit: bool = True) -> None:
        self.v = max(0.0, min(1.0, v))
        self.queue_draw()
        if emit:
            self.emit("changed")

    # --- input ---------------------------------------------------------
    def _geometry(self):
        w, h = self.get_width(), self.get_height()
        return w / 2, h / 2, max(10.0, min(w, h) / 2 - 10)

    def _pick(self, x: float, y: float) -> None:
        cx, cy, r = self._geometry()
        dx, dy = x - cx, cy - y
        self.h = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
        self.s = min(1.0, math.hypot(dx, dy) / r)
        self.queue_draw()
        self.emit("changed")

    def _on_begin(self, gesture, x, y):
        self._origin = (x, y)
        self._pick(x, y)

    def _on_update(self, gesture, dx, dy):
        self._pick(self._origin[0] + dx, self._origin[1] + dy)

    # --- drawing -------------------------------------------------------
    def _draw(self, area, cr, width, height):
        cx, cy, r = self._geometry()

        mesh = cairo.MeshPattern()
        outer = r / math.cos(math.pi / SEGMENTS) + 1  # cover the circle fully
        for i in range(SEGMENTS):
            a0 = 2 * math.pi * i / SEGMENTS
            a1 = 2 * math.pi * (i + 1) / SEGMENTS
            mesh.begin_patch()
            mesh.move_to(cx, cy)
            mesh.line_to(cx + outer * math.cos(a0), cy - outer * math.sin(a0))
            mesh.line_to(cx + outer * math.cos(a1), cy - outer * math.sin(a1))
            mesh.set_corner_color_rgb(0, 1, 1, 1)
            mesh.set_corner_color_rgb(1, *colorsys.hsv_to_rgb(i / SEGMENTS, 1, 1))
            mesh.set_corner_color_rgb(2, *colorsys.hsv_to_rgb((i + 1) / SEGMENTS, 1, 1))
            mesh.set_corner_color_rgb(3, 1, 1, 1)
            mesh.end_patch()

        cr.save()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.clip()
        cr.set_source(mesh)
        cr.paint()
        cr.set_source_rgba(0, 0, 0, 1 - self.v)  # value = darken the whole disc
        cr.paint()
        cr.restore()

        cr.set_line_width(1)
        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.arc(cx, cy, r + 0.5, 0, 2 * math.pi)
        cr.stroke()

        # marker
        angle = self.h * 2 * math.pi
        mx = cx + self.s * r * math.cos(angle)
        my = cy - self.s * r * math.sin(angle)
        red, green, blue = colorsys.hsv_to_rgb(self.h, self.s, self.v)
        cr.arc(mx, my, 8, 0, 2 * math.pi)
        cr.set_source_rgb(red, green, blue)
        cr.fill_preserve()
        cr.set_line_width(3)
        cr.set_source_rgb(1, 1, 1)
        cr.stroke_preserve()
        cr.set_line_width(1)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.arc(mx, my, 9.5, 0, 2 * math.pi)
        cr.stroke()
