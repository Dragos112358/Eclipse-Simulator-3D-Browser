#!/usr/bin/env python3
"""
Install higher-quality Solar System Scope planetary textures for the Eclipse Simulator.

- Mercury, Mars, Jupiter, Saturn: Solar System Scope 8K source maps.
- Venus: 4K atmospheric cloud map (the visible cloud tops, not the radar surface).
- Uranus, Neptune: the 2K maps published for those planets by Solar System Scope.
- Adds the missing Saturn globe texture to celestial-textures.ts.
- Adds cache-busting query strings so the browser does not keep the old tiny maps.
- If Pillow is installed, downsamples 8K maps to 4K to reduce GPU memory use.
  If not, it keeps the original downloaded resolution.

Run from eclipse-web-starter, repository root, or frontend/.
A backup of every replaced file is made automatically.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional


VERSION = "ssscope-planet-maps-20261221"
MAX_TEXTURE_WIDTH = 4096
MAX_TEXTURE_HEIGHT = 2048

# target filename: (source filename, minimum source width, optional)
ASSETS = {
    "Mercury.jpg": ("8k_mercury.jpg", 4096, False),
    "Venus.jpg": ("4k_venus_atmosphere.jpg", 2048, False),
    "Mars.jpg": ("8k_mars.jpg", 4096, False),
    "Jupiter.jpg": ("8k_jupiter.jpg", 4096, False),
    "Saturn.jpg": ("8k_saturn.jpg", 4096, False),
    "Uranus.jpg": ("2k_uranus.jpg", 2048, False),
    "Neptune.jpg": ("2k_neptune.jpg", 2048, False),
    # Kept as an additional local asset for a future optional Venus surface view.
    "Venus_surface.jpg": ("8k_venus_surface.jpg", 4096, True),
}

SOURCE_HOSTS = (
    "https://www.solarsystemscope.com/textures/download/",
    "https://cdn.solarsystemscope.com/textures/download/",
    "https://cloud.solarsystemscope.com/textures/download/",
)

CREDITS = f"""# Planet texture credits

Planet maps installed by `install_planetary_textures_v1.py`.

All listed image maps are by **Solar System Scope** and are distributed under
the **Creative Commons Attribution 4.0 International (CC BY 4.0)** license.

- Mercury: `8k_mercury.jpg`
- Venus visible cloud layer: `4k_venus_atmosphere.jpg`
- Venus surface reference map (stored but not used by default): `8k_venus_surface.jpg`
- Mars: `8k_mars.jpg`
- Jupiter: `8k_jupiter.jpg`
- Saturn: `8k_saturn.jpg`
- Uranus: `2k_uranus.jpg`
- Neptune: `2k_neptune.jpg`

Source: https://www.solarsystemscope.com/textures/
License: https://creativecommons.org/licenses/by/4.0/

The maps are equirectangular textures intended for 3D rendering. Solar System
Scope notes that some unmapped areas are filled with representative terrain
and that texture colours are somewhat saturated for visual clarity. They are
visual assets, not precision scientific surface measurements.

The app uses the Venus atmospheric cloud map as the visible globe texture,
because Venus' surface is hidden beneath its dense cloud deck. The surface map
is retained separately as `Venus_surface.jpg`.

