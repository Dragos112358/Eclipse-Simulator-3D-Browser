#!/usr/bin/env python3
"""Download the two Skyfield data files used by the upstream default config."""
from __future__ import annotations

import argparse
from pathlib import Path

from skyfield.api import Loader


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory",
        default="./data",
        help="Persistent folder in which to store de441.bsp and finals2000A.all",
    )
    args = parser.parse_args()
    directory = Path(args.directory).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)

    loader = Loader(str(directory), verbose=True)
    for filename in ("de441.bsp", "finals2000A.all"):
        target = directory / filename
        if target.is_file():
            print(f"Already present: {target}")
        else:
            print(f"Downloading {filename} into {directory}")
            loader.download(filename)
    print(f"Ready. Point ECLIPSE_DATA_DIR to: {directory}")


if __name__ == "__main__":
    main()
