"""Catálogo finito de consultas parametrizadas. Nunca interpola entradas del usuario."""

FAQ_CITATION = "MATCH (f)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile) "
FAQ_RETURN = "RETURN f.id AS id, f.question AS question, f.short_answer AS short_answer, f.detailed_answer AS detailed_answer, f.stage_raw AS stage_raw, f.status AS status, f.quarantine_reason AS quarantine_reason, s.path AS source, s.sha256 AS sha256, r.line AS line, r.raw AS raw ORDER BY f.id"
QUERIES = {
    "dataset": "MATCH (d:Dataset {namespace:$namespace}) RETURN d.revision AS revision, d.dataset_sha256 AS dataset_sha256",
    "inventory": "MATCH (n:AnitaEntity {namespace:$namespace}) UNWIND labels(n) AS label WITH label,n WHERE label <> 'AnitaEntity' RETURN label,count(n) AS count ORDER BY label",
    "sources": "MATCH (s:SourceFile {namespace:$namespace}) RETURN s.id AS id, s.path AS path, s.sha256 AS sha256, s.byte_length AS byte_length ORDER BY s.id",
    "faq": "MATCH (f:FAQ {namespace:$namespace, id:$id}) WHERE ($include_quarantined OR f.status='approved') " + FAQ_CITATION + FAQ_RETURN,
    "topic": "MATCH (t:Topic {namespace:$namespace})<-[:ABOUT_TOPIC]-(f:FAQ) WHERE toLower(t.name)=$topic AND ($include_quarantined OR f.status='approved') " + FAQ_CITATION + FAQ_RETURN,
    "stage": "MATCH (st:Stage {namespace:$namespace})<-[:APPLIES_TO_STAGE]-(f:FAQ) WHERE (st.name=$stage OR ($include_general AND st.name='todas')) AND ($include_quarantined OR f.status='approved') WITH DISTINCT f " + FAQ_CITATION + FAQ_RETURN,
    "quarantine": "MATCH (f:FAQ {namespace:$namespace,status:'quarantined'}) " + FAQ_CITATION + FAQ_RETURN,
    "brand": "MATCH (b:Brand {namespace:$namespace,query_name:$brand}) OPTIONAL MATCH (p:ProductOccurrence)-[:OF_BRAND]->(b) RETURN b.name AS brand,b.header_raw AS header_raw,count(p) AS occurrences",
    "homology": """MATCH (b:Brand {namespace:$namespace,query_name:$brand})<-[:OF_BRAND]-(p:ProductOccurrence {query_name:$name})<-[:COMPETITOR_REFERENCE]-(h:DocumentedHomology)-[:FINCA_REFERENCE]->(f:ProductOccurrence)
MATCH (h)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
RETURN h.id AS id,b.name AS competitor_brand,p.name AS competitor_name,p.raw AS competitor_cell,f.name AS finca_name,f.raw AS finca_cell,s.path AS source,s.sha256 AS sha256,r.line AS line,r.raw AS raw,h.semantics AS semantics ORDER BY line,id""",
    "finca": """MATCH (f:ProductOccurrence {namespace:$namespace,query_name:$name})<-[:FINCA_REFERENCE]-(h:DocumentedHomology)-[:COMPETITOR_REFERENCE]->(p:ProductOccurrence)-[:OF_BRAND]->(b:Brand)
MATCH (h)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
RETURN h.id AS id,f.id AS finca_occurrence,f.name AS finca_name,f.raw AS finca_cell,b.name AS competitor_brand,p.name AS competitor_name,p.raw AS competitor_cell,s.path AS source,s.sha256 AS sha256,r.line AS line,r.raw AS raw ORDER BY line,id""",
    "numeric": """MATCH (f:FAQ {namespace:$namespace})-[:HAS_OBSERVATION]->(n:NumericObservation)
WHERE f.status='approved' AND n.status='approved' AND n.metric=$metric
AND (($age IS NULL AND $stage IS NULL)
 OR ($age IS NOT NULL AND n.age_kind<>'unspecified' AND n.age_min<=$age AND $age<=n.age_max)
 OR ($stage IS NOT NULL AND n.stage=$stage))
MATCH (n)-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
RETURN n.id AS id,n.metric AS metric,n.minimum AS minimum,n.maximum AS maximum,n.unit AS unit,n.age_kind AS age_kind,n.age_min AS age_min,n.age_max AS age_max,n.age_unit AS age_unit,n.age_limits AS age_limits,n.stage AS required_stage,n.caveat AS caveat,n.excerpt AS excerpt,f.id AS faq_id,f.stage_raw AS faq_stage_raw,f.detailed_answer AS full_context,s.path AS source,s.sha256 AS sha256,r.line AS line,r.raw AS raw ORDER BY n.id""",
    "graph-faq": """MATCH p=(f:FAQ {namespace:$namespace,id:$id})-[:SUPPORTED_BY]->(r:SourceRow)<-[:HAS_ROW]-(s:SourceFile)
WHERE f.status='approved'
MATCH q=(f)-[:ABOUT_TOPIC|APPLIES_TO_STAGE]->() RETURN p,q""",
    "graph-homology": """MATCH (h:DocumentedHomology {namespace:$namespace})-[:COMPETITOR_REFERENCE]->(p:ProductOccurrence)-[:OF_BRAND]->(b:Brand {query_name:$brand})
WHERE p.query_name=$name
MATCH a=(h)-[:COMPETITOR_REFERENCE]->(p),c=(h)-[:FINCA_REFERENCE]->(),e=(h)-[:SUPPORTED_BY]->(:SourceRow)<-[:HAS_ROW]-(:SourceFile) RETURN a,c,e""",
    "graph-stage-topics": """MATCH a=(st:Stage {namespace:$namespace,name:$stage})<-[:APPLIES_TO_STAGE]-(f:FAQ)-[:ABOUT_TOPIC]->(t:Topic)
WHERE f.status='approved'
MATCH b=(f)-[:SUPPORTED_BY]->(:SourceRow)<-[:HAS_ROW]-(:SourceFile) RETURN a,b ORDER BY f.id""",
}


