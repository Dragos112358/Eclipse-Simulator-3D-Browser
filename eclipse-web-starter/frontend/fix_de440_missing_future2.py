#!/usr/bin/env python3
"""Repair the DE440 symmetric-sample typo and make polling gentler.

Run from the web project's frontend directory or repository root.
The script creates backups and validates the Python backend before writing.
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path


FRONTEND_REL = Path("frontend/src/App.tsx")
BACKEND_REL = Path("backend/app/celestial.py")


def locate_project_root() -> Path:
    here = Path.cwd().resolve()
    candidates = [here, *here.parents]
    for candidate in candidates:
        if (candidate / FRONTEND_REL).is_file() and (candidate / BACKEND_REL).is_file():
            return candidate
        # When launched from frontend/ or backend/.
        if candidate.name in {"frontend", "backend"}:
            parent = candidate.parent
            if (parent / FRONTEND_REL).is_file() and (parent / BACKEND_REL).is_file():
                return parent
    raise FileNotFoundError(
        "Nu gasesc frontend/src/App.tsx si backend/app/celestial.py. "
        "Ruleaza installer-ul din folderul frontend sau din radacina proiectului."
    )


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def patch_backend(source: str) -> tuple[str, bool]:
    # The previous installer accidentally wrote the two characters "\\n"
    # inside a Python comment, so the future2_apparent assignment became part
    # of the comment and was never executed.
    malformed = (
        r"        # The legacy future2 variable now carries the symmetric t-h sample.\n"
        r"        future2_apparent = observer_at_next2.observe(body).apparent()"
    )
    corrected = (
        "        # The legacy future2 variable now carries the symmetric t-h sample.\n"
        "        future2_apparent = observer_at_next2.observe(body).apparent()"
    )

    if malformed in source:
        source = source.replace(malformed, corrected, 1)
        changed = True
    else:
        changed = False

    # Recover safely if a variant has the comment without the assignment.
    assignment_re = re.compile(r"(?m)^\s*future2_apparent\s*=\s*observer_at_next2\.observe\(body\)\.apparent\(\)\s*$")
    if not assignment_re.search(source):
        future_line = "        future_apparent = observer_at_next.observe(body).apparent()"
        if future_line not in source:
            raise RuntimeError("Nu gasesc linia future_apparent din calculul DE440; backend-ul nu a fost modificat.")
        if "observer_at_next2 = observer.at(t_next2)" not in source:
            raise RuntimeError("Lipseste observer_at_next2; nu pot repara sigur interpolarea simetrica.")
        source = source.replace(
            future_line,
            future_line + "\n        future2_apparent = observer_at_next2.observe(body).apparent()",
            1,
        )
        changed = True

    # Detect and fix only the exact escaped-newline defect; never accept an
    # assignment that still occurs on a commented source line.
    lines = source.splitlines()
    valid_assignment_lines = [
        line for line in lines
        if re.match(r"^\s*future2_apparent\s*=", line)
    ]
    if not valid_assignment_lines:
        raise RuntimeError("Atribuirea future2_apparent nu este activa; backend-ul nu a fost modificat.")

    try:
        ast.parse(source, filename="celestial.py")
        compile(source, "celestial.py", "exec")
    except SyntaxError as exc:
        raise RuntimeError(f"Backend-ul nu trece verificarea de sintaxa: {exc}") from exc

    # Confirm the centered-difference inputs used by the body calculations exist.
    required = (
        "t_next2 = module.ts.tt_jd",
        "observer_at_next2 = observer.at(t_next2)",
        "future2_altitude, future2_azimuth, future2_distance = future2_apparent.altaz",
    )
    missing = [item for item in required if item not in source]
    if missing:
        raise RuntimeError("Lipsesc ancore pentru esantionul simetric: " + ", ".join(missing))

    return source, changed


def patch_frontend(source: str) -> tuple[str, bool, list[str]]:
    changed = False
    notes: list[str] = []

    # Reduce the successful polling ceiling from 4 requests/s to 2 requests/s.
    old_rate = "scheduleNext(clockRate > 0 ? clamp(250_000 / clockRate, 250, 1500) : 1500);"
    new_rate = "scheduleNext(clockRate > 0 ? clamp(500_000 / clockRate, 500, 2000) : 2000);"
    if old_rate in source:
        source = source.replace(old_rate, new_rate, 1)
        changed = True
        notes.append("Rata maxima de interogare DE440 a fost redusa de la 4/s la 2/s.")
    elif new_rate in source:
        notes.append("Rata DE440 este deja limitata la maximum 2 cereri/s.")
    elif "scheduleNext(clockRate > 0 ? clamp(" in source:
        raise RuntimeError("Formula de polling DE440 este diferita de versiunea asteptata; frontend-ul nu a fost modificat.")
    else:
        raise RuntimeError("Nu gasesc programarea urmatoarei interogari DE440; frontend-ul nu a fost modificat.")

    # Do not destroy the last valid sky sample on a transient API failure.
    old_failure = '''          // Never leave stale bodies at a previous date or observer position.
          celestialPositionsRef.current = {};
          celestialSampleTimeRef.current = null;
          const failedViewer = viewerRef.current;
          if (failedViewer && !failedViewer.isDestroyed()) {
            for (const bodyName of ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune']) {
              const staleEntity = failedViewer.entities.getById(`celestial-${bodyName.toLowerCase()}`);
              if (staleEntity) staleEntity.show = false;
            }
            const staleRings = failedViewer.entities.getById('celestial-saturn-rings');
            if (staleRings) staleRings.show = false;
          }
          setOpticsBodyInfo(null);
          if (opticsTargetRef.current !== 'Free (None)') {
            setOpticsError(`DE440 update failed: ${errorMessage(requestError)}`);
          }
          scheduleNext(1500);'''
    new_failure = '''          // Keep the last valid DE440 sample visible during a transient failure.
          // The animation loop continues to extrapolate it between successful samples.
          if (opticsTargetRef.current !== 'Free (None)') {
            setOpticsError(`DE440 update failed: ${errorMessage(requestError)}`);
          }
          scheduleNext(2000);'''
    if old_failure in source:
        source = source.replace(old_failure, new_failure, 1)
        changed = True
        notes.append("Obiectele nu mai dispar la o eroare temporara; se pastreaza ultima pozitie DE440 valida.")
    elif new_failure in source:
        notes.append("Pastrarea ultimei pozitii valide la erori temporare este deja activa.")
    else:
        raise RuntimeError("Blocul de tratare a erorilor DE440 nu corespunde; frontend-ul nu a fost modificat.")

    # Clear the DE440 panel error once a request succeeds again.
    success_anchor = "        celestialSampleTimeRef.current = ephemerisSampleTime;"
    success_replacement = success_anchor + "\n        if (opticsTargetRef.current !== 'Free (None)') setOpticsError('');"
    if success_anchor in source and success_replacement not in source:
        source = source.replace(success_anchor, success_replacement, 1)
        changed = True
        notes.append("Mesajul de eroare DE440 se sterge dupa prima actualizare reusita.")
    elif success_replacement in source:
        notes.append("Resetarea erorii dupa o actualizare reusita este deja activa.")
    else:
        raise RuntimeError("Nu gasesc ancora pentru confirmarea esantionului DE440.")

    return source, changed, notes


def main() -> int:
    root = locate_project_root()
    backend_path = root / BACKEND_REL
    frontend_path = root / FRONTEND_REL

    backend_original = backend_path.read_text(encoding="utf-8")
    frontend_original = frontend_path.read_text(encoding="utf-8")

    # Validate all transformations before creating backups or changing files.
    backend_patched, backend_changed = patch_backend(backend_original)
    frontend_patched, frontend_changed, notes = patch_frontend(frontend_original)

    if not backend_changed and not frontend_changed:
        print("[OK] Reparatiile sunt deja aplicate. Nu a fost nevoie de modificari.")
        return 0

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = Path.home() / ".eclipse-simulator-backups" / f"de440-recovery-{timestamp}"
    backup_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backend_path, backup_root / "celestial.py")
    shutil.copy2(frontend_path, backup_root / "App.tsx")

    # Write both validated files only after both patches have passed checks.
    try:
        if backend_changed:
            atomic_write(backend_path, backend_patched)
        if frontend_changed:
            atomic_write(frontend_path, frontend_patched)
    except Exception:
        # Restore both original files if either atomic replacement fails.
        atomic_write(backend_path, backend_original)
        atomic_write(frontend_path, frontend_original)
        raise

    print("[OK] Reparat: future2_apparent este acum executat ca esantion t-h, nu comentariu Python.")
    print("[OK] Backend celestial.py trece verificarea AST si compile().")
    for note in notes:
        print("[OK] " + note)
    print(f"[OK] Backup: {backup_root}")
    print("Urmatorii pasi: npm run build in frontend si reporneste Uvicorn in backend.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[EROARE] {exc}", file=sys.stderr)
        print("Nu s-a aplicat nicio modificare daca validarea a esuat.", file=sys.stderr)
        raise SystemExit(1)
