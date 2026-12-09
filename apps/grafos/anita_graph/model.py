"""Contrato declarativo, validación y proyección determinista al property graph."""
import base64
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "fixtures/demo/dataset.json"
FIELDS = ("topic", "question", "stage_raw", "keywords", "short_answer", "detailed_answer")
METRICS = {"feed_consumption", "body_weight"}
LABELS = {"Dataset", "SourceFile", "SourceRow", "FAQ", "Topic", "Stage", "Brand", "SourceCell", "ProductOccurrence", "DocumentedHomology", "NumericObservation"}
RELATIONS = {"CONTAINS_SOURCE", "HAS_ROW", "HAS_CELL", "SUPPORTED_BY", "ABOUT_TOPIC", "APPLIES_TO_STAGE", "OF_BRAND", "MENTIONS", "COMPETITOR_REFERENCE", "FINCA_REFERENCE", "HAS_OBSERVATION", "HAS_FAQ", "HAS_HOMOLOGY"}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def normalize(value):
    return " ".join(value.split()).casefold()


def stage_names(raw):
    return ["levante", "postura"] if raw == "levantepostura" else [raw]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_dataset(path=DEFAULT_DATASET):
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    validate(data, path.parent)
    return data


def source_bytes(source, base):
    relative = Path(source["path"])
    require(not relative.is_absolute() and ".." not in relative.parts, "Ruta de fuente fuera del paquete")
    path = (base / relative).resolve()
    require(path.is_relative_to(base.resolve()), "Fuente fuera del paquete (symlink)")
    return path.read_bytes()


def unique(items, key, label):
    ids = [item[key] for item in items]
    require(len(ids) == len(set(ids)), f"ID duplicado: {label}")


