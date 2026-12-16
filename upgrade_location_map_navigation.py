#!/usr/bin/env python3
"""Upgrade Location Placement so its map supports left-button drag panning and cursor-anchored zoom.

Run from Proiect_Eclipsa_desktop:
    python3 upgrade_location_map_navigation.py

The script changes only the Location Placement component and its CSS, and creates
backups outside the repository before writing anything.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No files have been modified."
        )
    return source.replace(old, new, 1)


def locate_web_root() -> Path:
    here = Path.cwd()
    script_dir = Path(__file__).resolve().parent
    for candidate in (
        here,
        here / "eclipse-web-starter",
        script_dir,
        script_dir / "eclipse-web-starter",
    ):
        if (candidate / "frontend/src/components/location-placement/LocationPlacement.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not find frontend/src/components/location-placement/LocationPlacement.tsx. "
        "First run install_location_placement.py, then run this upgrade from "
        "Proiect_Eclipsa_desktop or eclipse-web-starter."
    )


def main() -> int:
    web_root = locate_web_root()
    component_path = web_root / "frontend/src/components/location-placement/LocationPlacement.tsx"
    css_path = web_root / "frontend/src/components/location-placement/location-placement.css"
    if not css_path.is_file():
        raise FileNotFoundError(f"Location Placement CSS was not found: {css_path}")

    component = component_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")
    if "/* MAP_DRAG_PAN_AND_CURSOR_ZOOM */" in component:
        print("Map drag/zoom navigation is already installed. No files changed.")
        return 0

    component = replace_once(
        component,
        """  const [mapImageFailed, setMapImageFailed] = useState(false);
  const [mapTransform, setMapTransform] = useState<MapTransform>({ zoom: 1, x: 0, y: 0 });
  const mapPointerRef = useRef<MapPointer | null>(null);
  const suppressSearchRef = useRef(false);""",
        """  const [mapImageFailed, setMapImageFailed] = useState(false);
  const [mapTransform, setMapTransform] = useState<MapTransform>({ zoom: 1, x: 0, y: 0 });
  const [isMapDragging, setIsMapDragging] = useState(false);
  const mapAreaRef = useRef<HTMLDivElement>(null);
  const mapPointerRef = useRef<MapPointer | null>(null);
  const suppressSearchRef = useRef(false);""",
        "map navigation state",
    )

    old_start = "  const handleMapPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {"
    old_end = "  const useCurrentLocation = () => {"
    if component.count(old_start) != 1 or component.count(old_end) != 1:
        raise RuntimeError("Could not uniquely locate the existing map pointer handlers. No files were modified.")
    start = component.index(old_start)
    end = component.index(old_end)
    if end <= start:
        raise RuntimeError("Map pointer handler boundaries are in the wrong order. No files were modified.")

    new_handlers = """  /* MAP_DRAG_PAN_AND_CURSOR_ZOOM */
  const zoomMapAt = (clientX: number, clientY: number, factor: number) => {
    const area = mapAreaRef.current;
    if (!area) return;
    const rect = area.getBoundingClientRect();
    const anchorX = clientX - rect.left - rect.width / 2;
    const anchorY = clientY - rect.top - rect.height / 2;

    setMapTransform((current) => {
      const zoom = Math.min(8, Math.max(1, current.zoom * factor));
      const ratio = zoom / current.zoom;
      const maxPanX = Math.max(0, rect.width * (zoom - 1) / 2);
      const maxPanY = Math.max(0, rect.height * (zoom - 1) / 2);
      const x = anchorX * (1 - ratio) + current.x * ratio;
      const y = anchorY * (1 - ratio) + current.y * ratio;
      return {
        zoom,
        x: Math.min(maxPanX, Math.max(-maxPanX, x)),
        y: Math.min(maxPanY, Math.max(-maxPanY, y)),
      };
    });
  };

  const zoomMapBy = (factor: number) => {
    const rect = mapAreaRef.current?.getBoundingClientRect();
    if (!rect) return;
    zoomMapAt(rect.left + rect.width / 2, rect.top + rect.height / 2, factor);
  };

  const handleMapPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement | null)?.closest('.location-map-zoom')) return;
    // Left drag pans the map; a short left click still selects coordinates.
    // Right drag remains available as an alternative pan gesture.
    if (event.button !== 0 && event.button !== 2) return;

    event.preventDefault();
    mapPointerRef.current = {
      pointerId: event.pointerId,
      button: event.button,
      startX: event.clientX,
      startY: event.clientY,
      startOffsetX: mapTransform.x,
      startOffsetY: mapTransform.y,
      moved: false,
    };
    setIsMapDragging(false);
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handleMapPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = mapPointerRef.current;
    if (!pointer || pointer.pointerId !== event.pointerId) return;

    const dx = event.clientX - pointer.startX;
    const dy = event.clientY - pointer.startY;
    if (!pointer.moved && Math.hypot(dx, dy) > 4) {
      pointer.moved = true;
      setIsMapDragging(true);
    }
    if (!pointer.moved) return;

    const rect = mapAreaRef.current?.getBoundingClientRect();
    if (!rect) return;
    setMapTransform((current) => {
      // Keep the map covering the viewport: dragging cannot expose empty edges.
      const maxPanX = Math.max(0, rect.width * (current.zoom - 1) / 2);
      const maxPanY = Math.max(0, rect.height * (current.zoom - 1) / 2);
      const x = pointer.startOffsetX + dx;
      const y = pointer.startOffsetY + dy;
      return {
        ...current,
        x: Math.min(maxPanX, Math.max(-maxPanX, x)),
        y: Math.min(maxPanY, Math.max(-maxPanY, y)),
      };
    });
  };

  const handleMapPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = mapPointerRef.current;
    if (!pointer || pointer.pointerId !== event.pointerId) return;
    mapPointerRef.current = null;
    setIsMapDragging(false);

    // A right click is never a location pick. A moved left pointer is a pan.
    if (pointer.button !== 0 || pointer.moved) return;

    const rect = event.currentTarget.getBoundingClientRect();
    const localX = (event.clientX - rect.left - rect.width / 2 - mapTransform.x) / mapTransform.zoom + rect.width / 2;
    const localY = (event.clientY - rect.top - rect.height / 2 - mapTransform.y) / mapTransform.zoom + rect.height / 2;
    const normalizedX = Math.min(1, Math.max(0, localX / rect.width));
    const normalizedY = Math.min(1, Math.max(0, localY / rect.height));
    const longitude = normalizedX * 360 - 180;
    const latitude = 90 - normalizedY * 180;
    setDraftCoordinates(latitude, longitude);
  };

  const handleMapWheel = (event: ReactWheelEvent<HTMLDivElement>) => {
    event.preventDefault();
    // Zoom toward the point under the pointer, just like a desktop map.
    zoomMapAt(event.clientX, event.clientY, Math.exp(-event.deltaY * 0.0012));
  };

