# epomaker-he68linux

Linux driver, CLI and GTK4 configurator for the **Epomaker HE68 Lite** hall-effect keyboard.
There is no official Linux software for this board, so its USB protocol was reverse engineered
from the Windows app.

> **Early development.** Lighting works. Per-key actuation works for some keys (see
> [Known issues](#known-issues)). Per-key RGB is experimental.

![Lighting view](docs/screenshot-lighting.png)
![Actuation view](docs/screenshot-actuation.png)

## Features

- 13 lighting effects (plus 6 untested ones), speed, brightness, static color or rainbow
- Per-key actuation point, 0.1 to 3.4 mm, with a switch diagram showing the real travel
- Per-key RGB colors (experimental)
- Presets that hold lighting, key colors and actuation points, shared by the CLI and the GUI
- GUI: drawn 68-key layout with click, Ctrl/Shift+click and drag selection, HSV color wheel,
  live preview, actuation heat map
- No root needed once the udev rule is installed

## Install

**Arch Linux** (signed pacman repository):

```sh
# trust the repository's signing key (once)
curl -sL https://raw.githubusercontent.com/AmineWallah/he68lite-linux/main/packaging/he68lite-repo.asc \
  | sudo pacman-key --add -
sudo pacman-key --lsign-key 79BC5FB1673B4277A6D2ED023E1C9B9021FD5D07
```

Add to `/etc/pacman.conf`:

```ini
[he68lite]
Server = https://github.com/AmineWallah/he68lite-linux/releases/download/repo
```

Then:

```sh
sudo pacman -Sy he68lite-linux    # or: paru -S he68lite-linux
```

Updates arrive with normal system upgrades. The package includes the udev rule and a desktop
entry; replug the keyboard once after installing.

**Other distros:** system packages (GTK is only needed for the GUI):

| Distro | Command |
| :--- | :--- |
| Arch | `sudo pacman -S python-pyusb python-gobject gtk4` |
| Fedora | `sudo dnf install python3-pyusb python3-gobject gtk4` |
| Debian / Ubuntu | `sudo apt install python3-usb python3-gi python3-gi-cairo gir1.2-gtk-4.0` |

Then:

```sh
git clone https://github.com/AmineWallah/he68lite-linux.git
cd he68lite-linux

# allow your user to talk to the keyboard (once)
sudo cp udev/70-epomaker-he68lite.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
# now unplug and replug the keyboard
```

Run it straight from the clone:

```sh
python3 main.py --help     # CLI
python3 main.py --gui      # GUI
```

Or install the `he68lite` and `he68lite-gui` commands:

```sh
pip install --user .       # add --break-system-packages on distros that need it
cp data/io.github.aminewallah.HE68Lite.desktop ~/.local/share/applications/
```

The keyboard has to be connected **by cable**.

## GUI

```sh
he68lite-gui           # or: python3 main.py --gui
he68lite-gui --demo    # try it without the keyboard; nothing is sent
```

- **Select keys**: click, Ctrl+click to toggle, Shift+click to add, drag for a box selection,
  Ctrl+A for all, Esc to clear.
- **Lighting**: pick an effect, speed, brightness and color. Changes are sent live.
  In *Per-key colors* mode, the color wheel paints the selected keys.
- **Actuation**: select keys, set the depth, then press *Apply to selected*.
  Key colors show the depth (orange = hair trigger, gray = the 2.0 mm default, blue = deep), and
  the switch diagram shows where that point sits in the key's travel, with an actual-size bar.
- **Presets**: the header bar buttons apply, save and delete presets.

## CLI

Settings you don't pass keep their last saved value (`~/.config/he68lite/state.json`).

| Flag | Arguments | Description |
| :--- | :--- | :--- |
| `--mode` | name or `1`-`13` | Lighting effect (see below) |
| `--color` | `R G B` | Static color, 0-255 each. Overrides `--rainbow` |
| `--rainbow` | | Cycle colors automatically |
| `--brightness` | `0`-`4` | LED brightness, 4 = max |
| `--speed` | `0`-`4` | Animation speed, 4 = fastest |
| `--actuation` | `KEY MM` | Actuation point of one key, 0.1-3.4 mm. Repeatable |
| `--actuation-all` | `MM` | Actuation point of every key |
| `--key-color` | `KEY R G B` | *Experimental.* Per-key color, repeatable |
| `--per-key` | | *Experimental.* Send the saved per-key colors |
| `--preset` | `NAME` | Apply a saved preset |
| `--save-preset` | `NAME` | Save the resulting settings as a preset |
| `--delete-preset` | `NAME` | Delete a preset |
| `--list-keys` / `--list-modes` / `--list-presets` | | Print names |
| `--dry-run` | | Print the packets instead of sending them |

Examples:

```sh
he68lite --mode wave --rainbow --speed 4
he68lite --mode shadow --color 255 0 128 --brightness 3
he68lite --actuation w 0.4 --actuation a 0.4 --actuation s 0.4 --actuation d 0.4
he68lite --save-preset gaming
he68lite --preset gaming
```

### Modes

| # | Name | ID | | # | Name | ID |
| :--- | :--- | :--- | --- | :--- | :--- | :--- |
| 1 | `colorful_cross` | `0x03` | | 8 | `sine_wave` | `0x0A` |
| 2 | `wave` | `0x04` | | 9 | `color_spring` | `0x0B` |
| 3 | `ripple` | `0x05` | | 10 | `flower_wave` | `0x0C` |
| 4 | `starlight` | `0x06` | | 11 | `kill_two_birds` | `0x0E` |
| 5 | `stream` | `0x07` | | 12 | `circle_wave` | `0x0F` |
| 6 | `shadow` | `0x08` | | 13 | `snow_trace` | `0x13` |
| 7 | `mountain_wave` | `0x09` | | | | |

Untested (by name only; seen on other Epomaker boards): `static` `0x01`, `breathing` `0x02`,
`inclined_rain` `0x10`, `snow` `0x11`, `meteor` `0x12`, `light_shadow` `0x15`.

## Protocol notes

USB `3151:5029`, interface 2. Every command is a 64-byte HID `SET_REPORT`
(`bmRequestType 0x21`, `bRequest 0x09`, `wValue 0x0300`), zero-padded.
`chk = 0xFF - (sum(previous bytes) & 0xFF)`.

| Command | Bytes |
| :--- | :--- |
| Lighting | `07 mode (4-speed) brightness toggle R G B chk`. toggle: `07` fixed color, `08` rainbow (RGB = `FA FF FA`) |
| Actuation | `65 t 00 key t 00 00 chk lo hi`, sent with t = `00` (press) and `01` (release). Distance = mm / 0.005, little-endian |
| Per-key RGB *(experimental)* | `18 00 00 00 00 00 00 E7`, then 7 reports `19 i 00 01 00 00 00 chk` + 56 data bytes. Key *k* sits at bytes `3k..3k+2` (R, G, B) of the 392-byte buffer |

Key IDs follow the switch matrix: `id = 6 * column + row + 1`, row 0 = number row.

The per-key RGB format comes from [epomaker-controller](https://github.com/strodgers/epomaker-controller)
(MIT), which drives other Epomaker boards whose `0x07` lighting command matches this one byte for byte.

## Packaging

`packaging/aur/PKGBUILD` builds the Arch package. To release: bump `version` in `pyproject.toml`,
commit, then `git tag vX.Y.Z && git push origin main vX.Y.Z`. The `pacman repo` workflow builds,
signs and publishes the package to the `repo` release. The same PKGBUILD can go to the AUR once
registrations reopen.

## Project layout

```
src/epomaker_he68linux/
  protocol.py      pure packet builders (unit-tested)
  layout.py        key positions, IDs, modes
  state.py         saved state and presets
  device.py        USB transport + controller
  cli.py           he68lite
  gui/             he68lite-gui (GTK4)
tests/             python3 -m pytest tests/
```

## License

MIT

## Known issues

- **Actuation** doesn't apply to some keys. The key ID table is consistent with the matrix
  formula above for all 68 keys, so the problem is more likely in the `0x65` packet
  (for example, byte 4 may be a count or a page rather than a repeat of the report type). Next step:
  capture the official app setting single keys at several depths and diff the packets.
- **Per-key RGB** is untested on this board. If nothing changes, the board probably needs a
  mode switch or another command first.
