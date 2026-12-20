#!/usr/bin/env python3
"""Complete the DE441 default switch, safely handling a partially applied V1.

Place this script in eclipse-web-starter/frontend/ (or eclipse-web-starter/)
and run it with Python 3. It preflights every required change before writing,
then creates backups for each file that actually changes.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys

BACKUP_TAG = "backup-de441-default-v2"
PROJECT_ROOT: Path


def find_project_root() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [here, here.parent, here.parent.parent, Path.cwd().resolve(), Path.cwd().resolve().parent]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "backend/app/settings.py").is_file() and (candidate / "frontend/src/App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc eclipse-web-starter. Pune scriptul in frontend/ sau in radacina eclipse-web-starter."
    )


def read_text(path: Path) -> tuple[str, str, bytes]:
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return raw.decode("utf-8").replace("\r\n", "\n"), newline, raw


def replace_literal(text: str, old: str, new: str, description: str) -> str:
    if old not in text:
        if new in text:
            return text
        raise RuntimeError(f"Nu gasesc nici varianta veche, nici cea noua pentru: {description}")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Fragment ambiguu pentru {description}: {count} aparitii.")
    return text.replace(old, new, 1)


def patch_main_year_validation(text: str) -> str:
    marker = "class CelestialPositionsRequest"
    start = text.find(marker)
    if start < 0:
        raise RuntimeError("Nu gasesc clasa CelestialPositionsRequest in backend/app/main.py")
    end = text.find("\ndef resolve_original_server_path", start)
    if end < 0:
        raise RuntimeError("Nu gasesc limita clasei CelestialPositionsRequest in backend/app/main.py")
    block = text[start:end]

    field_pattern = re.compile(
        r"(?m)^(?P<indent>[ \t]*)year\s*:\s*int\s*=\s*Field\(\s*ge\s*=\s*-?\d+\s*,\s*le\s*=\s*-?\d+\s*\)\s*$"
    )
    matches = list(field_pattern.finditer(block))
    if len(matches) != 1:
        raise RuntimeError(
            "Nu pot identifica unic campul year din CelestialPositionsRequest "
            f"(aparitii gasite: {len(matches)})."
        )
    match = matches[0]
    indent = match.group("indent")
    replacement = f"{indent}year: int = Field(ge=-13200, le=17191)"
    updated_block = block[:match.start()] + replacement + block[match.end():]

    # Correct the adjacent explanatory comment, regardless of indentation.
    updated_block = re.sub(
        r"(?m)^(?P<indent>[ \t]*)# JPL DE440 covers 1550 through 2650; reject dates outside its actual span\.$",
        lambda m: f"{m.group('indent')}# JPL DE441 coverage in astronomical year numbering (year 0 = 1 BCE).",
        updated_block,
    )
    return text[:start] + updated_block + text[end:]


def patch_requirements(text: str) -> str:
    # 1.53 includes both multi-segment DE441 support and the observe()/apparent()
    # correction needed by this project. 1.51 alone is not sufficient here.
    pattern = re.compile(r"(?m)^skyfield\s*>=\s*[0-9.]+\s*,\s*<\s*2\s*$")
    matches = list(pattern.finditer(text))
    if not matches:
        if re.search(r"(?m)^skyfield\s*>=\s*1\.53\s*,\s*<\s*2\s*$", text):
            return text
        raise RuntimeError("Nu gasesc cerinta Skyfield in backend/requirements.txt")
    if len(matches) != 1:
        raise RuntimeError(f"Cerinta Skyfield este ambigua: {len(matches)} aparitii")
    m = matches[0]
    return text[:m.start()] + "skyfield>=1.53,<2" + text[m.end():]


def patch_app(text: str) -> str:
    old_gate = "event.year >= 1550 && event.year <= 2650"
    new_gate = "event.year >= -13200 && event.year <= 17191"
    if old_gate in text:
        if text.count(old_gate) != 1:
            raise RuntimeError("Gate-ul istoric din App.tsx apare de mai multe ori.")
        text = text.replace(old_gate, new_gate, 1)
    elif new_gate not in text:
        raise RuntimeError("Nu gasesc gate-ul de ani pentru pozitiile astronomice din App.tsx")
    return text.replace("DE440", "DE441")


def patch_readme(text: str) -> str:
    text = text.replace("de440.bsp", "de441.bsp").replace("DE440", "DE441")
    text = text.replace("1550–2650", "-13200–17191").replace("1550-2650", "-13200–17191")
    text = text.replace(
        "The browser starter is configured for **JPL DE441** by default. The backend's default supported date validation for celestial positions is -13200–17191.",
        "The browser starter defaults to **JPL DE441** and validates celestial-position requests to -13200–17191 using astronomical year numbering (year 0 = 1 BCE).",
    )
    text = text.replace(
        "The request contains UTC date/time and observer latitude, longitude and elevation. The year is validated against the configured DE441 range (-13200–17191).",
        "The request contains UTC date/time and observer latitude, longitude and elevation. The year is validated against the DE441 range (-13200–17191, astronomical year numbering; year 0 = 1 BCE).",
    )
    return text


def build_updates(project: Path) -> dict[Path, str]:
    updates: dict[Path, str] = {}

    def load(relative: str) -> str:
        path = project / relative
        if not path.is_file():
            raise FileNotFoundError(f"Fisier lipsa: {relative}")
        text, _, _ = read_text(path)
        return text

    updates[project / "backend/app/settings.py"] = replace_literal(
        load("backend/app/settings.py"),
        'os.getenv("ECLIPSE_EPHEMERIS", "de440.bsp")',
        'os.getenv("ECLIPSE_EPHEMERIS", "de441.bsp")',
        "default ECLIPSE_EPHEMERIS",
    )
    updates[project / "backend/app/engine.py"] = replace_literal(
        load("backend/app/engine.py"),
        'self.ephemeris_name = "de440.bsp"',
        'self.ephemeris_name = "de441.bsp"',
        "engine fallback ephemeris",
    )
    updates[project / "backend/app/celestial.py"] = replace_literal(
        load("backend/app/celestial.py"),
        'ephemeris_name: str = "de440.bsp"',
        'ephemeris_name: str = "de441.bsp"',
        "celestial position fallback ephemeris",
    )
    updates[project / "backend/app/main.py"] = patch_main_year_validation(load("backend/app/main.py"))
    updates[project / "backend/requirements.txt"] = patch_requirements(load("backend/requirements.txt"))
    updates[project / "docker-compose.yml"] = replace_literal(
        load("docker-compose.yml"),
        "ECLIPSE_EPHEMERIS: de440.bsp",
        "ECLIPSE_EPHEMERIS: de441.bsp",
        "Docker Compose ephemeris",
    )

    env_example_path = project / "backend/.env.example"
    env_text = load("backend/.env.example")
    env_text = env_text.replace("de440.bsp", "de441.bsp")
    updates[env_example_path] = env_text

    fetch_path = project / "scripts/fetch-ephemerides.py"
    fetch_text = load("scripts/fetch-ephemerides.py")
    if "de440.bsp" in fetch_text:
        fetch_text = fetch_text.replace("de440.bsp", "de441.bsp")
    updates[fetch_path] = fetch_text

    app_path = project / "frontend/src/App.tsx"
    updates[app_path] = patch_app(load("frontend/src/App.tsx"))

    readme_path = project.parent / "README.md"
    if readme_path.is_file():
        readme_text, _, _ = read_text(readme_path)
        updates[readme_path] = patch_readme(readme_text)

    # Only switch explicit local overrides that still say DE440.
    for env_path in (project / ".env", project / "backend/.env", project.parent / ".env"):
        if env_path.is_file():
            env_text, _, _ = read_text(env_path)
            patched = re.sub(
                r"(?m)^(\s*ECLIPSE_EPHEMERIS\s*=\s*)de440\.bsp(\s*)$",
                r"\1de441.bsp\2",
                env_text,
                flags=re.IGNORECASE,
            )
            if patched != env_text:
                updates[env_path] = patched

    return updates


def main() -> int:
    global PROJECT_ROOT
    try:
        PROJECT_ROOT = find_project_root()
        updates = build_updates(PROJECT_ROOT)  # preflight all files before writing any
        changed = 0
        for path, new_text in updates.items():
            old_text, newline, old_raw = read_text(path)
            if new_text == old_text:
                print(f"DEJA ACTUALIZAT: {path.relative_to(PROJECT_ROOT) if path.is_relative_to(PROJECT_ROOT) else path}")
                continue
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = path.with_name(f"{path.name}.{BACKUP_TAG}-{stamp}")
            suffix = 1
            while backup.exists():
                backup = path.with_name(f"{path.name}.{BACKUP_TAG}-{stamp}-{suffix}")
                suffix += 1
            backup.write_bytes(old_raw)
            path.write_bytes(new_text.replace("\n", newline).encode("utf-8"))
            print(f"MODIFICAT: {path}")
            print(f"  backup: {backup.name}")
            changed += 1

        print("\nConfigurare DE441 aplicata/verificata.")
        print(f"Fisiere modificate acum: {changed}")
        print("API: -13200 .. 17191 (numerotare astronomica; anul 0 = 1 BCE).")
        print("Skyfield minim: 1.53 (multi-segment DE441 + fix pentru observe/apparent).")
        print("Server.py pinned a ramas nemodificat.")
        print("Urmatorul pas: creeaza un virtualenv si instaleaza backend/requirements.txt in el.")
        return 0
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        print("Nu continua cu descarcarea kernelului sau pornirea backend-ului pana nu rezolvi eroarea.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
