"""Catálogo cerrado de lecturas; nunca ejecuta Cypher recibido del usuario/LLM."""
import re
import httpx
from .config import NAMESPACE, DATASET_HASH, INDEX_NAME, INVENTORY
from .models import Citation, Evidence
from .planner import folded

CHECK = """MATCH (d:Dataset {namespace:$namespace})
RETURN d.revision AS revision,d.dataset_sha256 AS sha256"""
COUNTS = """MATCH (n:AnitaEntity {namespace:$namespace})
WITH count(n) AS nodes MATCH (:AnitaEntity {namespace:$namespace})-[r]->(:AnitaEntity {namespace:$namespace})
RETURN nodes,count(r) AS relationships"""
INDEX = "SHOW FULLTEXT INDEXES YIELD name,state,labelsOrTypes,properties,options WHERE name=$index RETURN name,state,labelsOrTypes,properties,options"
CATALOG = """MATCH (f:FAQ {namespace:$namespace}) RETURN f.question AS question,f.keywords AS keywords,f.topic AS topic,f.status AS status ORDER BY f.id"""
TEXT = """CALL db.index.fulltext.queryNodes($index,$text) YIELD node AS f,score
WHERE f.namespace=$namespace AND f.status='approved'
MATCH (f)-[:ABOUT_TOPIC]->(filterTopic:Topic)
WHERE ($topic IS NULL OR toLower(filterTopic.name)=$topic)
AND ($stage IS NULL OR EXISTS { MATCH (f)-[:APPLIES_TO_STAGE]->(filterStage:Stage) WHERE filterStage.name=$stage OR filterStage.name='todas' })
WITH f,score ORDER BY score DESC,f.id LIMIT 12
MATCH p=(f)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
MATCH t=(f)-[:ABOUT_TOPIC]->(topic:Topic)
MATCH st=(f)-[:APPLIES_TO_STAGE]->(stage:Stage)
RETURN f.id AS id,properties(f) AS faq,s.path AS file,s.sha256 AS sha256,r.line AS line,r.raw AS raw,score,p,t,st ORDER BY score DESC,id"""
# Relevancia de cuarentena: sólo identificador/score, sin campos técnicos ni texto.
RESTRICTED = """CALL db.index.fulltext.queryNodes($index,$text) YIELD node AS f,score
WHERE f.namespace=$namespace AND f.status='quarantined'
RETURN f.id AS id,score ORDER BY score DESC LIMIT 1"""
NUMERIC = """MATCH (f:FAQ {namespace:$namespace,status:'approved'})-[:HAS_OBSERVATION]->(n:NumericObservation {status:'approved'})
WHERE n.namespace=$namespace AND n.metric=$metric
AND (($age IS NOT NULL AND n.age_kind<>'unspecified' AND n.age_min<=$age AND $age<=n.age_max)
 OR ($stage IS NOT NULL AND n.stage=$stage))
MATCH p=(n)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
MATCH q=(f)-[:HAS_OBSERVATION]->(n)
MATCH t=(f)-[:ABOUT_TOPIC]->(:Topic)
RETURN n.id AS id,properties(n) AS observation,f.id AS faq_id,s.path AS file,s.sha256 AS sha256,r.line AS line,r.raw AS raw,p,q,t ORDER BY id LIMIT 5"""
HOMOLOGY = """MATCH (h:DocumentedHomology {namespace:$namespace})-[:COMPETITOR_REFERENCE]->(p:ProductOccurrence)-[:OF_BRAND]->(b:Brand)
MATCH q=(h)-[:FINCA_REFERENCE]->(f:ProductOccurrence)
WHERE ($direction='competitor_to_finca' AND p.query_name=$product AND b.query_name=$brand)
 OR ($direction='finca_to_competitors' AND f.query_name=$product AND ($brand IS NULL OR b.query_name=$brand))
MATCH provenance=(h)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
MATCH competitor=(h)-[:COMPETITOR_REFERENCE]->(p)-[:OF_BRAND]->(b)
MATCH cell=(p)-[:SUPPORTED_BY]->(:SourceCell)<-[:HAS_CELL]-(r)
RETURN h.id AS id,f.name AS finca_name,f.id AS finca_occurrence,p.name AS competitor_name,p.id AS competitor_occurrence,b.name AS brand,h.semantics AS semantics,s.path AS file,s.sha256 AS sha256,r.line AS line,r.raw AS raw,q,provenance,competitor,cell ORDER BY line,id LIMIT 5"""


