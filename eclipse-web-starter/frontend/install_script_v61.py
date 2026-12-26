#!/usr/bin/env python3
"""V61 installer: move scene warning/notice messages to the upper-right area.

Run from eclipse-web-starter/frontend:
  python3 install_script_v61.py --self-test
  python3 install_script_v61.py --dry-run
  python3 install_script_v61.py

Only src/style.css is modified. App.tsx and the notice logic are untouched.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
from pathlib import Path
import shutil
import sys
import tempfile

MARKER = "/* SCENE_NOTICE_TOP_RIGHT_V61"
BASE_RULE = (
    ".scene-notice { position: absolute; z-index: 5; left: 20px; bottom: 56px; "
    "max-width: min(440px, calc(100vw - 40px)); padding: 9px 12px; "
    "border: 1px solid rgba(231,177,98,.38); border-radius: 4px; "
    "background: rgba(46,31,16,.82); color: #f0d0a1; font: 10px/1.45 var(--mono); }"
)
PATCH = r'''

/* SCENE_NOTICE_TOP_RIGHT_V61
   Keep transient warnings/notices in the upper-right information area.
   The desktop offset leaves the compass clear; tablet and mobile layouts
   move the notice below the top controls rather than back to the bottom-left. */
.scene-notice {
  top: 18px;
  right: 126px;
  bottom: auto;
  left: auto;
  max-width: min(460px, calc(100vw - 600px));
  z-index: 12;
}

@media (max-width: 1199px) {
  .scene-notice {
    top: 106px;
    right: 132px;
    max-width: min(360px, calc(100vw - 480px));
  }
}

@media (max-width: 760px) {
  .scene-notice {
    top: 204px;
    right: 10px;
    max-width: min(340px, calc(100vw - 20px));
  }
}
'''


def transform(source: str) -> str:
    if MARKER in source:
        return source
    count = source.count(BASE_RULE)
    if count != 1:
        raise ValueError(
            "Nu am găsit exact o singură regulă .scene-notice așteptată în src/style.css "
            f"(găsite: {count}). Fișierul local pare diferit; nu am modificat nimic."
        )
    updated = source.rstrip() + PATCH
    if MARKER not in updated:
        raise AssertionError("Markerul patch-ului lipsește după aplicare.")
    if updated.count(MARKER) != 1:
        raise AssertionError("Markerul patch-ului nu este unic.")
    for required in (
        "top: 18px;", "right: 126px;", "bottom: auto;", "left: auto;",
        "@media (max-width: 1199px)", "@media (max-width: 760px)",
        "top: 204px;", "right: 10px;",
    ):
        if required not in updated:
            raise AssertionError(f"Lipsește declarația CSS necesară: {required}")
    return updated


def self_test() -> None:
    synthetic = "/* test */\n" + BASE_RULE + "\n"
    result = transform(synthetic)
    assert MARKER in result
    assert result.count(MARKER) == 1
    assert transform(result) == result, "Patch-ul nu este idempotent."
    assert BASE_RULE in result, "Regula originală a fost eliminată în mod neașteptat."
    try:
        transform("/* unrelated stylesheet */\n")
    except ValueError:
        pass
    else:
        raise AssertionError("Self-test: un stylesheet fără ancora a fost acceptat.")
    print("[V61] SELF-TEST PASSED")
    print("[V61] Patch idempotent; ancore validate; doar poziționarea .scene-notice este vizată.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Mută mesajele scene-notice în dreapta sus.")
    parser.add_argument("--self-test", action="store_true", help="Rulează testele interne fără să atingă fișierele proiectului.")
    parser.add_argument("--dry-run", action="store_true", help="Validează patch-ul fără să scrie fișierul.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        if args.dry_run:
            print("[V61] --dry-run ignorat: self-test-ul nu modifică fișiere.")
        return 0

    project_root = Path.cwd()
    target = project_root / "src" / "style.css"
    if not target.is_file():
        print("[V61] EROARE: nu găsesc src/style.css. Rulează scriptul din folderul frontend.", file=sys.stderr)
        return 2

    try:
        original = target.read_text(encoding="utf-8")
        updated = transform(original)
    except (OSError, UnicodeError, ValueError, AssertionError) as exc:
        print(f"[V61] EROARE: {exc}", file=sys.stderr)
        return 2

    if updated == original:
        print("[V61] Patch-ul este deja instalat. Nu s-a schimbat nimic.")
        return 0

    if args.dry_run:
        print("[V61] DRY-RUN PASSED")
        print(f"[V61] Fișier vizat: {target}")
        print("[V61] Modificare planificată: doar poziționarea .scene-notice în dreapta sus.")
        print("[V61] Niciun fișier nu a fost modificat.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = Path.home() / "EclipseSimulatorBackups" / f"V61_scene-notice_{stamp}"
    backup_root.mkdir(parents=True, exist_ok=False)
    backup_path = backup_root / "style.css"
    try:
        shutil.copy2(target, backup_path)
        fd, tmp_name = tempfile.mkstemp(prefix=".style.css.v61.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(updated)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except Exception as exc:
        print(f"[V61] EROARE la scriere: {exc}", file=sys.stderr)
        print(f"[V61] Backup-ul, dacă a fost creat: {backup_path}", file=sys.stderr)
        return 3

    print("[V61] INSTALARE REUȘITĂ")
    print(f"[V61] Fișier modificat: {target}")
    print(f"[V61] Backup: {backup_path}")
    print("[V61] App.tsx și logica mesajelor nu au fost modificate.")
    print("[V61] Rulează acum: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
