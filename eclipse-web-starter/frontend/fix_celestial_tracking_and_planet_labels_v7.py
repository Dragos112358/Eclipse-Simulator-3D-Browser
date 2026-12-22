#!/usr/bin/env python3
"""Stabilize apparent-body camera tracking and restyle planet names like star labels.

Only frontend/src/App.tsx is modified. A timestamped backup is created.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "CELESTIAL_TRACKING_STABLE_LOCAL_UP_AND_STAR_LABELS_V7"

CAMERA_OLD = '''              // Keep roll stable by projecting the previous up vector onto the new view plane.
              const upAnchor = Cartesian3.clone(camera.up, new Cartesian3());
              Cartesian3.subtract(
                upAnchor,
                Cartesian3.multiplyByScalar(
                  camera.direction,
                  Cartesian3.dot(upAnchor, camera.direction),
                  new Cartesian3(),
                ),
                upAnchor,
              );
              if (Cartesian3.magnitudeSquared(upAnchor) < 1e-10) {
                Cartesian3.clone(Cartesian3.UNIT_Z, upAnchor);
                Cartesian3.subtract(
                  upAnchor,
                  Cartesian3.multiplyByScalar(
                    camera.direction,
                    Cartesian3.dot(upAnchor, camera.direction),
                    new Cartesian3(),
                  ),
                  upAnchor,
                );
              }
              if (Cartesian3.magnitudeSquared(upAnchor) < 1e-10) {
                Cartesian3.clone(Cartesian3.UNIT_Y, upAnchor);
                Cartesian3.subtract(
                  upAnchor,
                  Cartesian3.multiplyByScalar(
                    camera.direction,
                    Cartesian3.dot(upAnchor, camera.direction),
                    new Cartesian3(),
                  ),
                  upAnchor,
                );
              }
              if (Cartesian3.magnitudeSquared(upAnchor) > 1e-12) {
                Cartesian3.normalize(upAnchor, camera.up);
                Cartesian3.cross(camera.direction, camera.up, camera.right);
                Cartesian3.normalize(camera.right, camera.right);
                Cartesian3.cross(camera.right, camera.direction, camera.up);
                Cartesian3.normalize(camera.up, camera.up);
              }
'''

CAMERA_NEW = '''              // CELESTIAL_TRACKING_STABLE_LOCAL_UP_AND_STAR_LABELS_V7
              // Do not parallel-transport the previous camera up vector: it is
              // reset by the drone chase-camera writer every frame, which makes
              // the tracking camera inherit heading changes as roll/spin.
              // Build a deterministic horizon frame from the fixed ENU anchor.
              const preferredUp = Math.abs(camera.direction.z) > 0.9999
                ? Cartesian3.UNIT_Y
                : Cartesian3.UNIT_Z;
              const upAnchor = Cartesian3.clone(preferredUp, new Cartesian3());
              Cartesian3.subtract(
                upAnchor,
                Cartesian3.multiplyByScalar(
                  camera.direction,
                  Cartesian3.dot(upAnchor, camera.direction),
                  new Cartesian3(),
                ),
                upAnchor,
              );
              if (Cartesian3.magnitudeSquared(upAnchor) < 1e-12) {
                Cartesian3.clone(Cartesian3.UNIT_X, upAnchor);
                Cartesian3.subtract(
                  upAnchor,
                  Cartesian3.multiplyByScalar(
                    camera.direction,
                    Cartesian3.dot(upAnchor, camera.direction),
                    new Cartesian3(),
                  ),
                  upAnchor,
                );
              }
              if (Cartesian3.magnitudeSquared(upAnchor) > 1e-12) {
                Cartesian3.normalize(upAnchor, camera.up);
                Cartesian3.cross(camera.direction, camera.up, camera.right);
                Cartesian3.normalize(camera.right, camera.right);
                Cartesian3.cross(camera.right, camera.direction, camera.up);
                Cartesian3.normalize(camera.up, camera.up);
              }
'''

LABEL_CREATE_OLD = '''              label: {
                text: name,
                show: true,
                font: 'bold 14px sans-serif',
                fillColor: Color.WHITE,
                outlineColor: Color.BLACK,
                outlineWidth: 4,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -24),
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
                showBackground: true,
                backgroundColor: new Color(0.02, 0.04, 0.08, 0.82),
                backgroundPadding: new Cartesian2(5, 3),
              },
'''

LABEL_CREATE_NEW = '''              label: {
                text: name,
                show: true,
                // Match named-star labels: clean text, black outline, no badge.
                font: '14px sans-serif',
                fillColor: Color.fromCssColorString('#f0f5ff') ?? Color.WHITE,
                outlineColor: Color.BLACK.withAlpha(0.94),
                outlineWidth: 2,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -8),
                // Planet proxies are real 3D meshes, so keep their names above the sphere.
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
                showBackground: false,
              },
'''

RESTORED_OLD = '''            restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
            restoredLabel.outlineWidth = new ConstantProperty(4);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
            restoredLabel.showBackground = new ConstantProperty(true);
            restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
            restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
'''

RESTORED_NEW = '''            restoredLabel.font = new ConstantProperty('14px sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.fromCssColorString('#f0f5ff') ?? Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.BLACK.withAlpha(0.94));
            restoredLabel.outlineWidth = new ConstantProperty(2);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -8));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
            restoredLabel.showBackground = new ConstantProperty(false);
'''

LABEL_RESTYLE_ANCHOR = '''          // Restore a missing label once. Do not recreate its Property objects
          // on every ephemeris response.
'''
LABEL_RESTYLE_NEW = '''          // Planet names use the plain named-star label treatment, not the old
          // boxed HUD badge. Restyle existing entities once after hot reload too.
          if (name !== 'Sun' && name !== 'Moon' && entity.label) {
            const planetLabel = entity.label;
            const currentFont = planetLabel.font instanceof ConstantProperty
              ? planetLabel.font.getValue(currentViewer.clock.currentTime)
              : planetLabel.font;
            const currentBackground = planetLabel.showBackground instanceof ConstantProperty
              ? planetLabel.showBackground.getValue(currentViewer.clock.currentTime)
              : planetLabel.showBackground;
            if (currentFont !== '14px sans-serif' || currentBackground !== false) {
              planetLabel.font = new ConstantProperty('14px sans-serif');
              planetLabel.fillColor = new ConstantProperty(Color.fromCssColorString('#f0f5ff') ?? Color.WHITE);
              planetLabel.outlineColor = new ConstantProperty(Color.BLACK.withAlpha(0.94));
              planetLabel.outlineWidth = new ConstantProperty(2);
              planetLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
              planetLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -8));
              planetLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
              planetLabel.showBackground = new ConstantProperty(false);
            }
          }

'''


def replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {description}: expected 1 anchor, found {count}. No files were changed.")
    return source.replace(old, new, 1)


def patch_app(source: str) -> str:
    if MARKER in source:
        required = ("const preferredUp =", "font: '14px sans-serif'", "showBackground: false")
        missing = [item for item in required if item not in source]
        if missing:
            raise RuntimeError(f"V7 marker exists but required patch content is missing: {missing}")
        return source

    updated = replace_once(source, CAMERA_OLD, CAMERA_NEW, "camera tracking roll block")
    updated = replace_once(updated, LABEL_CREATE_OLD, LABEL_CREATE_NEW, "new planet label style")
    updated = replace_once(updated, RESTORED_OLD, RESTORED_NEW, "restored planet label style")
    updated = replace_once(updated, LABEL_RESTYLE_ANCHOR, LABEL_RESTYLE_NEW + LABEL_RESTYLE_ANCHOR, "existing-label hot-reload restyle")

    if "CELESTIAL_TRACKING_STABLE_LOCAL_UP_AND_STAR_LABELS_V7" not in updated:
        raise RuntimeError("V7 marker was not inserted.")
    return updated


def self_test() -> None:
    fixture = "\n".join([
        CAMERA_OLD.rstrip("\n"),
        LABEL_CREATE_OLD.rstrip("\n"),
        RESTORED_OLD.rstrip("\n"),
        LABEL_RESTYLE_ANCHOR.rstrip("\n") + "\n          if (!entity.label) {}",
    ])
    patched = patch_app(fixture)
    assert MARKER in patched
    assert "const preferredUp = Math.abs(camera.direction.z) > 0.9999" in patched
    assert "Cartesian3.cross(camera.direction, camera.up, camera.right)" in patched
    assert "font: '14px sans-serif'" in patched
    assert "outlineWidth: 2" in patched
    assert "showBackground: false" in patched
    assert "planetLabel.showBackground = new ConstantProperty(false)" in patched
    assert patch_app(patched) == patched

    # Verify the deterministic camera frame remains orthogonal for ordinary and near-vertical rays.
    import math
    for direction in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.2, 0.3, 0.93), (1e-8, 0.0, 1.0), (0.0, 0.0, -1.0)):
        norm = math.sqrt(sum(v * v for v in direction))
        d = tuple(v / norm for v in direction)
        axis = (0.0, 1.0, 0.0) if abs(d[2]) > 0.9999 else (0.0, 0.0, 1.0)
        dot = sum(axis[i] * d[i] for i in range(3))
        up = tuple(axis[i] - dot * d[i] for i in range(3))
        up_norm = math.sqrt(sum(v * v for v in up))
        if up_norm < 1e-12:
            axis = (1.0, 0.0, 0.0)
            dot = sum(axis[i] * d[i] for i in range(3))
            up = tuple(axis[i] - dot * d[i] for i in range(3))
            up_norm = math.sqrt(sum(v * v for v in up))
        up = tuple(v / up_norm for v in up)
        right = (d[1] * up[2] - d[2] * up[1], d[2] * up[0] - d[0] * up[2], d[0] * up[1] - d[1] * up[0])
        right_norm = math.sqrt(sum(v * v for v in right))
        assert abs(right_norm - 1.0) < 1e-9
        assert abs(sum(d[i] * up[i] for i in range(3))) < 1e-9
        assert abs(sum(d[i] * right[i] for i in range(3))) < 1e-9
        assert abs(sum(up[i] * right[i] for i in range(3))) < 1e-9
    print("Self-test passed: stable fixed-up tracking frame, orthogonal camera axes, plain 14px planet labels, existing-label restyle, and idempotency.")


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "frontend/src/App.tsx").is_file():
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")
    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "eclipse-web-starter"):
            candidate = candidate.resolve()
            if candidate not in seen:
                seen.add(candidate)
                if (candidate / "frontend/src/App.tsx").is_file():
                    return candidate
    raise FileNotFoundError("Could not locate eclipse-web-starter. Run from frontend/, project root, or repository root.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter root")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    path = root / "frontend/src/App.tsx"
    original = path.read_text(encoding="utf-8")
    updated = patch_app(original)
    if updated == original:
        print("Already applied: stable celestial tracking and plain planet labels V7 are active.")
        self_test()
        return 0
    if args.dry_run:
        print("DRY RUN OK. Would update frontend/src/App.tsx only.")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-celestial-tracking-labels-v7-{stamp}")
    shutil.copy2(path, backup)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        handle.write(updated)
        temporary = Path(handle.name)
    temporary.replace(path)

    print(f"Project: {root}")
    print("Updated: frontend/src/App.tsx")
    print(f"Backup: {backup.name}")
    print("Camera tracking now uses a deterministic local-up frame to prevent heading-driven roll; planet labels are plain 14px text with a star-like outline and no background box.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