def parameters(name, values):
    if name not in QUERIES:
        raise ValueError("Consulta fuera del catálogo")
    defaults = {"namespace": "anita-demo", "id": "demo-etiqueta", "topic": "Demostración", "stage": None, "brand": "marca ficticia", "name": "referencia ficticia", "metric": "feed_consumption", "age": None, "include_general": False, "include_quarantined": False}
    if set(values) - set(defaults):
        raise ValueError("Parámetro desconocido")
    defaults.update(values)
    for key in ("include_general", "include_quarantined"):
        if type(defaults[key]) is not bool:
            raise ValueError(f"{key} debe ser booleano")
    if defaults["age"] is not None and (type(defaults["age"]) is not int or not 0 <= defaults["age"] <= 200):
        raise ValueError("age debe ser entero entre 0 y 200 semanas")
    for key in ("namespace", "id", "topic", "brand", "name", "metric"):
        if not isinstance(defaults[key], str) or not 0 < len(defaults[key]) <= 200:
            raise ValueError(f"{key} debe ser texto corto")
    if defaults["stage"] is not None and (not isinstance(defaults["stage"], str) or not 0 < len(defaults["stage"]) <= 100):
        raise ValueError("stage debe ser texto corto o null")
    from .model import normalize
    for key in ("topic", "brand", "name"):
        defaults[key] = normalize(defaults[key])
    if defaults["stage"] is not None:
        defaults["stage"] = normalize(defaults["stage"])
    if name in {"stage", "graph-stage-topics"} and defaults["stage"] is None:
        raise ValueError("stage requerido")
    if defaults["metric"] not in {"feed_consumption", "body_weight"}:
        raise ValueError("metric fuera del catálogo")
    return defaults
