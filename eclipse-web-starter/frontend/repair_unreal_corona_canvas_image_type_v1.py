#!/usr/bin/env python3
"""Repair the Cesium Billboard.image assignment in the Unreal-corona V1 installer."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import re
import sys

TARGET_RELATIVE = Path('src') / 'eclipse-optical-effects.ts'
ASSIGNMENT_PATTERN = re.compile(r"(?m)^([ \t]*)this\.corona\.image = processedCanvas;[ \t]*$")
NEW_STATEMENT = "this.corona.image = processedCanvas.toDataURL('image/png');"


def fail(message: str) -> None:
    print(f'EROARE: {message}', file=sys.stderr)
    raise SystemExit(1)


def locate_frontend() -> Path:
    candidates = [Path(__file__).resolve().parent, Path.cwd().resolve()]
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / TARGET_RELATIVE).is_file():
            return candidate
        nested = candidate / 'frontend'
        if (nested / TARGET_RELATIVE).is_file():
            return nested
    fail('Nu gasesc frontend/src/eclipse-optical-effects.ts. Pune scriptul in frontend/ sau ruleaza-l din frontend/.')
    raise AssertionError('unreachable')


def main() -> None:
    frontend = locate_frontend()
    target = frontend / TARGET_RELATIVE
    try:
        original = target.read_text(encoding='utf-8')
    except OSError as exc:
        fail(f'Nu pot citi {target}: {exc}')

    if original.count(NEW_STATEMENT) == 1:
        print('Reparatia este deja aplicata; nu am modificat fisierul.')
        print(f'Fisier: {target}')
        return
    matches = list(ASSIGNMENT_PATTERN.finditer(original))
    if len(matches) != 1:
        fail(
            "Nu gasesc exact o singura atribuire 'this.corona.image = processedCanvas;'. "
            'Fisierul pare diferit de versiunea Unreal Corona V1; nu am modificat nimic.'
        )

    match = matches[0]
    indent = match.group(1)
    updated = original[:match.start()] + indent + NEW_STATEMENT + original[match.end():]
    if ASSIGNMENT_PATTERN.search(updated):
        fail('A ramas o atribuire veche dupa patch; fisierul nu a fost scris.')
    if updated.count(NEW_STATEMENT) != 1:
        fail('Verificarea noii atribuiri a esuat; fisierul nu a fost scris.')
    if 'processedCanvas.toDataURL(\'image/png\')' not in updated:
        fail('Nu am putut confirma serializarea PNG; fisierul nu a fost scris.')

    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    backup = target.with_name(f'{target.name}.backup-corona-canvas-type-{stamp}')
    try:
        backup.write_text(original, encoding='utf-8')
        temporary = target.with_name(target.name + '.repair-tmp')
        temporary.write_text(updated, encoding='utf-8')
        os.replace(temporary, target)
    except OSError as exc:
        try:
            if 'temporary' in locals() and temporary.exists():
                temporary.unlink()
        except OSError:
            pass
        fail(f'Nu am putut salva patch-ul: {exc}')

    # Read-after-write verification; restore backup if verification fails.
    try:
        written = target.read_text(encoding='utf-8')
    except OSError as exc:
        try:
            target.write_text(original, encoding='utf-8')
        except OSError:
            pass
        fail(f'Nu pot verifica fisierul scris: {exc}')
    if written.count(NEW_STATEMENT) != 1 or ASSIGNMENT_PATTERN.search(written):
        try:
            target.write_text(original, encoding='utf-8')
        except OSError:
            pass
        fail('Verificarea dupa scriere a esuat; am incercat restaurarea din continutul original.')

    print('Reparatie aplicata cu succes: canvas-ul procesat este transmis catre Cesium ca PNG data URL.')
    print(f'Fisier modificat: {target}')
    print(f'Backup: {backup}')
    print('Neschimbate: shaderul Unreal, masca de opacitate, coroana, gradientul cerului si pragurile Diamond/Bailey.')
    print('Acum ruleaza: npm run build')


if __name__ == '__main__':
    main()
