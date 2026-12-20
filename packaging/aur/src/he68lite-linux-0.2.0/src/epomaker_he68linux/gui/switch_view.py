"""Side view of a magnetic switch that shows where the actuation point sits
in the key's travel, with a millimetre ruler and an actual-size bar."""

from __future__ import annotations

from gi.repository import Gtk, Pango, PangoCairo

from ..protocol import ACTUATION_MAX_MM, ACTUATION_MIN_MM
from .keyboard_view import ACCENT, actuation_color, rounded_rect

TRAVEL_MM = ACTUATION_MAX_MM  # ruler range


class SwitchView(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.depth = 2.0       # target shown by the slider
        self.current = None    # value already on the selected keys (None = mixed / none)
        self._shown = 2.0      # animated position
        self._tick = 0
        self.set_content_width(330)
        self.set_content_height(290)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self._draw)

    def set_depth(self, mm: float) -> None:
        self.depth = max(ACTUATION_MIN_MM, min(ACTUATION_MAX_MM, mm))
        if not self._tick:
            self._tick = self.add_tick_callback(self._animate)

    def set_current(self, mm: float | None) -> None:
        self.current = mm
        self.queue_draw()

    def _animate(self, widget, clock):
        diff = self.depth - self._shown
        if abs(diff) < 0.002:
            self._shown = self.depth
            self._tick = 0
            self.queue_draw()
            return False
        self._shown += diff * 0.25
        self.queue_draw()
        return True

    def _px_per_real_mm(self):
        """Screen pixels per physical millimetre, if the monitor reports its size."""
        native = self.get_native()
        surface = native.get_surface() if native else None
        if surface is None:
            return None
        monitor = surface.get_display().get_monitor_at_surface(surface)
        if monitor is None or monitor.get_width_mm() <= 0:
            return None
        return monitor.get_geometry().width / monitor.get_width_mm()

    # --- drawing -------------------------------------------------------
    def _draw(self, area, cr, w, h):
        fg = self.get_color()
        ink = (fg.red, fg.green, fg.blue)
        layout = PangoCairo.create_layout(cr)

        top = 22.0                     # keycap top at rest
        cap_h = 34.0
        rest_y = top + cap_h           # keycap bottom edge at rest = 0 mm
        pcb_y = h - 22.0
        stem_len = 44.0                # keycap bottom -> magnet top, at rest
        magnet_h = 12.0
        magnet_max = pcb_y - 10 - magnet_h       # magnet top when bottomed out
        scale = max(10.0, (magnet_max - rest_y - stem_len) / TRAVEL_MM)  # px per mm
        bottom_y = rest_y + TRAVEL_MM * scale
        offset = self._shown * scale
        cx = w * 0.40
        color = actuation_color(self._shown)

        # PCB + hall sensor
        cr.set_source_rgb(0.16, 0.42, 0.25)
        cr.rectangle(cx - 80, pcb_y, 160, 7)
        cr.fill()
        cr.set_source_rgb(0.12, 0.12, 0.13)
        cr.rectangle(cx - 10, pcb_y - 5, 20, 5)
        cr.fill()

        # housing
        house_top = rest_y + 14
        rounded_rect(cr, cx - 44, house_top, 88, pcb_y - 3 - house_top, 4)
        cr.set_source_rgba(*ink, 0.08)
        cr.fill_preserve()
        cr.set_source_rgba(*ink, 0.35)
        cr.set_line_width(1.2)
        cr.stroke()

        # spring: from the stem flange down to the housing floor
        stem_top = rest_y + offset
        magnet_y = stem_top + stem_len
        flange = stem_top + 22
        floor = pcb_y - 6
        cr.set_source_rgba(*ink, 0.40)
        cr.set_line_width(1.5)
        coils = 7
        cr.move_to(cx - 20, flange)
        for i in range(1, coils * 2 + 1):
            yy = flange + (floor - flange) * i / (coils * 2)
            cr.line_to(cx + (20 if i % 2 else -20), yy)
        cr.stroke()

        # stem, flange and magnet move with the key
        cr.set_source_rgba(*ink, 0.60)
        cr.rectangle(cx - 5, stem_top, 10, magnet_y - stem_top)
        cr.fill()
        cr.rectangle(cx - 26, flange - 4, 52, 4)
        cr.fill()
        cr.set_source_rgb(0.80, 0.25, 0.22)
        rounded_rect(cr, cx - 13, magnet_y, 26, magnet_h, 3)
        cr.fill()

        # keycap at rest (ghost) and pressed
        self._keycap(cr, cx, top, cap_h, None, ink, ghost=True)
        self._keycap(cr, cx, top + offset, cap_h, color, ink, ghost=False)

        # ruler
        rx = w * 0.70
        cr.set_source_rgba(*ink, 0.6)
        cr.set_line_width(1)
        cr.move_to(rx, rest_y)
        cr.line_to(rx, bottom_y)
        cr.stroke()
        steps = int(round(TRAVEL_MM * 10))
        for i in range(steps + 1):
            mm = i / 10
            y = rest_y + mm * scale
            length = 10 if i % 10 == 0 else 6 if i % 5 == 0 else 3
            cr.move_to(rx, y)
            cr.line_to(rx + length, y)
            cr.stroke()
            if (i % 10 == 0 and steps - i >= 5) or i == steps:
                self._text(cr, layout, f"{mm:g}", rx + 14, y, 11, ink, 0.7)
        self._text(cr, layout, "mm", rx + 14, rest_y - 16, 11, ink, 0.55)

        # filled travel bar
        cr.set_source_rgb(*color)
        cr.rectangle(rx - 7, rest_y, 5, offset)
        cr.fill()

        # value already on the keys
        if self.current is not None:
            y = rest_y + self.current * scale
            cr.set_source_rgba(*ink, 0.5)
            cr.move_to(rx - 9, y)
            cr.line_to(rx - 16, y - 4)
            cr.line_to(rx - 16, y + 4)
            cr.close_path()
            cr.fill()

        # actuation line across the drawing
        y = rest_y + offset
        cr.set_source_rgb(*ACCENT)
        cr.set_line_width(1.3)
        cr.set_dash([5, 4])
        cr.move_to(cx - 120, y)
        cr.line_to(rx, y)
        cr.stroke()
        cr.set_dash([])
        self._text(cr, layout, f"{self._shown:.2f} mm", cx - 56, y - 3, 13, ACCENT, 1.0,
                   bold=True, anchor="right-bottom")

        # actual size bar
        ppm = self._px_per_real_mm()
        if ppm:
            ax = w - 22
            length = self._shown * ppm
            cr.set_source_rgba(*ink, 0.8)
            cr.set_line_width(2)
            cr.move_to(ax, rest_y)
            cr.line_to(ax, rest_y + length)
            cr.stroke()
            for yy in (rest_y, rest_y + length):
                cr.move_to(ax - 5, yy)
                cr.line_to(ax + 5, yy)
                cr.stroke()
            self._text(cr, layout, "actual", ax - 16, rest_y - 26, 10, ink, 0.55)
            self._text(cr, layout, "size", ax - 10, rest_y - 14, 10, ink, 0.55)

    @staticmethod
    def _keycap(cr, cx, y, height, color, ink, ghost):
        top_w, bottom_w = 64, 92
        cr.move_to(cx - top_w / 2, y)
        cr.line_to(cx + top_w / 2, y)
        cr.line_to(cx + bottom_w / 2, y + height)
        cr.line_to(cx - bottom_w / 2, y + height)
        cr.close_path()
        if ghost:
            cr.set_source_rgba(*ink, 0.35)
            cr.set_line_width(1)
            cr.set_dash([3, 3])
            cr.stroke()
            cr.set_dash([])
            return
        cr.set_source_rgb(0.97, 0.97, 0.96)
        cr.fill_preserve()
        cr.set_source_rgb(*color)
        cr.set_line_width(2)
        cr.stroke()

    @staticmethod
    def _text(cr, layout, text, x, y, size, rgb, alpha, bold=False, anchor="left-middle"):
        desc = Pango.FontDescription.from_string("Sans Bold" if bold else "Sans")
        desc.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        tw, th = layout.get_pixel_size()
        if anchor == "left-middle":
            y -= th / 2
        elif anchor == "left-bottom":
            y -= th
        elif anchor == "right-bottom":
            x, y = x - tw, y - th
        cr.move_to(x, y)
        cr.set_source_rgba(*rgb, alpha)
        PangoCairo.show_layout(cr, layout)