def validate(data, base):
    require(type(data.get("schema_version")) is int and data["schema_version"] == 1, "schema_version no soportada")
    require(re.fullmatch(r"anita-[a-z0-9-]{1,40}", data.get("namespace", "")) is not None, "Namespace inválido")
    require(isinstance(data.get("revision"), str) and bool(data["revision"]), "Revision requerida")
    for field in ("sources", "faqs", "homology_rows", "numeric_observations"):
        require(isinstance(data.get(field), list), f"Lista requerida: {field}")
        unique(data[field], "id", field)
    source_map = {}
    for s in data["sources"]:
        require(re.fullmatch(r"[a-z0-9-]+", s["id"]) is not None, "ID fuente inválido")
        require(s["kind"] in {"faq", "homology"}, "Tipo fuente inválido")
        raw = source_bytes(s, base)
        require(len(raw) == s["byte_length"] and sha(raw) == s["sha256"], f"Hash/bytes incorrectos: {s['id']}")
        lines = raw.decode("utf-8").splitlines()
        require(lines and lines[0] == s["header_raw"], "Encabezado no coincide")
        require(len(lines) - 1 == s["data_rows"], "Número de filas no coincide")
        source_map[s["id"]] = (s, lines)
    mapped = set()
    faq_map = {}
    for f in data["faqs"]:
        require(set(f["fields"]) == set(FIELDS), "FAQ necesita seis campos nominales")
        require(all(isinstance(v, str) and v for v in f["fields"].values()), "Campos FAQ vacíos/inválidos")
        s, lines = source_map[f["source_id"]]
        require(s["kind"] == "faq", "FAQ sobre fuente incorrecta")
        require(type(f["line"]) is int and 2 <= f["line"] <= len(lines), "Línea FAQ inválida")
        require(",".join(f["fields"][key] for key in FIELDS) == lines[f["line"] - 1], f"Agrupación no reversible {f['id']}")
        require(f["status"] in {"approved", "quarantined"}, "Estado FAQ inválido")
        require(isinstance(f["quarantine_reason"], str), "Motivo cuarentena inválido")
        require((f["status"] == "quarantined") == bool(f["quarantine_reason"]), "Cuarentena requiere motivo; aprobada no lo lleva")
        identity = (f["source_id"], f["line"])
        require(identity not in mapped, "Fila duplicada")
        mapped.add(identity)
        faq_map[f["id"]] = f
    for h in data["homology_rows"]:
        s, lines = source_map[h["source_id"]]
        require(s["kind"] == "homology", "Homología sobre fuente incorrecta")
        require(type(h["line"]) is int and 2 <= h["line"] <= len(lines), "Línea homología inválida")
        cells = next(csv.reader([lines[h["line"] - 1]]))
        require(h["cells"] == cells and len(cells) == 6 and bool(cells[0].strip()), "Celdas homología no coinciden")
        require(len(next(csv.reader([s["header_raw"]]))) == 6, "Seis marcas requeridas")
        identity = (h["source_id"], h["line"])
        require(identity not in mapped, "Fila duplicada")
        mapped.add(identity)
    require(mapped == {(sid, line) for sid, (_, lines) in source_map.items() for line in range(2, len(lines) + 1)}, "Filas fuente no representadas")
    numeric = data["numeric_observations"]
    for n in numeric:
        f = faq_map[n["faq_id"]]
        require(n["metric"] in METRICS and n["unit"] == "g", "Métrica/unidad no soportada")
        require(type(n["minimum"]) in (int, float) and type(n["maximum"]) in (int, float) and 0 <= n["minimum"] <= n["maximum"], "Intervalo numérico inválido")
        require(n["age_kind"] in {"range", "point", "unspecified"}, "Tipo edad inválido")
        lo, hi = n["age_min"], n["age_max"]
        if n["age_kind"] == "unspecified":
            require(lo is None and hi is None, "Edad no especificada no admite límites")
        else:
            require(type(lo) is int and type(hi) is int and 0 <= lo <= hi, "Intervalo edad inválido")
            require((lo == hi) == (n["age_kind"] == "point"), "Punto/rango edad inconsistente")
        text = f["fields"]["short_answer"] + "\n" + f["fields"]["detailed_answer"]
        require(isinstance(n["excerpt"], str) and n["excerpt"] and n["excerpt"] in text, "Extracto numérico sin soporte literal")
        require(n["caveat"] and n["caveat"] in text, "Condición sin soporte literal")
        # Tres gramáticas documentales explícitas. Asociación gramatical, no bolsa
        # de tokens: la edad nunca puede convertirse en gramos ni fase heredada.
        band = re.fullmatch(r"(\d+)–(\d+) g \((\d+)–(\d+)(?: semanas)?\)", n["excerpt"])
        phase = re.fullmatch(r"(\d+)–(\d+) g en (.+)", n["excerpt"])
        point = re.fullmatch(r"(\d+) sem (\d+)–(\d+) g", n["excerpt"])
        if band:
            vmin, vmax, amin, amax = map(int, band.groups())
            expected = ("feed_consumption", vmin, vmax, "range", amin, amax, None)
        elif phase:
            vmin, vmax, phase_name = phase.groups()
            expected = ("feed_consumption", int(vmin), int(vmax), "unspecified", None, None, phase_name)
        elif point:
            age, vmin, vmax = map(int, point.groups())
            expected = ("body_weight", vmin, vmax, "point", age, age, None)
        else:
            raise ValueError("Gramática numérica no soportada; requiere ampliar extractor explícito")
        actual = (n["metric"], n["minimum"], n["maximum"], n["age_kind"], lo, hi, n["stage"])
        require(actual == expected, "Valor/unidad/edad/fase no coincide con asociación literal del extracto")
        require(n["stage"] is None or n["stage"] in stage_names(f["fields"]["stage_raw"]), "Fase no soportada por FAQ")
    for i, a in enumerate(numeric):
        for b in numeric[i + 1:]:
            if (a["faq_id"], a["metric"], a["stage"], a["age_kind"]) != (b["faq_id"], b["metric"], b["stage"], b["age_kind"]):
                continue
            overlaps = a["age_min"] is None or max(a["age_min"], b["age_min"]) <= min(a["age_max"], b["age_max"])
            require(not overlaps, "Observaciones duplicadas o intervalos contradictorios en igual contexto")
    return data


