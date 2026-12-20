#!/usr/bin/env python3
"""Run the CLI straight from a clone: python3 main.py --help (or --gui for the GUI)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--gui":
        from epomaker_he68linux.gui.app import main as gui_main
        sys.exit(gui_main(sys.argv[2:]))
    from epomaker_he68linux.cli import main
    sys.exit(main())
