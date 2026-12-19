#!/usr/bin/env python3
"""Repair the helper functions accidentally removed by Stabilization V2.

Run from frontend/ or place this file in eclipse-web-starter/frontend/.
It restores only the helper-function block from the timestamped pre-V2 backup
created by stabilize_sun_moon_discs_v2.py. It does NOT revert the V2 behavior.
"""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

START_MARKER = "/** Project an equirectangular lunar texture onto a camera-facing disc. */"
END_MARKER = "/**\n * Draw only the lunar silhouette that intersects the photosphere, clipped to"
INSERT_MARKER = "export class CelestialDiscRenderer {"

HELPERS = (
    "projectEquirectangularToDisc",
    "projectLitMoonDisc",
    "circleOverlapArea",
    "focalLengthPixels",
    "angularDiameterPixels",
    "pointOnRay",
    "projectDirectionToScreen",
)


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def find_frontend() -> Path:
    here = Path(__file__).resolve().parent
    roots = [here, *here.parents, Path.cwd().resolve(), *Path.cwd().resolve().parents]
    seen: set[Path] = set()
    for root in roots:
        for candidate in (root, root / "frontend", root / "eclipse-web-starter" / "frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (candidate / "src" / "celestial-disc-renderer.ts").is_file():
                return candidate
    fail("Nu gasesc src/celestial-disc-renderer.ts. Ruleaza scriptul din frontend/.")


def find_v2_backup(target: Path) -> Path:
    candidates = sorted(
        target.parent.glob(target.name + ".backup-stable-discs-v2-*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        fail(
            "Nu gasesc backup-ul creat de Stabilization V2: "
            "celestial-disc-renderer.ts.backup-stable-discs-v2-*. "
            "Nu modific nimic; pastreaza fisierul actual si trimite-mi backup-ul."
        )
    return candidates[0]


def extract_helpers(backup_text: str) -> str:
    start = backup_text.find(START_MARKER)
    if start < 0:
        fail("Backup-ul nu contine blocul asteptat de helper functions (START_MARKER).")
    end = backup_text.find(END_MARKER, start)
    if end < 0:
        fail("Backup-ul nu contine limita asteptata a blocului helper functions.")
    block = backup_text[start:end]
    missing = [name for name in HELPERS if f"function {name}(" not in block]
    if missing:
        fail("Backup incomplet; nu gasesc definitiile: " + ", ".join(missing))
    return block.rstrip() + "\n\n"


def main() -> None:
    frontend = find_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    backup = find_v2_backup(target)

    current = target.read_text(encoding="utf-8")
    backup_text = backup.read_text(encoding="utf-8")
    helper_block = extract_helpers(backup_text)

    missing = [name for name in HELPERS if f"function {name}(" not in current]
    if not missing:
        print("Helper functions sunt deja prezente. Nu am modificat fisierul.")
        print(f"Renderer: {target}")
        return

    # Restore the complete helper block from the exact pre-V2 backup. This is
    # narrower and safer than restoring the whole file: V2's stable billboards,
    # disabled eye adaptation, and V2 eclipse behavior remain intact.
    if INSERT_MARKER not in current:
        fail("Nu gasesc clasa CelestialDiscRenderer; fisierul pare modificat separat.")

    duplicate = [name for name in HELPERS if f"function {name}(" in current]
    if duplicate:
        fail("Exista un set partial/duplicat de helpers: " + ", ".join(duplicate))

    repaired = current.replace(INSERT_MARKER, helper_block + INSERT_MARKER, 1)

    # Confirm all referenced helper declarations are present exactly once.
    for name in HELPERS:
        count = repaired.count(f"function {name}(")
        if count != 1:
            fail(f"Validare esuata pentru {name}: numar definitii={count}.")

    # Confirm the V2 behavior was not rolled back.
    required_v2 = (
        "// STABLE_SOLAR_LUNAR_BILLBOARDS_V2",
        "function createBlackMoonCanvas(): HTMLCanvasElement",
        "private readonly blackMoonImageUrl = canvasToDataUrl(this.blackMoonCanvas);",
        "this.moonDisc.image = this.blackMoonImageUrl",
        "this.moonDisc.width = moonPixels;",
        "this.sunDisc.width = sunPixels;",
        "now - this.lastMoonPhaseUpdateAt >= 500",
    )
    absent = [token for token in required_v2 if token not in repaired]
    if absent:
        fail("Rendererul nu pare sa contina V2 complet; lipsesc: " + "; ".join(absent))

    # Eye adaptation must remain fully removed.
    forbidden = (
        "PostProcessStage",
        "EYE_ADAPTATION_FRAGMENT_SHADER",
        "eyeAdaptationStage",
        "eyeExposure",
        "lastEyeAdaptationAt",
        "updateEyeAdaptation",
        "eclipse-simulator-solar-eye-adaptation",
    )
    present = [token for token in forbidden if token in repaired]
    if present:
        fail("Eye adaptation pare sa fi ramas in renderer: " + ", ".join(present))

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    rollback = target.with_name(target.name + f".backup-repair-helpers-{stamp}")
    temp = target.with_name(target.name + ".tmp-repair-helpers")
    shutil.copy2(target, rollback)
    try:
        temp.write_text(repaired, encoding="utf-8", newline="\n")
        temp.replace(target)
        verified = target.read_text(encoding="utf-8")
        for name in HELPERS:
            if verified.count(f"function {name}(") != 1:
                raise RuntimeError(f"Dupa scriere lipseste sau este duplicat: {name}")
    except Exception as exc:
        if temp.exists():
            temp.unlink()
        shutil.copy2(rollback, target)
        fail(f"Repararea a esuat; am restaurat fisierul anterior. Detalii: {exc}")

    print("Repair pentru Stabilization V2 aplicat cu succes.")
    print(f"Fisier reparat: {target}")
    print(f"Backup-ul original V2 folosit: {backup}")
    print(f"Backup de siguranta al fisierului reparat: {rollback}")
    print("Restaurate: proiectia texturii Lunii, faza Lunii, geometria discurilor si proiectia pe ecran.")
    print("Pasii V2 raman activi: Luna neagra stabila in eclipsa; eye adaptation ramane eliminat.")
    print("Acum ruleaza: npm run build")


if __name__ == "__main__":
    main()