"""
    component = component[:start] + new_handlers + component[end:]

    component = replace_once(
        component,
        """          className="location-map-area"
          onPointerDown={handleMapPointerDown}
          onPointerMove={handleMapPointerMove}
          onPointerUp={handleMapPointerUp}
          onPointerCancel={() => { mapPointerRef.current = null; }}
          onContextMenu={(event) => event.preventDefault()}
          onWheel={handleMapWheel}""",
        """          ref={mapAreaRef}
          className={`location-map-area ${isMapDragging ? 'is-dragging' : ''}`}
          onPointerDown={handleMapPointerDown}
          onPointerMove={handleMapPointerMove}
          onPointerUp={handleMapPointerUp}
          onPointerCancel={() => { mapPointerRef.current = null; setIsMapDragging(false); }}
          onLostPointerCapture={() => { mapPointerRef.current = null; setIsMapDragging(false); }}
          onContextMenu={(event) => event.preventDefault()}
          onWheel={handleMapWheel}""",
        "map viewport pointer wiring",
    )
    component = replace_once(
        component,
        "LEFT CLICK · PICK LOCATION &nbsp;|&nbsp; RIGHT DRAG · PAN MAP &nbsp;|&nbsp; SCROLL · ZOOM",
        "DRAG · PAN MAP &nbsp;|&nbsp; CLICK · PICK LOCATION &nbsp;|&nbsp; SCROLL · ZOOM",
        "map interaction hint",
    )
    component = replace_once(
        component,
        """<button type="button" onClick={() => setMapTransform((current) => ({ ...current, zoom: Math.min(5, current.zoom * 1.25) }))} aria-label="Zoom in">+</button>
            <button type="button" onClick={() => setMapTransform((current) => ({ ...current, zoom: Math.max(1, current.zoom / 1.25) }))} aria-label="Zoom out">−</button>""",
        """<button type="button" onClick={() => zoomMapBy(1.25)} aria-label="Zoom in">+</button>
            <button type="button" onClick={() => zoomMapBy(1 / 1.25)} aria-label="Zoom out">−</button>""",
        "map zoom buttons",
    )
    css = replace_once(
        css,
        """.location-map-area {
  position: relative;
  width: 100%;
  height: clamp(270px, 51vh, 590px);
  min-height: 230px;
  overflow: hidden;
  border: 1px solid #2d4d69;
  border-radius: 2px;
  background: #080d27;
  cursor: crosshair;
  touch-action: pan-y;
  user-select: none;
}""",
        """.location-map-area {
  position: relative;
  width: 100%;
  height: clamp(270px, 51vh, 590px);
  min-height: 230px;
  overflow: hidden;
  border: 1px solid #2d4d69;
  border-radius: 2px;
  background: #080d27;
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.location-map-area.is-dragging {
  cursor: grabbing;
}""",
        "map pan cursor and touch behavior",
    )

    checks = {
        "left drag pans": "if (event.button !== 0 && event.button !== 2) return;" in component,
        "left click still picks": "if (pointer.button !== 0 || pointer.moved) return;" in component,
        "pointer capture": "event.currentTarget.setPointerCapture(event.pointerId);" in component,
        "cursor anchored wheel zoom": "zoomMapAt(event.clientX, event.clientY" in component,
        "zoom buttons use helper": "onClick={() => zoomMapBy(1.25)}" in component,
        "pan bounds": "maxPanX" in component and "maxPanY" in component,
        "drag cursor state": ".location-map-area.is-dragging" in css,
        "reset button preserved": "setMapTransform({ zoom: 1, x: 0, y: 0 })" in component,
        "coordinate conversion preserved": "const longitude = normalizedX * 360 - 180;" in component,
    }
    if not all(checks.values()):
        failures = [name for name, passed in checks.items() if not passed]
        raise RuntimeError("Validation failed: " + ", ".join(failures) + ". No files were modified.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = Path.home() / ".eclipse-simulator-backups" / f"map-navigation-{stamp}"
    for path in (component_path, css_path):
        target = backup_root / path.relative_to(web_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    component_path.write_text(component, encoding="utf-8")
    css_path.write_text(css, encoding="utf-8")

    print("Location Placement map navigation upgraded successfully.")
    print(f"Project: {web_root}")
    print(f"Backups: {backup_root}")
    print("Updated:")
    print(f"  - {component_path.relative_to(web_root)}")
    print(f"  - {css_path.relative_to(web_root)}")
    print("Interactions:")
    print("  - Left-click: select coordinates")
    print("  - Left-button drag: pan the map")
    print("  - Right-button drag: pan the map")
    print("  - Mouse wheel: zoom toward the cursor")
    print("  - + / -: zoom around the map centre")
    print("  - Pan is constrained so empty edges are not exposed")
    print("\nNext: run `npm run build` in frontend/, then restart Vite if needed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
