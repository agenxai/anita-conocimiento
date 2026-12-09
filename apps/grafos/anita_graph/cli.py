import argparse
import json
import os
import secrets
from collections import Counter
from pathlib import Path
from .model import DEFAULT_DATASET, ROOT, load_dataset, project
from .queries import QUERIES, parameters


def main():
    parser = argparse.ArgumentParser(description="Modelo documental Anita; sin LLM ni API generativa")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "export", "import"):
        p = sub.add_parser(name)
        p.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
        if name == "export":
            p.add_argument("--output", type=Path, required=True)
    sub.add_parser("init-secret")
    sub.add_parser("list-queries")
    q = sub.add_parser("query")
    q.add_argument("name", choices=sorted(QUERIES))
    q.add_argument("--params", default="{}", help="Objeto JSON; nunca texto Cypher")
    args = parser.parse_args()
    try:
        if args.command == "init-secret":
            target = ROOT / ".secrets/neo4j_auth"
            target.parent.mkdir(mode=0o700, exist_ok=True)
            os.chmod(target.parent, 0o700)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as out:
                out.write("neo4j/" + secrets.token_hex(24) + "\n")
            result = {"created": str(target), "mode": "0600", "secret": "no mostrado"}
        elif args.command == "list-queries":
            result = {"queries": sorted(QUERIES)}
        elif args.command == "query":
            from .db import rows, statement, transaction
            values = json.loads(args.params)
            if not isinstance(values, dict):
                raise ValueError("--params debe ser objeto JSON")
            params = parameters(args.name, values)
            data = transaction([statement(QUERIES[args.name], params)])[0]
            result = {"query": args.name, "parameters": params, "rows": rows(data)}
            if args.name.startswith("graph-"):
                result["graphs"] = [item["graph"] for item in data["data"]]
            if args.name == "numeric":
                result["interpretation"] = "Evidencia documental condicionada; no es prescripción. Edad y fase se recuperan como condiciones distintas; no se infiere fase por edad ni se interpola. Unidad g sin periodicidad diaria añadida."
                if len(result["rows"]) > 1 and params["age"] is not None and params["stage"] is not None:
                    result["warning"] = "Varios candidatos con condiciones distintas (edad/fase); posible solapamiento. No se selecciona ni promedia uno automáticamente."
        else:
            dataset = load_dataset(args.dataset)
            graph = project(dataset, args.dataset.resolve().parent)
            if args.command == "import":
                from .db import import_graph
                result = import_graph(graph)
            elif args.command == "export":
                args.output.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n")
                result = {"export": str(args.output), "dataset_sha256": graph["dataset_sha256"]}
            else:
                result = {"valid": True, "dataset_sha256": graph["dataset_sha256"], "nodes": len(graph["nodes"]), "relationships": len(graph["relationships"]), "labels": dict(Counter(n["label"] for n in graph["nodes"]))}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError, TypeError, RuntimeError) as error:
        parser.exit(1, f"Error: {error}\n")