def project(data, base):
    """Produce nodos/aristas serializables; ninguna extracción LLM ni fuzzy matching."""
    nodes, edges = {}, {}
    namespace = data["namespace"]

    def node(label, id_, **properties):
        uid = namespace + "/" + id_
        record = {"uid": uid, "label": label, "properties": {"uid": uid, "id": id_, "namespace": namespace, **properties}}
        if uid in nodes:
            require(nodes[uid] == record, f"Colisión de identidad {uid}")
        nodes[uid] = record
        return uid

    def edge(type_, start, end, **properties):
        key = type_ + ":" + start + ":" + end
        edges[key] = {"type": type_, "start": start, "end": end, "properties": properties}

    digest = sha(canonical(data))
    dataset = node("Dataset", "dataset", revision=data["revision"], dataset_sha256=digest, schema_version=1)
    rows = {}
    for s in data["sources"]:
        raw = source_bytes(s, base)
        sf = node("SourceFile", s["id"], path=s["path"], sha256=s["sha256"], byte_length=s["byte_length"], header_raw=s["header_raw"], kind=s["kind"], original_base64=base64.b64encode(raw).decode())
        edge("CONTAINS_SOURCE", dataset, sf)
        for line, text in enumerate(raw.decode("utf-8").splitlines()[1:], 2):
            row = node("SourceRow", f"{s['id']}:line:{line}", line=line, raw=text, source_id=s["id"], source_sha256=s["sha256"])
            rows[(s["id"], line)] = row
            edge("HAS_ROW", sf, row)
    faq_nodes = {}
    for f in data["faqs"]:
        fn = node("FAQ", f["id"], **f["fields"], status=f["status"], quarantine_reason=f["quarantine_reason"], source_id=f["source_id"], line=f["line"])
        faq_nodes[f["id"]] = fn
        edge("HAS_FAQ", dataset, fn)
        edge("SUPPORTED_BY", fn, rows[(f["source_id"], f["line"])])
        topic = node("Topic", "topic:" + normalize(f["fields"]["topic"]), name=f["fields"]["topic"])
        edge("ABOUT_TOPIC", fn, topic)
        for name in stage_names(f["fields"]["stage_raw"]):
            stage = node("Stage", "stage:" + normalize(name), name=name, general_scope=name == "todas")
            edge("APPLIES_TO_STAGE", fn, stage, normalization="split_levantepostura" if f["fields"]["stage_raw"] == "levantepostura" else "literal")
    smap = {s["id"]: s for s in data["sources"]}
    for h in data["homology_rows"]:
        row = rows[(h["source_id"], h["line"])]
        headers = next(csv.reader([smap[h["source_id"]]["header_raw"]]))
        occurrences = {}
        for col, (header, raw) in enumerate(zip(headers, h["cells"]), 1):
            brand = node("Brand", "brand:" + normalize(header), name=header.strip(), header_raw=header, query_name=normalize(header))
            cell_id = f"{h['id']}:col:{col}"
            cell = node("SourceCell", cell_id, column=col, raw=raw, empty=not raw.strip())
            edge("HAS_CELL", row, cell)
            edge("OF_BRAND", cell, brand)
            if raw.strip():
                occurrence = node("ProductOccurrence", "product:" + cell_id, name=raw.strip(), raw=raw, query_name=normalize(raw), column=col, line=h["line"])
                edge("MENTIONS", cell, occurrence)
                edge("OF_BRAND", occurrence, brand)
                edge("SUPPORTED_BY", occurrence, cell)
                occurrences[col] = occurrence
        for col in sorted(occurrences):
            if col == 1:
                continue
            homology = node("DocumentedHomology", f"homology:{h['id']}:col:{col}", semantics="documented_correspondence_only", source_id=h["source_id"], line=h["line"], competitor_column=col)
            edge("HAS_HOMOLOGY", dataset, homology)
            edge("COMPETITOR_REFERENCE", homology, occurrences[col])
            edge("FINCA_REFERENCE", homology, occurrences[1])
            edge("SUPPORTED_BY", homology, row)
    for n in data["numeric_observations"]:
        f = next(f for f in data["faqs"] if f["id"] == n["faq_id"])
        observation = node("NumericObservation", n["id"], **{k: v for k, v in n.items() if k != "id"}, status=f["status"], age_unit="weeks", age_limits="inclusive" if n["age_kind"] == "range" else n["age_kind"])
        edge("HAS_OBSERVATION", faq_nodes[n["faq_id"]], observation)
        edge("SUPPORTED_BY", observation, rows[(f["source_id"], f["line"])], excerpt=n["excerpt"])
    result = {"namespace": namespace, "dataset_sha256": digest, "nodes": sorted(nodes.values(), key=lambda n: n["uid"]), "relationships": sorted(edges.values(), key=lambda r: (r["type"], r["start"], r["end"]))}
    return result
