"""Cliente HTTP local 5.26; importación completa en una transacción ACID."""
import base64
import json
import os
import stat
from pathlib import Path
import urllib.error
import urllib.request
from collections import Counter
from .model import LABELS, RELATIONS, ROOT

URL = os.environ.get("GRAPH_URL", "http://127.0.0.1:17480/db/neo4j/tx/commit")
AUTH_FILE = Path(os.environ.get("GRAPH_AUTH_FILE", str(ROOT / ".secrets/neo4j_auth")))


def credentials():
    info = AUTH_FILE.lstat()
    if stat.S_IMODE(info.st_mode) != 0o600 or (os.getuid() != 0 and info.st_uid != os.getuid()) or not stat.S_ISREG(info.st_mode):
        raise ValueError("Archivo de credenciales propio debe ser regular, del usuario actual y modo0600")
    value = AUTH_FILE.read_text().strip()
    if not value.startswith("neo4j/") or len(value.split("/", 1)[1]) < 16:
        raise ValueError("Formato/longitud de credencial inválidos")
    return value.replace("/", ":", 1)


def transaction(statements):
    auth = base64.b64encode(credentials().encode()).decode()
    body = json.dumps({"statements": statements}, ensure_ascii=False).encode()
    request = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json", "Authorization": "Basic " + auth})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=60) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Neo4j HTTP {error.code}; verificar autenticación/runtime") from None
    except urllib.error.URLError:
        raise RuntimeError("Neo4j local no disponible en127.0.0.1:17474") from None
    if data.get("errors"):
        errors = [{"code": item["code"], "message": item["message"]} for item in data["errors"]]
        raise RuntimeError(json.dumps(errors, ensure_ascii=False))
    return data["results"]


def statement(cypher, params=None):
    return {"statement": cypher, "parameters": params or {}, "resultDataContents": ["row", "graph"]}


def import_graph(graph):
    # Validación del paquete y proyección completas antes de cualquier escritura.
    transaction([statement("CREATE CONSTRAINT anita_entity_uid IF NOT EXISTS FOR (n:AnitaEntity) REQUIRE n.uid IS UNIQUE")])
    ns = graph["namespace"]
    statements = [statement("MATCH (n:AnitaEntity {namespace:$namespace}) DETACH DELETE n", {"namespace": ns})]
    for label in sorted(LABELS):
        batch = [n["properties"] for n in graph["nodes"] if n["label"] == label]
        if batch:
            statements.append(statement(f"UNWIND $nodes AS properties CREATE (n:AnitaEntity:{label}) SET n=properties", {"nodes": batch}))
    for rel in sorted(RELATIONS):
        batch = [r for r in graph["relationships"] if r["type"] == rel]
        if batch:
            statements.append(statement(f"UNWIND $edges AS edge MATCH (a:AnitaEntity {{uid:edge.start}}),(b:AnitaEntity {{uid:edge.end}}) CREATE (a)-[r:{rel}]->(b) SET r=edge.properties", {"edges": batch}))
    transaction(statements)
    return {"namespace": ns, "dataset_sha256": graph["dataset_sha256"], "nodes": len(graph["nodes"]), "relationships": len(graph["relationships"]), "labels": dict(Counter(n["label"] for n in graph["nodes"]))}


def rows(result):
    return [dict(zip(result["columns"], item["row"])) for item in result["data"]]
