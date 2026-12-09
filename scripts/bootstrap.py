#!/usr/bin/env python3
"""Publicación explícita de fixture ficticia en almacenes propios ya iniciados."""
import argparse
import os
import sys
from local_env import configure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('app', choices=['vectorial', 'grafos'])
    parser.add_argument('--package', help='Paquete vectorial local explícito; por defecto fixture ficticia')
    parser.add_argument('--dataset', help='Dataset gráfico local explícito; por defecto fixture ficticia')
    args = parser.parse_args()
    root = configure()
    if args.package and args.app != 'vectorial' or args.dataset and args.app != 'grafos':
        parser.error('Usa --package sólo con vectorial y --dataset sólo con grafos')
    if args.dataset:
        os.environ['GRAPH_DATASET_FILE'] = str((root / args.dataset).resolve())
    directory = root / 'apps' / args.app
    sys.path.insert(0, str(directory))
    if args.app == 'vectorial':
        if not os.getenv('OPENAI_API_KEY'):
            parser.exit(1, 'OPENAI_API_KEY requerida para crear embeddings de la fixture ficticia.\n')
        from anita.packages import load_package
        from anita.storage import Store
        store = Store()
        try:
            store.init()
            print(store.publish(load_package((root / args.package).resolve() if args.package else directory / 'fixtures/demo')))
        finally:
            store.q.close()
            store.ai.close()
    else:
        from prepare_graph import main as prepare
        prepare()


if __name__ == '__main__':
    main()