class GraphError(Exception):
    pass


def normalize(value):
    return " ".join(value.casefold().split()) if value is not None else None


STOP = set("a al algo ante aqui asi base cada como con cual cuales cuando cuanto cuantos cuanta cuantas de del desde dice dicen el ella ellas en entre es esa esas ese esos esta estan este esto estos gallina gallinas hay la las les lo los me menciona mis para por puedo que se segun si sin sobre su sus tiene tienen un una uno unos y yo debo dar indica dice aves ponedoras recomienda corresponden corresponde semanas vida".split())


def lexical_tokens(value):
    # Variantes de una unidad escrita/simbólica; no introduce una cifra ni dato.
    value = re.sub(r"\bmetros?\s+cuadrados?\b", "m² m2", value.casefold())
    words = re.findall(r"[^\W_]+", value.casefold(), flags=re.UNICODE)
    return list(dict.fromkeys(w for w in words if folded(w) not in STOP and len(w) > 1 and not w.isdigit()))[:32]


def lucene(value):
    """Sólo tokens alfanuméricos escapados; ningún operador llega a Lucene."""
    return " OR ".join('"' + word + '"' for word in lexical_tokens(value))


def scope_original(question, search, multiple_branches=False):
    """En consultas mixtas sólo reutiliza cláusulas ancladas a esta intención.

    Si no se puede separar/anclar de forma léxica, la rama conserva su expansión
    específica pero no toma el texto de otra subpregunta como búsqueda original.
    """
    if not multiple_branches:
        return question
    clauses = [part.strip() for part in re.split(r"\s+[ye]\s+|[?¿;]|\s+adem[aá]s\s+", question, flags=re.IGNORECASE) if part.strip()]
    if len(clauses) < 2:
        return ""
    def anchors(value):
        words = {folded(word) for word in lexical_tokens(value)}
        # Sólo alternancia terminal -s, sin stemming que cambie la raíz/intención.
        return words | {word[:-1] for word in words if word.endswith("s") and len(word) > 3 and not word.endswith("ss")}
    search_anchors = anchors(search)
    matching = [part for part in clauses if search_anchors & anchors(part)]
    return " ".join(matching)


def graph_from(items):
    nodes, relationships = {}, {}
    for item in items:
        graph = item.get("graph", {})
        local = {}
        for node in graph.get("nodes", []):
            props = node.get("properties", {})
            if props.get("namespace") != NAMESPACE or not props.get("uid", "").startswith(NAMESPACE + "/"):
                raise GraphError("graph_namespace_mismatch")
            local[str(node["id"])] = props["uid"]
            nodes[props["uid"]] = {"uid": props["uid"], "labels": [label for label in node["labels"] if label != "AnitaEntity"]}
        for rel in graph.get("relationships", []):
            start, end = local.get(str(rel["startNode"])), local.get(str(rel["endNode"]))
            if not start or not end:
                raise GraphError("graph_path_incomplete")
            key = (start, rel["type"], end)
            relationships[key] = {"from": start, "type": rel["type"], "to": end}
    if not nodes or not relationships:
        raise GraphError("graph_path_missing")
    return {"nodes": list(nodes.values()), "relationships": list(relationships.values())}


