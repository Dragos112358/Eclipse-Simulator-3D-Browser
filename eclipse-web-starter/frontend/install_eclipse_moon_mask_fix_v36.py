#!/usr/bin/env python3
"""Install the verified lunar-disc eclipse compositor + sky shader fix (V36).

Run from the frontend folder:
  python3 install_eclipse_moon_mask_fix_v36.py --self-test
  python3 install_eclipse_moon_mask_fix_v36.py --dry-run
  python3 install_eclipse_moon_mask_fix_v36.py

The installer replaces only src/celestial-disc-renderer.ts and
src/eclipse-optical-effects.ts with the exact uploaded and validated sources.
Backups are created before any replacement.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import os
from pathlib import Path
import tempfile
import time
import zlib

FILES = {
    "src/celestial-disc-renderer.ts": {
        "payload": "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",
        "sha256": "dab49e00b1e9890ffaca17527b20bf773b89b94571b990a629d01a2b03c3bfcc",
    },
    "src/eclipse-optical-effects.ts": {
        "payload": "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",
        "sha256": "e56899d53c6b6173d2ad024eac8e9d70dbe90093ec13bf35235bfabf4190df31",
    },
}


def unpack_source(relative_path: str) -> bytes:
    data = zlib.decompress(base64.b64decode(FILES[relative_path]["payload"]))
    actual = hashlib.sha256(data).hexdigest()
    expected = FILES[relative_path]["sha256"]
    if actual != expected:
        raise RuntimeError(f"Embedded source integrity check failed for {relative_path}")
    return data


def validate_sources() -> None:
    renderer = unpack_source("src/celestial-disc-renderer.ts").decode("utf-8")
    optics = unpack_source("src/eclipse-optical-effects.ts").decode("utf-8")
    shader_start = optics.index("const TOTALITY_SKY_FRAGMENT_SHADER = `")
    shader_end = optics.index("\n`;", shader_start)
    shader = optics[shader_start:shader_end]
    assertions = {
        "shader no longer exempts the Moon from sky dimming": (
            "moonMask" not in shader and "moonCenter" not in shader and "viewportAspect" not in shader
        ),
        "uniform dusk grading formula is present": (
            "float amount = skyMask * skyBlend * (1.0 - 0.78 * preserveHighlights);" in shader
        ),
        "Sun/Moon billboard collection is hidden during eclipses": "this.collection.show = false;" in renderer,
        "Sun/Moon billboard collection is restored after eclipses": "this.collection.show = true;" in renderer,
        "partial eclipse compositor clips to the solar disc": (
            "Partiality: clip to the Sun" in renderer and "context.clip();" in renderer
        ),
        "totality draws the complete black lunar silhouette": (
            "Totality: the whole lunar disc is black" in renderer
        ),
        "independent totality corona remains active": (
            "const coronaTotalAlpha = isTotality ? 1 : 0;" in optics and "this.corona.show = true;" in optics
        ),
        "old shader Moon-mask updater is removed": (
            "updateSkyMoonMask" not in optics and "skyMoonCenter" not in optics
        ),
    }
    failed = [name for name, ok in assertions.items() if not ok]
    if failed:
        raise RuntimeError("Self-test failed: " + "; ".join(failed))
    print("Self-test passed:")
    for name in assertions:
        print("  PASS - " + name)


def atomic_write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def install(project_root: Path, dry_run: bool) -> int:
    source_dir = project_root / "src"
    if not source_dir.is_dir():
        raise FileNotFoundError(
            f"Folder {source_dir} does not exist. Run this script from the frontend project root."
        )

    plans = []
    for relative_path in FILES:
        target = project_root / relative_path
        if not target.is_file():
            raise FileNotFoundError(
                f"Expected existing source file not found: {target}. Refusing to create a file in the wrong project."
            )
        new_data = unpack_source(relative_path)
        old_data = target.read_bytes()
        plans.append((relative_path, target, old_data, new_data))

    changed = [item for item in plans if item[2] != item[3]]
    if not changed:
        print("Both source files already match the verified V36 implementation. No changes needed.")
        return 0

    print("V36 installation plan:")
    for relative_path, target, old_data, new_data in plans:
        status = "UPDATE" if old_data != new_data else "already current"
        print(f"  {status} {relative_path} ({len(old_data):,} -> {len(new_data):,} bytes)")

    if dry_run:
        print("Dry run only: no files were written and no backups were created.")
        return 0

    stamp = time.strftime("%Y%m%d_%H%M%S")
    for relative_path, target, old_data, new_data in changed:
        backup = target.with_name(target.name + f".bak_v36_{stamp}")
        suffix = 1
        while backup.exists():
            backup = target.with_name(target.name + f".bak_v36_{stamp}_{suffix}")
            suffix += 1
        backup.write_bytes(old_data)
        atomic_write(target, new_data)
        print(f"  Installed {relative_path}; backup: {backup.name}")

    print("V36 installed. Run: npm run build")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Install the lunar-disc eclipse rendering fix V36.")
    parser.add_argument("--self-test", action="store_true", help="validate embedded sources without touching the project")
    parser.add_argument("--dry-run", action="store_true", help="show planned changes without writing files")
    args = parser.parse_args()

    try:
        validate_sources()
        if args.self_test:
            return 0
        return install(Path.cwd(), args.dry_run)
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
