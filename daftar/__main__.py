"""Start Daftar.

  Daftar.exe                     open the window
  Daftar.exe --scan "C:\\folder"  open and scan a folder (used by right-click)
  Daftar.exe --background        start hidden near the clock and auto-sort
"""

import argparse
import sys


def main():
    p = argparse.ArgumentParser(prog="Daftar")
    p.add_argument("--scan", metavar="FOLDER")
    p.add_argument("--background", action="store_true")
    a, _ = p.parse_known_args()
    from .gui import run
    run(start_folder=a.scan, background=a.background)


if __name__ == "__main__":
    sys.exit(main())