Installer version: {VERSION}
"""


def find_project_root(explicit: Optional[str] = None) -> Path:
    required = (
        Path("frontend/src/celestial-textures.ts"),
        Path("frontend/public/textures/planets"),
    )
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).exists() for p in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter project root: {root}")

    cwd = Path.cwd().resolve()
    candidates = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if all((candidate / p).exists() for p in required):
            return candidate

    raise FileNotFoundError(
        "Could not locate the project. Run this installer from eclipse-web-starter, "
        "the repository root, or frontend/."
    )


def jpeg_dimensions(data: bytes) -> tuple[int, int]:
    """Read JPEG width/height without requiring Pillow."""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("Downloaded file is not a JPEG image.")

    index = 2
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while index + 4 <= len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        while index < len(data) and data[index] == 0xFF:
            index += 1
        if index >= len(data):
            break
        marker = data[index]
        index += 1
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        if index + 2 > len(data):
            break
        segment_length = int.from_bytes(data[index:index + 2], "big")
        if segment_length < 2 or index + segment_length > len(data):
            break
        if marker in sof_markers and segment_length >= 7:
            height = int.from_bytes(data[index + 3:index + 5], "big")
            width = int.from_bytes(data[index + 5:index + 7], "big")
            return width, height
        index += segment_length
    raise ValueError("Could not read the JPEG dimensions.")


def download_asset(filename: str, minimum_width: int) -> tuple[bytes, str, tuple[int, int]]:
    errors = []
    request_headers = {
        "User-Agent": "Eclipse-Simulator-Planet-Texture-Installer/1.0",
        "Accept": "image/jpeg,image/png,*/*",
        "Referer": "https://www.solarsystemscope.com/textures/",
    }
    for host in SOURCE_HOSTS:
        url = host + filename
        request = urllib.request.Request(url, headers=request_headers)
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                data = response.read(100 * 1024 * 1024 + 1)
                if len(data) > 100 * 1024 * 1024:
                    raise ValueError("Image exceeded the 100 MB safety limit.")
            width, height = jpeg_dimensions(data)
            if width < minimum_width or height < minimum_width // 2:
                raise ValueError(
                    f"Unexpectedly small image: {width}x{height}; expected at least "
                    f"{minimum_width}x{minimum_width // 2}."
                )
            return data, url, (width, height)
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    raise RuntimeError(
        f"Could not download {filename} from Solar System Scope mirrors:\n  "
        + "\n  ".join(errors)
    )


def maybe_downsample_jpeg(data: bytes, max_width: int = MAX_TEXTURE_WIDTH,
                          max_height: int = MAX_TEXTURE_HEIGHT) -> tuple[bytes, tuple[int, int], bool]:
    """
    Downsample very large maps to 4K if Pillow is present.
    Original resolution is preserved if Pillow is not installed.
    """
    width, height = jpeg_dimensions(data)
    if width <= max_width and height <= max_height:
        return data, (width, height), False

    try:
        from PIL import Image
    except ImportError:
        return data, (width, height), False

    with Image.open(io.BytesIO(data)) as image:
        image = image.convert("RGB")
        image.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=94, optimize=True, progressive=True, subsampling=0)
        result = output.getvalue()
    new_width, new_height = jpeg_dimensions(result)
    return result, (new_width, new_height), True


def patch_texture_config(source: str) -> str:
    if VERSION in source and "Saturn: '/textures/planets/Saturn.jpg" in source:
        return source

    names = ("Mercury", "Venus", "Mars", "Jupiter", "Uranus", "Neptune")
    updated = source
    for name in names:
        pattern = rf"(^[ \t]*{name}:[ \t]*')/textures/planets/{name}\.jpg(?:\?[^']*)?('[,]?[ \t]*$)"
        replacement = rf"\g<1>/textures/planets/{name}.jpg?v={VERSION}\g<2>"
        updated, count = re.subn(pattern, replacement, updated, count=1, flags=re.MULTILINE)
        if count != 1:
            raise RuntimeError(
                f"Could not find exactly one {name} texture entry in celestial-textures.ts."
            )

    # The current repository had no Saturn globe texture entry; add it.
    if re.search(r"^[ \t]*Saturn:", updated, flags=re.MULTILINE):
        pattern = r"(^[ \t]*Saturn:[ \t]*')[^']*('[,]?[ \t]*$)"
        updated, count = re.subn(
            pattern,
            rf"\g<1>/textures/planets/Saturn.jpg?v={VERSION}\g<2>",
            updated,
            count=1,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise RuntimeError("Could not update the Saturn texture entry.")
    else:
        jupiter_line = re.search(
            r"^[ \t]*Jupiter:[^\n]*$",
            updated,
            flags=re.MULTILINE,
        )
        if not jupiter_line:
            raise RuntimeError("Could not find the Jupiter entry to insert Saturn after.")
        insertion = f"\n  Saturn: '/textures/planets/Saturn.jpg?v={VERSION}',"
        pos = jupiter_line.end()
        updated = updated[:pos] + insertion + updated[pos:]

    # Give all new planet maps an obvious source/version marker in the source file.
    if "SOLAR_SYSTEM_SCOPE_PLANET_TEXTURES_CC_BY_4_0" not in updated:
        updated = updated.replace(
            "export const PLANET_TEXTURES:",
            f"// SOLAR_SYSTEM_SCOPE_PLANET_TEXTURES_CC_BY_4_0 · {VERSION}\n"
            "export const PLANET_TEXTURES:",
            1,
        )
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--no-downsample", action="store_true",
                        help="Keep 8K maps at their original resolution even if Pillow is installed")
    args = parser.parse_args()

    root = find_project_root(args.root)
    texture_dir = root / "frontend/public/textures/planets"
    config_path = root / "frontend/src/celestial-textures.ts"

    original_config = config_path.read_text(encoding="utf-8")
    updated_config = patch_texture_config(original_config)

    print("Downloading Solar System Scope planetary maps.")
    print("The installer validates every image before replacing any existing texture.")
    staged: dict[str, tuple[bytes, str, tuple[int, int], tuple[int, int], bool]] = {}

    with tempfile.TemporaryDirectory(prefix="planet-textures-", dir=str(texture_dir)) as temp_dir:
        temp_path = Path(temp_dir)
        for target_name, (source_name, minimum_width, optional) in ASSETS.items():
            try:
                raw, url, source_dimensions = download_asset(source_name, minimum_width)
                if args.no_downsample:
                    final_data = raw
                    final_dimensions = source_dimensions
                    downsampled = False
                else:
                    final_data, final_dimensions, downsampled = maybe_downsample_jpeg(raw)
                staged[target_name] = (
                    final_data, url, source_dimensions, final_dimensions, downsampled
                )
                (temp_path / target_name).write_bytes(final_data)
                print(
                    f"  OK  {target_name}: {source_dimensions[0]}x{source_dimensions[1]} "
                    f"-> {final_dimensions[0]}x{final_dimensions[1]} "
                    f"({len(final_data) / 1024:.0f} KB)"
                )
            except Exception as exc:
                if optional:
                    print(f"  SKIP optional {target_name}: {exc}")
                    continue
                raise RuntimeError(
                    f"Required texture {target_name} failed. No project files were changed.\n{exc}"
                ) from exc

        # Validate all staged assets and config before any project file changes.
        for target_name, (data, _url, _src_dims, _final_dims, _downsampled) in staged.items():
            if jpeg_dimensions(data)[0] < 1024:
                raise RuntimeError(f"Post-download validation failed for {target_name}.")
        if "Saturn: '/textures/planets/Saturn.jpg" not in updated_config:
            raise RuntimeError("Saturn texture entry was not added to celestial-textures.ts.")

        # Prepare credits with exact source links and actual installed resolutions.
        credits_lines = [CREDITS.rstrip(), "", "## Installed image details", ""]
        for target_name, (data, url, src_dims, final_dims, downsampled) in staged.items():
            credits_lines.append(
                f"- `{target_name}`: [{url}]({url}); source {src_dims[0]}×{src_dims[1]}, "
                f"installed {final_dims[0]}×{final_dims[1]}."
            )
        credits_text = "\n".join(credits_lines) + "\n"

        files_to_write: dict[Path, bytes] = {
            texture_dir / name: values[0] for name, values in staged.items()
        }
        files_to_write[config_path] = updated_config.encode("utf-8")
        files_to_write[texture_dir / "PLANET_TEXTURE_CREDITS.md"] = credits_text.encode("utf-8")

        changed = [path for path, content in files_to_write.items()
                   if not path.exists() or path.read_bytes() != content]
        if not changed:
            print("Textures and configuration are already up to date.")
            return 0

        timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backups: list[Path] = []
        for path in changed:
            if path.exists():
                backup = path.with_name(f"{path.name}.bak-planet-textures-{timestamp}")
                shutil.copy2(path, backup)
                backups.append(backup)

        # All new assets and source changes are ready; only now replace project files.
        for path, content in files_to_write.items():
            if path not in changed:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_file = path.with_name(path.name + ".installing")
            temp_file.write_bytes(content)
            temp_file.replace(path)

        print(f"\nUpdated project: {root}")
        print("Files installed:")
        for path in changed:
            print(f"  - {path.relative_to(root)}")
        if backups:
            print("Backups:")
            for backup in backups:
                print(f"  - {backup.name}")

        try:
            import PIL  # noqa: F401
            if args.no_downsample:
                print("Note: original 8K texture resolution retained by request.")
            else:
                print("Large maps were downsampled to 4K when needed to limit GPU memory.")
        except ImportError:
            print(
                "Note: Pillow is not installed; original 8K maps were kept. "
                "This preserves detail but can use more GPU memory."
            )

        print("\nAttribution: Solar System Scope · CC BY 4.0.")
        print("Restart/reload the frontend so the versioned texture URLs are fetched.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