class Graph:
    def __init__(self, settings, client=None):
        self.settings = settings
        self.client = client or httpx.AsyncClient(trust_env=False, timeout=settings.graph_timeout, follow_redirects=False, transport=httpx.AsyncHTTPTransport(retries=0))

    async def close(self):
        await self.client.aclose()

    async def transaction(self, statements):
        try:
            response = await self.client.post(self.settings.graph_url, json={"statements": statements}, auth=self.settings.graph_auth(), timeout=self.settings.graph_timeout)
            if response.status_code != 200:
                raise GraphError("graph_http_error")
            data = response.json()
            if data.get("errors") or len(data.get("results", [])) != len(statements):
                raise GraphError("graph_query_error")
            return data["results"]
        except (httpx.HTTPError, ValueError, OSError):
            raise GraphError("graph_unavailable") from None

    @staticmethod
    def statement(cypher, parameters=None):
        return {"statement": cypher, "parameters": {"namespace": NAMESPACE, "index": INDEX_NAME, **(parameters or {})}, "resultDataContents": ["row", "graph"]}

    @staticmethod
    def rows(result):
        return [dict(zip(result["columns"], item["row"])) for item in result["data"]]

    async def check(self):
        results = await self.transaction([self.statement(query) for query in (CHECK, COUNTS, INDEX, CATALOG)])
        dataset, counts, index, catalog = map(self.rows, results)
        if len(dataset) != 1 or dataset[0]["sha256"] != DATASET_HASH:
            raise GraphError("dataset_mismatch")
        if counts != [INVENTORY]:
            raise GraphError("dataset_inventory_mismatch")
        if len(index) != 1 or index[0]["state"] != "ONLINE" or index[0]["labelsOrTypes"] != ["FAQ"] or set(index[0]["properties"]) != {"question", "topic", "keywords", "detailed_answer"}:
            raise GraphError("graph_index_unavailable")
        config = (index[0].get("options") or {}).get("indexConfig", {})
        if config.get("fulltext.analyzer") != "spanish" or config.get("fulltext.eventually_consistent") is not False:
            raise GraphError("graph_index_unavailable")
        return dataset[0], catalog

    async def execute(self, name, query, params, trace):
        trace.append({"name": name, "cypher": query, "parameters": {"namespace": NAMESPACE, **params}})
        result = (await self.transaction([self.statement(query, params)]))[0]
        return [(dict(zip(result["columns"], item["row"])), item) for item in result["data"]]

    def evidence(self, row, items, kind):
        citation = Citation(file=row["file"], sha256=row["sha256"], line=row["line"], raw=row["raw"])
        graph = graph_from(items)
        if kind == "faq":
            faq = row["faq"]
            if faq["status"] != "approved":
                raise GraphError("restricted_evidence")
            data = {key: faq[key] for key in ("question", "short_answer", "detailed_answer", "topic", "keywords")}
            return Evidence(id=row["id"], type=kind, text=faq["detailed_answer"], data=data, conditions={"stage_raw": faq["stage_raw"], "stages": [n["uid"].split("stage:", 1)[1] for n in graph["nodes"] if "Stage" in n["labels"]], "documentary_only": True}, citation=citation, graph=graph)
        if kind == "numeric":
            obs = row["observation"]
            if obs["status"] != "approved":
                raise GraphError("restricted_evidence")
            data = {key: obs.get(key) for key in ("metric", "minimum", "maximum", "unit", "excerpt")}
            conditions = {key: obs.get(key) for key in ("age_kind", "age_min", "age_max", "age_unit", "age_limits", "stage", "caveat")}
            conditions["frequency"] = "not_specified_in_source"
            return Evidence(id=row["id"], type=kind, text=obs["excerpt"], data=data, conditions=conditions, citation=citation, graph=graph)
        data = {key: row[key] for key in ("finca_name", "finca_occurrence", "competitor_name", "competitor_occurrence", "brand", "semantics")}
        return Evidence(id=row["id"], type=kind, text=row["raw"], data=data, conditions={"documented_correspondence_only": True, "same_source_row": row["line"], "not_substitution_or_recommendation": True}, citation=citation, graph=graph)

    async def retrieve(self, branch, question, trace):
        if branch.operation == "numeric":
            if branch.age_basis == "laying_weeks":
                return [], ["life_age"], ["La fuente expresa edad de vida; no convertir semanas poniendo en edad de vida."]
            if branch.age is None and branch.stage is None:
                return [], ["age_or_stage"], []
            if branch.age is not None and branch.age_basis != "life_weeks":
                return [], ["life_age"], []
            rows = await self.execute("numeric", NUMERIC, {"metric": branch.metric, "age": branch.age, "stage": branch.stage}, trace)
            evidence = [self.evidence(row, [item], "numeric") for row, item in rows]
            overlap = len(evidence) > 1 and branch.age is not None and branch.stage is not None
            return evidence, (["age_or_stage"] if overlap else []), (["Dos condiciones documentales aplican por separado: edad y etapa. No seleccionar ni promediar; confirmar condición aplicable."] if overlap else [])
        if branch.operation == "homology":
            rows = await self.execute("homology", HOMOLOGY, {"direction": branch.direction, "product": normalize(branch.product), "brand": normalize(branch.brand)}, trace)
            return [self.evidence(row, [item], "homology") for row, item in rows], [], ["Homologación documental por ocurrencia/fila; no implica sustitución ni recomendación comercial."] if rows else []
        if branch.operation != "technical":
            return [], branch.missing_fields, []
        original, expanded = lucene(question), lucene(branch.search)
        if not expanded:
            return [], ["topic"], []
        # Cada búsqueda puede aportar candidatos por sí misma. Relevancia y
        # cuarentena se comparan dentro de cada lista (scores no comparables
        # entre consultas); RRF combina después sus posiciones.
        selected, candidates = {}, {}
        streams = []
        for label, text, weight in [("text_expanded", expanded, 2.0), ("text_original", original, 1.0)]:
            if not text:
                continue
            rows = await self.execute(label, TEXT, {"text": text, "topic": normalize(branch.topic), "stage": branch.stage}, trace)
            grouped = {}
            for row, item in rows:
                grouped.setdefault(row["id"], [row, []])[1].append(item)
            restricted = await self.execute("restricted_detection_" + label, RESTRICTED, {"text": text}, trace)
            best = max((row["score"] for row, _ in grouped.values()), default=0)
            blocked = bool(restricted and restricted[0][0]["score"] >= best)
            # Una cuarentena localizada por la expansión específica sigue
            # absteniéndose; no sustituirla por otro tema del texto original.
            if blocked and label == "text_expanded":
                return [], [], ["El tema localizado no dispone de evidencia aprobada utilizable."]
            if not best or blocked:
                continue
            streams.append((label, weight, best, grouped))
        expanded_ids = {id_ for label, _, _, grouped in streams if label == "text_expanded" for id_ in grouped}
        original_only_tokens = {folded(word) for word in lexical_tokens(question)} - {folded(word) for word in lexical_tokens(branch.search)}
        for label, weight, best, grouped in streams:
            cutoff = 0 if branch.topic and branch.stage else (0.60 if label == "text_expanded" else 0.80)
            for rank, (id_, (row, items)) in enumerate(grouped.items(), 1):
                if row["score"] < best * cutoff:
                    continue
                if label == "text_original" and id_ not in expanded_ids:
                    # El original debe aportar una coincidencia adicional real,
                    # no sólo repetir términos débiles de una expansión fallida.
                    faq = row["faq"]
                    document = folded(" ".join(str(faq.get(key, "")) for key in ("question", "keywords", "detailed_answer")))
                    if not any(re.search(r"\b" + re.escape(token) + r"\b", document) for token in original_only_tokens):
                        continue
                candidates.setdefault(id_, (row, items))
                selected[id_] = selected.get(id_, 0) + weight / (10 + rank)
        ordered = sorted(candidates, key=lambda id_: (-selected.get(id_, 0), id_))[:3]
        return [self.evidence(candidates[id_][0], candidates[id_][1], "faq") for id_ in ordered], [], []
