#!/usr/bin/env python3
"""Fix Cesium LabelGraphics Property typing in the planet-label restore patch."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sys

SENTINEL = "// CELESTIAL LABEL RESTORE PATCH: keep names visible after entity reuse."

BROKEN_BLOCK = """          // CELESTIAL LABEL RESTORE PATCH: keep names visible after entity reuse.
          // Older live entities can survive a hot reload without their LabelGraphics.
          // Recreate a missing label and reassert its visibility/style on every ephemeris refresh.
          if (entity) {
            if (!entity.label) {
              entity.label = {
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
              };
            } else {
              entity.label.text = name;
              entity.label.show = true;
              entity.label.font = 'bold 14px sans-serif';
              entity.label.fillColor = Color.WHITE;
              entity.label.outlineColor = Color.BLACK;
              entity.label.outlineWidth = 4;
              entity.label.style = LabelStyle.FILL_AND_OUTLINE;
              entity.label.pixelOffset = new Cartesian2(0, -24);
              entity.label.disableDepthTestDistance = Number.POSITIVE_INFINITY;
              entity.label.showBackground = true;
              entity.label.backgroundColor = new Color(0.02, 0.04, 0.08, 0.82);
              entity.label.backgroundPadding = new Cartesian2(5, 3);
            }
          }
"""

FIXED_BLOCK = """          // CELESTIAL LABEL RESTORE PATCH: keep names visible after entity reuse.
          // Cesium LabelGraphics fields are Property objects, not raw strings/numbers.
          if (entity) {
            const restoredLabel = entity.label ?? new LabelGraphics();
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
          }
"""


def find_app(current: Path) -> Path:
    for base in (current, *current.parents):
        if base.name.lower() == "frontend" and (base / "src" / "App.tsx").is_file():
            return base / "src" / "App.tsx"
        if (base / "frontend" / "src" / "App.tsx").is_file():
            return base / "frontend" / "src" / "App.tsx"
        if base.name.lower() == "src" and (base / "App.tsx").is_file() and base.parent.name.lower() == "frontend":
            return base / "App.tsx"
    raise FileNotFoundError("Nu gasesc frontend/src/App.tsx. Ruleaza din folderul frontend sau dintr-un subfolder al proiectului.")


def main() -> int:
    try:
        app_path = find_app(Path.cwd().resolve())
    except FileNotFoundError as exc:
        print(f"[EROARE] {exc}")
        return 2

    source = app_path.read_text(encoding="utf-8")
    if SENTINEL not in source:
        print("[EROARE] Nu gasesc patch-ul anterior pentru etichete. Nu am modificat niciun fisier.")
        print("Verifica daca restore_planet_labels.py a fost rulat in acest proiect.")
        return 3
    if source.count(BROKEN_BLOCK) != 1:
        print("[EROARE] Blocul cu tipurile gresite nu corespunde exact. Nu am modificat niciun fisier.")
        print("Trimite-mi continutul din App.tsx din zona etichetelor, aproximativ liniile 2150-2210.")
        return 4

    updated = source.replace(BROKEN_BLOCK, FIXED_BLOCK, 1)

    # LabelGraphics is the Cesium class; ConstantProperty is already imported in this project.
    if "  LabelGraphics,\n" not in updated:
        if updated.count("  LabelStyle,\n") != 1:
            print("[EROARE] Nu gasesc importul LabelStyle in formatul asteptat. Nu am modificat niciun fisier.")
            return 5
        updated = updated.replace("  LabelStyle,\n", "  LabelGraphics,\n  LabelStyle,\n", 1)

    # Guard against accidentally leaving the previous invalid assignments in place.
    if "restoredLabel.text = name" in updated or "entity.label.text = name" in updated:
        print("[EROARE] Au ramas atribuiri incompatibile in sursa transformata. Nu am modificat niciun fisier.")
        return 6

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = Path.home() / ".eclipse-simulator-backups" / f"planet-labels-types-{timestamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / "App.tsx"
    shutil.copy2(app_path, backup_path)

    temp_path = app_path.with_suffix(app_path.suffix + ".tmp")
    temp_path.write_text(updated, encoding="utf-8", newline="")
    os.replace(temp_path, app_path)

    print("[OK] Am reparat tipurile Cesium LabelGraphics folosind ConstantProperty.")
    print("[OK] Etichetele raman atasate entitatilor existente si vizibile.")
    print(f"[OK] Backup: {backup_path}")
    print("Acum ruleaza: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
