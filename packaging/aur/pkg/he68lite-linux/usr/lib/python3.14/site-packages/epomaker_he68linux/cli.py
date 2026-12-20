"""Command-line interface: he68lite --mode wave --color 255 0 128 ..."""

from __future__ import annotations

import argparse
import sys

from . import state as st
from .device import DeviceNotFound, DevicePermissionError, FakeTransport, HE68Lite
from .layout import KEYS, MODES, UNTESTED_MODES, resolve_mode
from .protocol import ACTUATION_MAX_MM, ACTUATION_MIN_MM


def _mode_help() -> str:
    names = list(MODES)
    half = (len(names) + 1) // 2
    lines = ["Lighting mode, by name or number:"]
    for i in range(half):
        left = f"{i + 1:>3}: {names[i]:<16}"
        right = f"{i + half + 1:>3}: {names[i + half]}" if i + half < len(names) else ""
        lines.append(f"  {left}{right}")
    lines.append("  untested (name only): " + ", ".join(UNTESTED_MODES))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="he68lite", description="Epomaker HE68 Lite control",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="Settings not given on the command line keep their last saved value.")
    light = p.add_argument_group("lighting")
    light.add_argument("--color", type=int, nargs=3, metavar=("R", "G", "B"),
                       help="static effect color (0-255 each); overrides --rainbow")
    light.add_argument("--rainbow", action="store_true", help="cycle colors automatically")
    light.add_argument("--brightness", type=int, choices=range(5), metavar="0-4",
                       help="LED brightness, 4 = max")
    light.add_argument("--speed", type=int, choices=range(5), metavar="0-4",
                       help="animation speed, 4 = fastest")
    light.add_argument("--mode", type=str, help=_mode_help())
    light.add_argument("--key-color", nargs=4, action="append", metavar=("KEY", "R", "G", "B"),
                       help="EXPERIMENTAL per-key color, repeatable; switches to per-key lighting")
    light.add_argument("--per-key", action="store_true",
                       help="EXPERIMENTAL: send the saved per-key colors")

    act = p.add_argument_group("actuation")
    act.add_argument("--actuation", nargs=2, action="append", metavar=("KEY", "MM"),
                     help=f"actuation distance for one key ({ACTUATION_MIN_MM}-{ACTUATION_MAX_MM} mm), "
                          "repeatable")
    act.add_argument("--actuation-all", type=float, metavar="MM",
                     help="actuation distance for every key")

    pre = p.add_argument_group("presets")
    pre.add_argument("--preset", metavar="NAME", help="load and apply a saved preset")
    pre.add_argument("--save-preset", metavar="NAME",
                     help="save the resulting settings as a preset")
    pre.add_argument("--delete-preset", metavar="NAME", help="delete a preset")

    info = p.add_argument_group("info")
    info.add_argument("--list-keys", action="store_true", help="list key names")
    info.add_argument("--list-modes", action="store_true", help="list lighting modes")
    info.add_argument("--list-presets", action="store_true", help="list saved presets")
    info.add_argument("--dry-run", action="store_true",
                      help="print the packets instead of sending them")
    return p


def _print_columns(items, per_line=10):
    for i in range(0, len(items), per_line):
        print("  " + ", ".join(items[i:i + per_line]))


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if argv is None and len(sys.argv) == 1:
        parser.print_help()
        return 1

    # Commands that don't need the keyboard
    if args.list_keys:
        print("Key names:")
        _print_columns(list(KEYS))
    if args.list_modes:
        print(_mode_help())
    if args.list_presets:
        presets = st.list_presets()
        print("Presets:" if presets else "No presets saved yet.")
        _print_columns(presets, 5)
    if args.delete_preset:
        st.delete_preset(args.delete_preset)
        print(f"Deleted preset '{args.delete_preset}'")
    if (args.list_keys or args.list_modes or args.list_presets or args.delete_preset) and not any(
            [args.color, args.rainbow, args.brightness is not None, args.speed is not None,
             args.mode, args.key_color, args.per_key, args.actuation,
             args.actuation_all is not None, args.preset, args.save_preset]):
        return 0

    # Validate everything before touching the device
    try:
        state = st.load_preset(args.preset) if args.preset else st.KeyboardState.load()
        mode = resolve_mode(args.mode) if args.mode else None
        key_colors = {}
        for key, *rgb in args.key_color or []:
            key = key.lower()
            if key not in KEYS:
                raise ValueError(f"unknown key '{key}' (see --list-keys)")
            key_colors[key] = tuple(int(c) for c in rgb)
        actuations = {}
        for key, mm in args.actuation or []:
            key = key.lower()
            if key not in KEYS:
                raise ValueError(f"unknown key '{key}' (see --list-keys)")
            actuations[key] = float(mm)
    except (ValueError, FileNotFoundError) as e:
        parser.error(str(e))

    lighting_changed = bool(args.preset)
    if mode is not None:
        state.mode, state.per_key, lighting_changed = mode, False, True
    if args.speed is not None:
        state.speed, lighting_changed = args.speed, True
    if args.brightness is not None:
        state.brightness, lighting_changed = args.brightness, True
    if args.color:
        state.color = tuple(max(0, min(255, c)) for c in args.color)
        state.rainbow, state.per_key, lighting_changed = False, False, True
    elif args.rainbow:
        state.rainbow, state.per_key, lighting_changed = True, False, True
    if key_colors or args.per_key:
        state.key_colors.update(key_colors)
        state.per_key, lighting_changed = True, True

    needs_device = lighting_changed or actuations or args.actuation_all is not None
    if not needs_device:
        if args.save_preset:
            st.save_preset(args.save_preset, state)
            print(f"Saved current settings as preset '{args.save_preset}'")
        return 0

    try:
        transport = FakeTransport(echo=True) if args.dry_run else None
        with HE68Lite(transport, state) as kb:
            if args.preset:
                kb.apply_state(state, actuation=True)
                print(f"Applied preset '{args.preset}'")
            elif lighting_changed:
                if state.per_key:
                    kb.apply_key_colors()
                else:
                    kb.apply_lighting()
            if args.actuation_all is not None:
                kb.set_all_actuation(args.actuation_all)
                print(f"Set all keys to {kb.state.actuations['esc']} mm")
            if actuations:
                kb.set_actuations(actuations)
                for key in actuations:
                    print(f"Set '{key.upper()}' to {kb.state.actuations[key]} mm")
            if not args.dry_run:
                kb.state.save()
            if args.save_preset:
                st.save_preset(args.save_preset, kb.state)
                print(f"Saved preset '{args.save_preset}'")
    except (DeviceNotFound, DevicePermissionError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
