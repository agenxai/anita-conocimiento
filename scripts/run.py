#!/usr/bin/env python3
"""Inicia exactamente un proceso; Ctrl+C lo termina sin watcher."""
import argparse
import os
import sys
from local_env import configure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('app', choices=['portal', 'vectorial', 'grafos'])
    args = parser.parse_args()
    root = configure()
    if args.app != 'portal' and not os.getenv('OPENAI_API_KEY'):
        parser.exit(1, 'OPENAI_API_KEY requerida en el entorno; no se busca en otros proyectos.\n')
    configs = {
        'portal': (root, 'portal.app:create_app', '18100', True),
        'vectorial': (root / 'apps/vectorial', 'anita.service:app', '18101', False),
        'grafos': (root / 'apps/grafos', 'app.api:create_app', '18102', True),
    }
    directory, module, port, factory = configs[args.app]
    os.chdir(directory)
    command = [sys.executable, '-m', 'uvicorn', module, '--host', '127.0.0.1', '--port', port, '--no-access-log']
    if factory:
        command.append('--factory')
    os.execv(sys.executable, command)


if __name__ == '__main__':
    main()
