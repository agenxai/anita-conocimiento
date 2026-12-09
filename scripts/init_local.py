#!/usr/bin/env python3
"""Crea secretos propios. No lee ni sobrescribe configuración existente."""
from pathlib import Path
import os
import secrets

ROOT = Path(__file__).resolve().parents[1]


def create(path, value):
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f'Conservado: {path.relative_to(ROOT)}')
        return
    with os.fdopen(descriptor, 'w') as out:
        out.write(value)
    print(f'Creado: {path.relative_to(ROOT)} (0600; valor no mostrado)')


def main():
    folder = ROOT / '.secrets'
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink():
        raise SystemExit('El directorio .secrets no puede ser enlace simbólico')
    os.chmod(folder, 0o700)
    create(ROOT / '.env', 'KNOWLEDGE_DB_PASSWORD=' + secrets.token_hex(24) + '\nKNOWLEDGE_PROFILE=synthetic\n')
    create(folder / 'neo4j_auth', 'neo4j/' + secrets.token_hex(24) + '\n')


if __name__ == '__main__':
    main()
