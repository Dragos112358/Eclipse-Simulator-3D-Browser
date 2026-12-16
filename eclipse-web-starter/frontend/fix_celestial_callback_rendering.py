#!/usr/bin/env python3
"""Stop Cesium celestial texture flicker by using dynamic position/radii properties.

The existing web scene was mutating ConstantPositionProperty every render frame.
Cesium considers that a constant/static geometry property and can invalidate its
static ellipsoid batching when the definition changes. CallbackPositionProperty
(isConstant=False) selects Cesium's DynamicEllipsoidGeometryUpdater, which keeps
one GPU primitive/material alive and updates only its model matrix. Radii are
also provided through a stable CallbackProperty so only scale changes per frame.

Run from frontend/, eclipse-web-starter/, or the project root:
    python3 fix_celestial_callback_rendering.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path


def find_project_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (
            (candidate / "frontend" / "src" / "App.tsx").is_file()
            and (candidate / "backend" / "app" / "celestial.py").is_file()
        ):
            return candidate
        nested = candidate / "eclipse-web-starter"
        if (
            (nested / "frontend" / "src" / "App.tsx").is_file()
            and (nested / "backend" / "app" / "celestial.py").is_file()
        ):
            return nested
    raise FileNotFoundError(
        "Nu gasesc proiectul eclipse-web-starter. Ruleaza installer-ul din frontend/ "
        "sau din radacina proiectului."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Anchor invalid pentru {label}: asteptam 1 aparitie, am gasit {count}.")
    return source.replace(old, new, 1)


def build_patched_app(source: str) -> str:
    if "CELESTIAL_DYNAMIC_CALLBACK_RENDER_FIX" in source:
        raise ValueError("Fix-ul CallbackPositionProperty pare deja instalat. Nu am modificat fisierul.")
    required_markers = (
        "CELESTIAL_VISUAL_DISTANCE_M = 50_000_000",
        "interpolateCelestialEcefKm",
        "celestialTargetsEcef",
        "position_ecef_samples_km",
    )
    missing = [marker for marker in required_markers if marker not in source]
    if missing:
        raise ValueError(
            "App.tsx nu corespunde versiunii cu interpolare ECEF. Lipsesc: " + ", ".join(missing)
        )

    source = replace_once(
        source,
        "  Cartesian3,\n  Cartographic,",
        "  Cartesian3,\n  CallbackPositionProperty,\n  CallbackProperty,\n  Cartographic,",
        "import-uri Cesium",
    )

    source = replace_once(
        source,
        "  const celestialSampleTimeRef = useRef<JulianDate | null>(null);\n  const celestialHorizonDipRef = useRef(0);",
        "  const celestialSampleTimeRef = useRef<JulianDate | null>(null);\n"
        "  // Stable mutable buffers read by Cesium's dynamic geometry updater.\n"
        "  // Never mutate a ConstantPositionProperty every frame: that makes Cesium\n"
        "  // invalidate static ellipsoid batches and can flash/re-upload textures.\n"
        "  const celestialRenderPositionsRef = useRef<Record<string, Cartesian3>>({});\n"
        "  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});\n"
        "  const celestialHorizonDipRef = useRef(0);",
        "buffer-e randare cereasca",
    )

    # The callback helpers are deliberately module-level and stable. The returned
    # Cartesian3 is copied into Cesium's scratch result to avoid per-frame garbage.
    helper_anchor = "const wrapLongitude = (value: number) => ((value + 180) % 360 + 360) % 360 - 180;\n"
    helper_block = helper_anchor + "\n" + r'''// CELESTIAL_DYNAMIC_CALLBACK_RENDER_FIX
function makeLiveCelestialPositionProperty(
  positions: Record<string, Cartesian3>,
  key: string,
): CallbackPositionProperty {
  return new CallbackPositionProperty((_time, result) => {
    const value = positions[key];
    return value ? Cartesian3.clone(value, result) : undefined;
  }, false);
}

function makeLiveCelestialRadiiProperty(
  radii: Record<string, Cartesian3>,
  key: string,
): CallbackProperty {
  return new CallbackProperty((_time, result) => {
    const value = radii[key];
    return value ? Cartesian3.clone(value, result) : undefined;
  }, false);
}
'''
    source = replace_once(source, helper_anchor, helper_block, "helper-e CallbackProperty")

    # Replace per-frame ConstantPositionProperty mutation with writes to the shared
    # vector buffers. The Cesium callback properties are created once per entity.
    old_frame = r'''            const bodyEntity = current.entities.getById(`celestial-${bodyName.toLowerCase()}`);
            if (bodyEntity) {
              if (bodyEntity.position instanceof ConstantPositionProperty) bodyEntity.position.setValue(bodyPosition);
              else bodyEntity.position = new ConstantPositionProperty(bodyPosition);
              bodyEntity.show = true;
            }
            if (bodyName === 'Saturn') {
              const rings = current.entities.getById('celestial-saturn-rings');
              if (rings) {
                if (rings.position instanceof ConstantPositionProperty) rings.position.setValue(bodyPosition);
                else rings.position = new ConstantPositionProperty(bodyPosition);
                rings.show = true;
              }
            }'''
    new_frame = r'''            const renderPosition = celestialRenderPositionsRef.current[bodyName];
            if (renderPosition) Cartesian3.clone(bodyPosition, renderPosition);
            else celestialRenderPositionsRef.current[bodyName] = Cartesian3.clone(bodyPosition);

            // Update apparent angular size without rebuilding EllipsoidGeometry.
            const bodyData = celestialPositionsRef.current[bodyName];
            if (bodyData) {
              const angularRadius = Math.asin(clamp(bodyData.physical_radius_km * 1000 / distanceM, 0, 1));
              const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * CELESTIAL_VISUAL_DISTANCE_M);
              const radiiBuffer = celestialRenderRadiiRef.current[bodyName];
              if (radiiBuffer) {
                radiiBuffer.x = visualRadiusM;
                radiiBuffer.y = visualRadiusM;
                radiiBuffer.z = visualRadiusM;
              } else {
                celestialRenderRadiiRef.current[bodyName] = new Cartesian3(visualRadiusM, visualRadiusM, visualRadiusM);
              }
            }

            const bodyEntity = current.entities.getById(`celestial-${bodyName.toLowerCase()}`);
            if (bodyEntity) bodyEntity.show = true;
            if (bodyName === 'Saturn') {
              const ringPosition = celestialRenderPositionsRef.current.SaturnRings;
              if (ringPosition) Cartesian3.clone(bodyPosition, ringPosition);
              else celestialRenderPositionsRef.current.SaturnRings = Cartesian3.clone(bodyPosition);
              const rings = current.entities.getById('celestial-saturn-rings');
              if (rings) rings.show = true;
            }'''
    source = replace_once(source, old_frame, new_frame, "actualizare frame celestial")

    # Replace request-time body entity setup. Dynamic position and dynamic radii
    # properties stay attached to the entity for its whole lifetime.
    old_body_block = r'''          const radii = new Cartesian3(visualRadiusM, visualRadiusM, visualRadiusM);
          const entityId = `celestial-${name.toLowerCase()}`;
          let entity = currentViewer.entities.getById(entityId);
          if (!entity) {
            entity = currentViewer.entities.add({
              id: entityId,
              name: `DE440 ${name}`,
              position,
              show: true,
              ellipsoid: {
                radii,
                material,
                fill: true,
                outline: false,
              },
              label: {
                text: name,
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
            });
          } else {
            if (entity.position instanceof ConstantPositionProperty) entity.position.setValue(position);
            else entity.position = new ConstantPositionProperty(position);
            // Keep the existing ellipsoid geometry and material. Replacing radii
            // with a new Property on every DE440 response forces Cesium to
            // rebuild the mesh and causes the texture to disappear/reappear.
            entity.show = true;
          }

          // Restore a missing label once. Do not recreate its Property objects
          // on every ephemeris response.
          if (!entity.label) {
            const restoredLabel = new LabelGraphics();
            restoredLabel.text = new ConstantProperty(name);
            restoredLabel.show = new ConstantProperty(true);
            restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
            restoredLabel.outlineWidth = new ConstantProperty(4);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
            restoredLabel.showBackground = new ConstantProperty(true);
            restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
            restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
            entity.label = restoredLabel;
          }'''

    new_body_block = r'''          // Seed stable buffers. Cesium reads these through isConstant=false
          // properties and updates the existing GPU primitive's model matrix.
          const positionBuffer = celestialRenderPositionsRef.current[name] ??
            (celestialRenderPositionsRef.current[name] = new Cartesian3());
          Cartesian3.clone(position, positionBuffer);
          const radiiBuffer = celestialRenderRadiiRef.current[name] ??
            (celestialRenderRadiiRef.current[name] = new Cartesian3());
          radiiBuffer.x = visualRadiusM;
          radiiBuffer.y = visualRadiusM;
          radiiBuffer.z = visualRadiusM;

          const entityId = `celestial-${name.toLowerCase()}`;
          let entity = currentViewer.entities.getById(entityId);
          if (!entity) {
            entity = currentViewer.entities.add({
              id: entityId,
              name: `DE440 ${name}`,
              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name),
              show: true,
              ellipsoid: {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
              },
              label: {
                text: name,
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
            });
          } else {
            if (!(entity.position instanceof CallbackPositionProperty)) {
              entity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name);
            }
            if (entity.ellipsoid && !(entity.ellipsoid.radii instanceof CallbackProperty)) {
              entity.ellipsoid.radii = makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name);
            }
            entity.show = true;
          }

          // Restore a missing label once. Do not recreate its Property objects
          // on every ephemeris response.
          if (!entity.label) {
            const restoredLabel = new LabelGraphics();
            restoredLabel.text = new ConstantProperty(name);
            restoredLabel.show = new ConstantProperty(true);
            restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
            restoredLabel.outlineWidth = new ConstantProperty(4);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
            restoredLabel.showBackground = new ConstantProperty(true);
            restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
            restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
            entity.label = restoredLabel;
          }'''
    source = replace_once(source, old_body_block, new_body_block, "creare entitati cu callback dinamic")

    # Saturn's rings also get a stable callback position. Their image/material is
    # kept alive; only transform and dimensions change as the ephemeris updates.
    old_ring_init = r'''          const ringId = 'celestial-saturn-rings';
          let ringEntity = currentViewer.entities.getById(ringId);
          if (!ringEntity) {
            ringEntity = currentViewer.entities.add({
              id: ringId,
              name: 'Saturn rings · DE440 orientation',
              position: saturnPosition,
              show: true,
              billboard: {
                image: SATURN_RINGS_TEXTURE,
                width: ringWidthM,
                height: ringHeightM,
                sizeInMeters: true,
                rotation: ringRotation,
              },
            });
          } else {
            if (ringEntity.position instanceof ConstantPositionProperty) {
              ringEntity.position.setValue(saturnPosition);
            } else {
              ringEntity.position = new ConstantPositionProperty(saturnPosition);
            }
            ringEntity.show = true;'''
    new_ring_init = r'''          const ringId = 'celestial-saturn-rings';
          const ringPositionBuffer = celestialRenderPositionsRef.current.SaturnRings ??
            (celestialRenderPositionsRef.current.SaturnRings = new Cartesian3());
          Cartesian3.clone(saturnPosition, ringPositionBuffer);
          let ringEntity = currentViewer.entities.getById(ringId);
          if (!ringEntity) {
            ringEntity = currentViewer.entities.add({
              id: ringId,
              name: 'Saturn rings · DE440 orientation',
              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, 'SaturnRings'),
              show: true,
              billboard: {
                image: SATURN_RINGS_TEXTURE,
                width: ringWidthM,
                height: ringHeightM,
                sizeInMeters: true,
                rotation: ringRotation,
              },
            });
          } else {
            if (!(ringEntity.position instanceof CallbackPositionProperty)) {
              ringEntity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, 'SaturnRings');
            }
            ringEntity.show = true;'''
    source = replace_once(source, old_ring_init, new_ring_init, "inel callback Saturn")

    # Clear render buffers when the viewer is destroyed; the next viewer starts clean.
    source = replace_once(
        source,
        "      celestialSampleTimeRef.current = null;\n      celestialHorizonDipRef.current = 0;",
        "      celestialSampleTimeRef.current = null;\n      celestialRenderPositionsRef.current = {};\n      celestialRenderRadiiRef.current = {};\n      celestialHorizonDipRef.current = 0;",
        "curatare buffere ceresti",
    ) if "      celestialSampleTimeRef.current = null;\n      celestialHorizonDipRef.current = 0;" in source else source

    # Actual source cleanup uses the following drone-state anchor. Keep the two
    # maps isolated from the next Cesium Viewer even if an older version omitted
    # the explicit celestialSampleTime reset.
    cleanup_anchor = "      droneStateRef.current = null;\n      cameraAnchorTransformRef.current = null;"
    cleanup_replacement = "      droneStateRef.current = null;\n      celestialRenderPositionsRef.current = {};\n      celestialRenderRadiiRef.current = {};\n      cameraAnchorTransformRef.current = null;"
    if cleanup_anchor in source:
        source = replace_once(source, cleanup_anchor, cleanup_replacement, "reset buffer la cleanup")

    return source


def main() -> int:
    try:
        root = find_project_root(Path.cwd().resolve())
        app_path = root / "frontend" / "src" / "App.tsx"
        original = app_path.read_text(encoding="utf-8")
        patched = build_patched_app(original)

        backup_root = Path.home() / ".eclipse-simulator-backups"
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = backup_root / f"celestial-callback-render-{timestamp}"
        backup_dir.mkdir(parents=True, exist_ok=False)
        backup_path = backup_dir / "App.tsx"
        backup_path.write_text(original, encoding="utf-8")

        fd, temp_name = tempfile.mkstemp(prefix="App.tsx.", suffix=".tmp", dir=app_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(patched)
            os.replace(temp_name, app_path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

        print("[OK] Celestial entities now use CallbackPositionProperty(isConstant=false).")
        print("[OK] Ellipsoid radii now use stable CallbackProperty buffers; Cesium reuses the GPU primitive.")
        print("[OK] Per-frame updates mutate Cartesian3 buffers only; no ConstantPositionProperty rebuild loop.")
        print("[OK] Saturn ring position also uses a stable callback property.")
        print(f"[OK] Backup: {backup_path}")
        print("Urmatorul pas: npm run build in frontend, apoi reincarca simulatorul cu Ctrl+F5.")
        return 0
    except Exception as exc:
        print(f"[EROARE] {exc}", file=sys.stderr)
        print("Nu am modificat fisierele proiectului.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
