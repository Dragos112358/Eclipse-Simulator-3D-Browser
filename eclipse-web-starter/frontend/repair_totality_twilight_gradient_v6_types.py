#!/usr/bin/env python3
"""Repair the Cesium PostProcessStageCollection.add typing error in V6.

Run from the frontend directory:
    python3 repair_totality_twilight_gradient_v6_types.py

The single PostProcessStage instance is retained before it is added to the
collection. This avoids assigning the collection's wider
(PostProcessStage | PostProcessStageComposite) return type to a PostProcessStage
field, while preserving the exact same stage, shader, uniforms and behavior.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import re
import sys

TARGET_RELATIVE = Path("src") / "eclipse-optical-effects.ts"
OLD_BLOCK = """    this.skyGradientStage = viewer.scene.postProcessStages.add(new PostProcessStage({
      name: 'eclipse-totality-dusk-sky-v6',
      fragmentShader: TOTALITY_SKY_FRAGMENT_SHADER,
      uniforms: {
        eclipseBlend: () => this.skyAmbienceBlend,
        moonCenter: () => this.skyMoonCenter,
        moonRadius: () => this.skyMoonRadius,
        viewportAspect: () => this.skyViewportAspect,
      },
    }));"""
NEW_BLOCK = """    const skyGradientStage = new PostProcessStage({
      name: 'eclipse-totality-dusk-sky-v6',
      fragmentShader: TOTALITY_SKY_FRAGMENT_SHADER,
      uniforms: {
        eclipseBlend: () => this.skyAmbienceBlend,
        moonCenter: () => this.skyMoonCenter,
        moonRadius: () => this.skyMoonRadius,
        viewportAspect: () => this.skyViewportAspect,
      },
    });
    this.skyGradientStage = skyGradientStage;
    viewer.scene.postProcessStages.add(skyGradientStage);"""


def locate_frontend() -> Path:
    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir,
        Path.cwd(),
        script_dir.parent,
        Path.cwd().parent,
    ]
    seen: set[Path] = set()
    for base in candidates:
        try:
            base = base.resolve()
        except OSError:
            continue
        if base in seen:
            continue
        seen.add(base)
        if (base / TARGET_RELATIVE).is_file():
            return base
    # Allow running from a parent workspace while still requiring an exact
    # frontend source filename and a nearby package.json.
    for base in (Path.cwd(), script_dir):
        try:
            matches = list(base.resolve().glob("*/frontend/src/eclipse-optical-effects.ts"))
        except OSError:
            matches = []
        if len(matches) == 1:
            return matches[0].parents[2]
    raise FileNotFoundError(
        "Nu gasesc src/eclipse-optical-effects.ts. Pune scriptul in frontend/ "
        "si ruleaza-l din acel director."
    )


def main() -> int:
    try:
        frontend = locate_frontend()
        target = frontend / TARGET_RELATIVE
        raw = target.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"EROARE: Nu pot citi fisierul sursa: {exc}", file=sys.stderr)
        return 1

    if text.count(OLD_BLOCK) == 1:
        updated = text.replace(OLD_BLOCK, NEW_BLOCK, 1)
        change = True
    elif text.count(OLD_BLOCK) == 0 and text.count(NEW_BLOCK) == 1:
        print("Corectia este deja instalata; nu modific nimic.")
        print(f"Fisier verificat: {target}")
        return 0
    else:
        print(
            "EROARE: continutul local nu corespunde blocului V6 asteptat "
            f"(bloc vechi: {text.count(OLD_BLOCK)}, bloc corectat: {text.count(NEW_BLOCK)}).",
            file=sys.stderr,
        )
        print("Nu am modificat fisierul. Pastreaza backup-ul si trimite-mi fisierul local.", file=sys.stderr)
        return 2

    # Structural checks: we keep exactly one stage instance, store it before
    # collection.add, and do not leave the incompatible assignment pattern.
    if updated.count("const skyGradientStage = new PostProcessStage({") != 1:
        print("EROARE: verificarea structurii stage-ului a esuat; fisierul nu a fost scris.", file=sys.stderr)
        return 3
    if updated.count("viewer.scene.postProcessStages.add(skyGradientStage);") != 1:
        print("EROARE: apelul add(stage) nu este unic; fisierul nu a fost scris.", file=sys.stderr)
        return 3
    if "this.skyGradientStage = viewer.scene.postProcessStages.add(" in updated:
        print("EROARE: atribuirea cu tip union a ramas; fisierul nu a fost scris.", file=sys.stderr)
        return 3
    required = [
        "private readonly skyGradientStage: PostProcessStage;",
        "this.skyGradientStage.enabled = false;",
        "this.skyGradientStage.enabled = blend > 0.001;",
        "this.viewer.scene.postProcessStages.remove(this.skyGradientStage);",
        "fragmentShader: TOTALITY_SKY_FRAGMENT_SHADER,",
    ]
    missing = [item for item in required if item not in updated]
    if missing:
        print("EROARE: lipsesc elemente V6 necesare: " + "; ".join(missing), file=sys.stderr)
        return 3

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-fix-postprocess-type-{stamp}")
    try:
        # Exclusive backup creation protects against accidental overwrite.
        with backup.open("xb") as handle:
            handle.write(raw)
        temp = target.with_name(target.name + ".tmp-fix-postprocess-type")
        temp.write_text(updated, encoding="utf-8", newline="")
        os.replace(temp, target)
    except OSError as exc:
        try:
            if 'temp' in locals() and temp.exists():
                temp.unlink()
        except OSError:
            pass
        print(f"EROARE la scriere: {exc}", file=sys.stderr)
        print("Fisierul original nu a fost suprascris intentionat.", file=sys.stderr)
        return 4

    # Verify the on-disk result after atomic replacement.
    written = target.read_text(encoding="utf-8")
    if NEW_BLOCK not in written or OLD_BLOCK in written:
        try:
            target.write_bytes(raw)
        except OSError:
            pass
        print("EROARE: verificarea dupa scriere a esuat; am incercat rollback.", file=sys.stderr)
        return 5

    print("Corectie TypeScript aplicata cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("PostProcessStage este creat separat, apoi adaugat in colectia Cesium.")
    print("Shaderul, gradientul, tranzitia si toate efectele eclipsei au ramas neschimbate.")
    print("Acum ruleaza: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
