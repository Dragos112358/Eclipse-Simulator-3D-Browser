#!/usr/bin/env python3
"""Remove the unwanted grey annulus around the Moon during total solarity.

Run from the frontend folder:
    python3 disable_grey_total_eclipse_halo_v28.py --self-test
    python3 disable_grey_total_eclipse_halo_v28.py --dry-run
    python3 disable_grey_total_eclipse_halo_v28.py

V28 disables only the separate corona billboard that currently draws the grey
ring at totality. It preserves the totality sky ambience, lunar silhouette,
solar/lunar disc rendering, and the V27 diamond-ring / Bailey-bead contact lights.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "eclipse-optical-effects.ts"
MARKER = "TOTALITY_GREY_ANNULUS_DISABLED_V28"
REQUIRED = "export class EclipseOpticalEffects"
OLD = "    const coronaTotalAlpha = isTotality ? 1 : 0;"
NEW = "    // TOTALITY_GREY_ANNULUS_DISABLED_V28: suppress the detached grey corona ring.\n    // Keep the sky-twilight stage and the separately rendered contact lights.\n    const coronaTotalAlpha = 0;"


def patch(source: str) -> str:
    if MARKER in source:
        return source
    if REQUIRED not in source or "const CORONA_TEXTURE_URL" not in source or "this.corona.show = false;" not in source:
        raise RuntimeError("The expected EclipseOpticalEffects source was not found. No file was changed.")
    count = source.count(OLD)
    if count != 1:
        raise RuntimeError(f"Totality corona activation anchor: expected exactly one match, found {count}.")
    updated = source.replace(OLD, NEW, 1)
    # The existing else branch remains responsible for hiding this billboard.
    if "    } else {\n      this.corona.show = false;\n    }" not in updated:
        raise RuntimeError("The corona hide branch is missing after the patch. No file was changed.")
    if "this.updateTotalitySkyAmbience(coverage);" not in updated:
        raise RuntimeError("The totality sky ambience update was unexpectedly altered.")
    return updated


def self_test() -> int:
    fixture = "\n".join([
        "const CORONA_TEXTURE_URL = '/textures/eclipse-corona-unreal-mask-v3.png';",
        REQUIRED,
        OLD,
        "    if (coronaTotalAlpha > 0) {",
        "      this.corona.show = true;",
        "    } else {",
        "      this.corona.show = false;",
        "    }",
        "    this.updateTotalitySkyAmbience(coverage);",
        "    const showDiamond = coverage >= 0.997;",
        "    const showBeads = coverage >= 0.999;",
        "",
    ])
    try:
        updated = patch(fixture)
    except Exception as exc:
        print(f"Self-test FAILED: {exc}")
        return 1

    checks = {
        "grey corona billboard disabled": "const coronaTotalAlpha = 0;" in updated,
        "billboard still explicitly hidden": "this.corona.show = false;" in updated,
        "totality sky ambience preserved": "this.updateTotalitySkyAmbience(coverage);" in updated,
        "diamond contact effect preserved": "const showDiamond = coverage >= 0.997;" in updated,
        "Bailey bead effect preserved": "const showBeads = coverage >= 0.999;" in updated,
        "patch marker added": MARKER in updated,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        print("Self-test FAILED: " + "; ".join(failed))
        return 1
    if patch(updated) != updated:
        print("Self-test FAILED: patch is not idempotent.")
        return 1

    print("Self-test passed: totality grey annulus disabled; sky ambience, Moon silhouette, contact effects, and patch idempotency preserved.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Disable the unwanted grey halo during total solar eclipse.")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch checks.")
    parser.add_argument("--dry-run", action="store_true", help="Validate the patch without changing files.")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        print("Run this script from the frontend folder, where src/eclipse-optical-effects.ts exists.")
        return 2

    original = TARGET.read_text(encoding="utf-8")
    if MARKER in original:
        print("V28 grey-annulus removal is already installed.")
        return 0
    try:
        updated = patch(original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. Ensure the current EclipseOpticalEffects source is present.")
        return 3

    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        print("Would update: src/eclipse-optical-effects.ts")
        print("  - Suppress the separate grey corona billboard during totality")
        print("  - Preserve totality sky twilight and lunar silhouette")
        print("  - Preserve V27 diamond-ring and Bailey-bead contact lights")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"eclipse-optical-effects.ts.{stamp}.bak")
    shutil.copy2(TARGET, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=TARGET.parent,
            prefix=".eclipse-optical-effects-v28-", suffix=".tmp", delete=False,
        ) as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
            temp_path = Path(handle.name)
        os.replace(temp_path, TARGET)
    except Exception as exc:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        shutil.copy2(backup, TARGET)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file has been restored from its backup.")
        return 4

    print("V28 grey-annulus removal installed successfully.")
    print("Changes:")
    print("  - The detached grey corona ring is no longer rendered during totality")
    print("  - Totality sky ambience and the foreground Moon are unchanged")
    print("  - Diamond Ring and Bailey's Beads remain controlled by their existing logic")
    print(f"Backup: {backup.name}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
