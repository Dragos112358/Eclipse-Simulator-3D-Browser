#!/usr/bin/env python3
"""Eclipse Simulator V62 installer: auto-dismiss scene notices after 10 seconds.

Run from eclipse-web-starter/frontend:
  python3 install_script_v62.py --self-test
  python3 install_script_v62.py --dry-run
  python3 install_script_v62.py

Only src/App.tsx is modified. Each new notice resets the timer; cleanup cancels
older timers so an earlier notice cannot dismiss a newer one.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
from pathlib import Path
import shutil
import sys
import tempfile

VERSION = "V62"
MARKER = "// SCENE_NOTICE_AUTO_DISMISS_V62"
ANCHOR = "  const [mapNotice, setMapNotice] = useState('');\n"
INSERT = ANCHOR + '''\n  // SCENE_NOTICE_AUTO_DISMISS_V62\n  // Keep scene notices readable, then dismiss them automatically. A changed\n  // notice restarts the timer; cleanup prevents an older timer clearing a newer one.\n  useEffect(() => {\n    if (!mapNotice) return;\n    const noticeTimeout = window.setTimeout(() => setMapNotice(''), 10_000);\n    return () => window.clearTimeout(noticeTimeout);\n  }, [mapNotice]);\n'''


def transform(source: str) -> str:
    if MARKER in source:
        return source
    if "useEffect" not in source[:1200] or "from 'react'" not in source[:1200]:
        raise ValueError("Importul React useEffect nu a fost găsit în App.tsx.")
    count = source.count(ANCHOR)
    if count != 1:
        raise ValueError(
            "Nu am găsit exact ancora mapNotice așteptată în src/App.tsx "
            f"(găsite: {count}). Fișierul local pare diferit; nu am modificat nimic."
        )
    updated = source.replace(ANCHOR, INSERT, 1)
    if updated.count(MARKER) != 1:
        raise AssertionError("Markerul patch-ului lipsește sau nu este unic.")
    for required in (
        "window.setTimeout(() => setMapNotice(''), 10_000)",
        "window.clearTimeout(noticeTimeout)",
        "}, [mapNotice]);",
    ):
        if required not in updated:
            raise AssertionError(f"Lipsește comportamentul necesar: {required}")
    return updated


def self_test() -> None:
    synthetic = (
        "import { useEffect, useState } from 'react';\n"
        "function App() {\n"
        "  const [mapNotice, setMapNotice] = useState('');\n"
        "  return null;\n"
        "}\n"
    )
    result = transform(synthetic)
    assert MARKER in result
    assert result.count(MARKER) == 1
    assert "10_000" in result
    assert "window.clearTimeout(noticeTimeout)" in result
    assert transform(result) == result, "Patch-ul nu este idempotent."
    try:
        transform("import React from 'react';\nfunction App() { return null; }\n")
    except ValueError:
        pass
    else:
        raise AssertionError("Self-test: un App.tsx fără ancora mapNotice a fost acceptat.")
    print("[V62] SELF-TEST PASSED")
    print("[V62] Notificările dispar după 10 secunde; un mesaj nou resetează timpul.")
    print("[V62] Timer-ele anterioare sunt anulate; patch-ul este idempotent.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Ascunde automat notificările scenei după 10 secunde.")
    parser.add_argument("--self-test", action="store_true", help="Rulează testele interne fără să atingă fișierele proiectului.")
    parser.add_argument("--dry-run", action="store_true", help="Validează patch-ul fără să scrie fișierul.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        if args.dry_run:
            print("[V62] --dry-run ignorat: self-test-ul nu modifică fișiere.")
        return 0

    project_root = Path.cwd()
    target = project_root / "src" / "App.tsx"
    if not target.is_file():
        print("[V62] EROARE: nu găsesc src/App.tsx. Rulează scriptul din folderul frontend.", file=sys.stderr)
        return 2

    try:
        original = target.read_text(encoding="utf-8")
        updated = transform(original)
    except (OSError, UnicodeError, ValueError, AssertionError) as exc:
        print(f"[V62] EROARE: {exc}", file=sys.stderr)
        return 2

    if updated == original:
        print("[V62] Patch-ul este deja instalat. Nu s-a schimbat nimic.")
        return 0

    if args.dry_run:
        print("[V62] DRY-RUN PASSED")
        print(f"[V62] Fișier vizat: {target}")
        print("[V62] Modificare planificată: notificările scenei dispar automat după 10 secunde.")
        print("[V62] Niciun fișier nu a fost modificat.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = Path.home() / "EclipseSimulatorBackups" / f"V62_scene-notice-timeout_{stamp}"
    try:
        backup_root.mkdir(parents=True, exist_ok=False)
        backup_path = backup_root / "App.tsx"
        shutil.copy2(target, backup_path)
        fd, tmp_name = tempfile.mkstemp(prefix=".App.tsx.v62.", suffix=".tmp", dir=str(target.parent))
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
        print(f"[V62] EROARE la scriere: {exc}", file=sys.stderr)
        if "backup_path" in locals():
            print(f"[V62] Backup-ul, dacă a fost creat: {backup_path}", file=sys.stderr)
        return 3

    print("[V62] INSTALARE REUȘITĂ")
    print(f"[V62] Fișier modificat: {target}")
    print(f"[V62] Backup: {backup_path}")
    print("[V62] Notificările din dreapta sus dispar automat după 10 secunde.")
    print("[V62] Rulează acum: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
