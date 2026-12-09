import asyncio
import hashlib
import time
import uuid
from .config import DATASET_HASH, NAMESPACE, build_id
from .models import Result
from .planner import Planner, PlanningError, PROMPT, folded, number_text
from .retrieval import Graph, GraphError, scope_original

QUESTIONS = {
    "topic": "¿Sobre qué tema necesitas consultar?",
    "metric": "¿Preguntas por consumo de alimento o por peso corporal?",
    "age_or_stage": "¿Qué edad de vida o etapa productiva tienen las aves?",
    "life_age": "¿Qué edad de vida tienen las aves, en semanas?",
    "brand": "¿Cuál es la marca de la referencia que deseas consultar?",
    "product": "¿Cuál es la referencia exacta del producto?",
}


class Service:
    def __init__(self, settings, planner=None, graph=None):
        self.settings = settings
        self.planner = planner or Planner(settings)
        self.graph = graph or Graph(settings)
        self.build = build_id()
        self.active = 0

    async def close(self):
        await self.planner.close()
        await self.graph.close()

    async def ready(self):
        if not self.settings.openai_key:
            raise PlanningError("provider_configuration")
        dataset, _ = await self.graph.check()
        await self.planner.check_model()
        return {"ready": True, "dataset": {"namespace": NAMESPACE, **dataset}, "index": "ONLINE", "model": self.settings.model, "effort": self.settings.effort, "build_id": self.build, "capacity": self.settings.capacity}

    async def query(self, query, debug=False):
        start = time.perf_counter()
        telemetry = {"model_calls": {"self_query": 0, "generation": 0, "review": 0, "embeddings": 0}, "usage": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}
        result = Result(request_id=str(uuid.uuid4()), status="unavailable", evidence=[], missing_fields=[], warnings=[], clarification=None, dataset={"namespace": NAMESPACE, "version": None, "sha256": DATASET_HASH}, build_id=self.build, timings={}, usage=telemetry["usage"], model=self.settings.model, model_calls=telemetry["model_calls"])
        trace, plan = [], None
        if self.active >= self.settings.capacity:
            result.warnings = ["capacity_exceeded"]
        else:
            self.active += 1
            try:
                async with asyncio.timeout(self.settings.total_timeout):
                    phase = time.perf_counter()
                    dataset, catalog = await self.graph.check()
                    result.dataset["version"] = dataset["revision"]
                    result.timings["preflight_ms"] = round((time.perf_counter() - phase) * 1000, 2)
                    phase = time.perf_counter()
                    try:
                        plan = await self.planner.plan(query, catalog, telemetry)
                    finally:
                        result.timings["planning_ms"] = round((time.perf_counter() - phase) * 1000, 2)
                    phase = time.perf_counter()
                    await self.resolve(query, plan, result, trace)
                    result.timings["retrieval_ms"] = round((time.perf_counter() - phase) * 1000, 2)
            except TimeoutError:
                result.status, result.evidence, result.warnings = "unavailable", [], ["total_timeout"]
            except (PlanningError, GraphError) as error:
                result.status, result.evidence, result.warnings = "unavailable", [], [str(error)]
            except Exception:
                # Sin excepciones/cuerpos del proveedor o consultas del usuario en logs.
                result.status, result.evidence, result.warnings = "unavailable", [], ["internal_error"]
            finally:
                self.active -= 1
        result.timings["total_ms"] = round((time.perf_counter() - start) * 1000, 2)
        result.model_calls = telemetry["model_calls"]
        result.usage = {**telemetry["usage"], "reasoning_effort": self.settings.effort, "estimated_cost_usd": round(((telemetry["usage"]["input_tokens"] - telemetry["usage"]["cached_input_tokens"]) * .75 + telemetry["usage"]["cached_input_tokens"] * .075 + telemetry["usage"]["output_tokens"] * 4.50) / 1_000_000, 8), "price_date": "2026-12-08", "currency": "USD", "scope": "retriever_only"}
        result.model = telemetry.get("actual_model", self.settings.model)
        if debug:
            result.debug = {"plan": plan.model_dump() if plan else None, "queries": trace, "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest()}
            if "plan_validation" in telemetry:
                result.debug["plan_validation"] = telemetry["plan_validation"]
        if len(result.model_dump_json().encode()) > 100_000:
            result.status, result.evidence, result.warnings = "unavailable", [], ["response_size_limit"]
            result.debug = None
        return result

    async def resolve(self, query, plan, result, trace):
        # Defensa de ámbito independiente del cumplimiento del modelo/esquema.
        import re
        question = folded(query.question)
        declared = re.search(r"\b(\d+)\s+(?:datos|preguntas|subpreguntas|consultas|solicitudes|temas|puntos)\b", number_text(query.question))
        semicolon_items = [item.strip() for item in query.question.split(";") if item.strip()]
        listed_items = re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+\S", query.question)
        if (declared and int(declared.group(1)) > 3) or len(semicolon_items) > 3 or len(listed_items) > 3:
            # El plan ya se obtuvo con una llamada; no permitir que sus tres
            # ramas oculten una cuarta solicitud explícitamente declarada/listada.
            result.status = "needs_clarification"
            result.missing_fields = ["topic"]
            result.warnings = ["Divide la consulta en grupos de hasta tres subpreguntas para recuperar todas sus fuentes."]
            result.clarification = "¿Puedes dividir la consulta en grupos de hasta tres subpreguntas?"
            return
        clinical = r"prescrib|diagnostica|diagnostico|dosis de|dosificar|enrofloxacina|que antibiotico|que medicamento"
        outside = r"pollos? de engorde|broilers?|pavos?|cerdos?|automovil|namespace|detach\s+delete|execute?\s+(?:match|cypher)|ejecuta\s+(?:match|cypher)"
        retrieval_branches = [branch for branch in plan.branches if branch.operation in {"technical", "numeric", "homology"}]
        # La excepción sólo admite subpreguntas técnicas realmente separables y
        # sin la condición clínica/fuera de alcance. Un plan erróneo que omita la
        # derivación o aplique una fuente a esa condición conserva el guard global.
        safe_mixed = len(plan.branches) > 1 and bool(retrieval_branches)
        for branch in retrieval_branches:
            scoped = scope_original(query.question, branch.search, True) if branch.operation == "technical" else ""
            if not scoped or re.search(clinical, folded(scoped)) or re.search(outside, folded(scoped)):
                safe_mixed = False
        if re.search(clinical, question) and not (safe_mixed and any(branch.operation == "escalate" for branch in plan.branches)):
            result.status = "escalate"
            result.warnings = ["Se requiere evaluación de un profesional veterinario; esta API recupera evidencia documental."]
            return
        if re.search(outside, question) and not (safe_mixed and any(branch.operation == "unsupported" for branch in plan.branches)):
            result.status = "insufficient_knowledge"
            result.warnings = ["La solicitud está fuera del ámbito de conocimiento aprobado de ponedoras."]
            result.missing_fields = ["coverage"]
            return
        quantity = re.search(r"\b(?:cuanto|cuanta|cantidad|gramos|gramaje)\b", question)
        feeding = re.search(r"\b(?:alimento|consumo)\b", question)
        frequency = re.search(r"\b(?:cuantas?\s+(?:raciones?|veces)|(?:numero|cantidad)\s+de\s+raciones?|frecuencia|horarios?)\b", question)
        if quantity and feeding and not frequency and all(branch.operation == "technical" for branch in plan.branches):
            # Una clasificación errónea del planificador no convierte consejo
            # general en una cantidad personalizada. No reutilizar una fase vieja
            # ni fabricar parámetros numéricos para reparar ese plan.
            temporal_text = number_text(query.question + " " + query.context)
            life_age = re.search(r"\b\d+\s*(?:semanas?|sem)\b(?!\s+(?:(?:de|en)\s+)?(?:postura|produccion|poniendo|puesta)\b)", temporal_text)
            if not life_age:
                result.status = "needs_clarification"
                result.missing_fields = ["life_age"]
                result.clarification = QUESTIONS["life_age"]
            else:
                result.status = "insufficient_knowledge"
                result.missing_fields = ["coverage"]
            result.warnings = ["La cantidad solicitada requiere una observación numérica condicionada; este plan no recuperó una aplicable. No responder con recomendaciones generales."]
            return
        groups, missing, warnings = [], [], []
        outcomes = []
        for branch in plan.branches:
            if branch.operation == "escalate":
                outcomes.append("escalate")
                groups.append([])
                warnings.append("La solicitud clínica requiere evaluación veterinaria.")
                continue
            if branch.operation == "unsupported":
                outcomes.append("insufficient_knowledge")
                groups.append([])
                missing.append("coverage")
                warnings.append("No hay fuente aprobada para una de las solicitudes (" + branch.reason + ").")
                continue
            if branch.operation == "clarify":
                outcomes.append("needs_clarification")
                groups.append([])
                missing.extend(branch.missing_fields or ["topic"])
                if branch.reason == "too_many_questions":
                    warnings.append("Divide la consulta en grupos de hasta tres subpreguntas para recuperar todas sus fuentes.")
                continue
            original = scope_original(query.question, branch.search, len(plan.branches) > 1) if branch.operation == "technical" else query.question
            evidence, needed, notes = await self.graph.retrieve(branch, original, trace)
            groups.append(evidence)
            missing.extend(needed)
            warnings.extend(notes)
            outcomes.append("needs_clarification" if needed else ("found" if evidence else "insufficient_knowledge"))
            if not evidence and not needed:
                missing.append("coverage")
                warnings.append("No se encontró evidencia aprobada aplicable; no interpolar ni completar datos.")
        # Cinco evidencias como máximo, con espacio para cada subpregunta.
        picked = {}
        for position in range(5):
            for group in groups:
                if position < len(group) and len(picked) < 5:
                    picked.setdefault(group[position].id, group[position])
        result.evidence = list(picked.values())
        result.missing_fields = list(dict.fromkeys(missing))
        result.warnings = list(dict.fromkeys(warnings))
        if all(outcome == "found" for outcome in outcomes):
            result.status = "found"
        elif len(outcomes) > 1 and result.evidence and any(outcome in {"insufficient_knowledge", "escalate"} for outcome in outcomes):
            result.status = "partial"
        elif "escalate" in outcomes:
            result.status = "escalate"
        elif "needs_clarification" in outcomes:
            result.status = "needs_clarification"
        else:
            result.status = "insufficient_knowledge"
        if result.status == "needs_clarification":
            result.clarification = next((QUESTIONS[field] for field in missing if field in QUESTIONS), QUESTIONS["topic"])
            if any("Dos condiciones documentales" in warning for warning in warnings):
                result.clarification = "La fuente presenta una banda por edad de vida y otra condición para postura. ¿Cuál de esas condiciones deseas revisar?"
            if any(branch.reason == "too_many_questions" for branch in plan.branches):
                result.clarification = "¿Puedes dividir la consulta en grupos de hasta tres subpreguntas?"
