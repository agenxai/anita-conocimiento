"""Una única petición Responses, sin SDK con reintentos implícitos."""
import json
import copy
import re
import unicodedata
from pathlib import Path
import httpx
from pydantic import ValidationError
from .models import Plan, Query

PROMPT = (Path(__file__).parent / "prompts/self_query.txt").read_text()


class PlanningError(Exception):
    pass


def planner_schema():
    """Unión cerrada por operación: los filtros ajenos son null en el proveedor.

    La validación Pydantic/grounding se mantiene después de Structured Outputs.
    No se usa discriminator (no forma parte del subconjunto necesario aquí).
    """
    schema = Plan.model_json_schema()
    branch_schema = schema["$defs"]["Branch"]
    variants = []
    inactive = {
        "technical": ["metric", "age", "brand", "product", "direction"],
        "numeric": ["topic", "brand", "product", "direction"],
        "homology": ["topic", "stage", "metric", "age"],
        "unsupported": ["topic", "stage", "metric", "age", "brand", "product", "direction"],
        "clarify": ["topic", "stage", "metric", "age", "brand", "product", "direction"],
        "escalate": ["topic", "stage", "metric", "age", "brand", "product", "direction"],
    }
    for operation, fields in inactive.items():
        variant = copy.deepcopy(branch_schema)
        props = variant["properties"]
        props["operation"] = {"type": "string", "enum": [operation]}
        for field in fields:
            props[field] = {"type": "null"}
        if operation != "technical":
            props["search"] = {"type": "string", "enum": [""]}
        if operation != "numeric":
            props["age_basis"] = {"type": "string", "enum": ["unspecified"]}
        if operation == "numeric":
            props["metric"] = {"type": "string", "enum": ["feed_consumption", "body_weight"]}
        if operation == "homology":
            props["product"] = {"type": "string", "minLength": 1, "maxLength": 160}
            props["direction"] = {"type": "string", "enum": ["competitor_to_finca", "finca_to_competitors"]}
        variants.append(variant)
    schema["$defs"]["Branch"] = {"anyOf": variants}
    return schema


def folded(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c))


def number_text(value):
    """Cardinales españoles acotados 0–200, sólo para grounding (no extracción de cifras)."""
    units = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce", "trece", "catorce", "quince", "dieciseis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidos", "veintitres", "veinticuatro", "veinticinco", "veintiseis", "veintisiete", "veintiocho", "veintinueve"]
    tens = {30: "treinta", 40: "cuarenta", 50: "cincuenta", 60: "sesenta", 70: "setenta", 80: "ochenta", 90: "noventa"}
    names = {i: word for i, word in enumerate(units)}
    for base, word in tens.items():
        for unit in range(10):
            names[base + unit] = word + (" y " + units[unit] if unit else "")
    names[100] = "cien"
    for number in range(101, 200):
        names[number] = "ciento " + names[number - 100]
    names[200] = "doscientos"
    replacements = {word: str(number) for number, word in names.items()}
    for number, word in names.items():
        if word.endswith("uno"):
            replacements[word[:-3] + "una"] = str(number)
            replacements[word[:-3] + "un"] = str(number)
    pattern = r"\b(?:" + "|".join(re.escape(word) for word in sorted(replacements, key=len, reverse=True)) + r")\b"
    return re.sub(pattern, lambda match: replacements[match.group()], folded(value))


def validate_grounding(plan: Plan, query: Query):
    """No acepta parámetros inventados aunque cumplan el JSON Schema."""
    current = number_text(query.question)
    context = number_text(query.context)
    text = current + " " + context
    for branch in plan.branches:
        if branch.operation == "numeric":
            metric_words = r"peso|pesar|corporal|crecimiento" if branch.metric == "body_weight" else r"alimento|alimentacion|consumo|comer|comen|gramos|racion"
            other_words = r"alimento|consumo|comer|racion" if branch.metric == "body_weight" else r"peso corporal|pesar|peso deben|peso deber"
            # Una pregunta actual inequívoca no puede heredar la métrica contraria.
            if re.search(other_words, current) and not re.search(metric_words, current):
                raise PlanningError("plan_metric_conflict")
            if not re.search(metric_words, text):
                raise PlanningError("plan_metric_ungrounded")
            if branch.age is not None:
                token = rf"(?<!\d){branch.age}(?!\d)"
                if not re.search(token, text):
                    raise PlanningError("plan_age_ungrounded")
                if re.search(r"\d+[.,]\d+\s*semanas?|\d+\s+y\s+medi[ao]\s+semanas?", current):
                    raise PlanningError("plan_fractional_age_unsupported")
                laying = re.search(r"\b\d+\s*(?:semanas?|sem)\s+(?:(?:de|en)\s+)?(?:postura|produccion|poniendo)|semanas?\s+de\s+puesta", current)
                if laying and branch.age_basis == "life_weeks":
                    raise PlanningError("plan_age_basis_conflict")
                current_ages = re.findall(r"\b(\d+)\s*(?:semanas?|sem\b)", current)
                if current_ages and str(branch.age) not in current_ages:
                    raise PlanningError("plan_age_current_conflict")
                if re.search(r"corrijo|correccion|en realidad|no son|sino|ahora tienen|actualmente", current):
                    # Prioriza edades con unidad; ignora cantidades de aves y otros números.
                    correction = re.search(r"(?:sino|en realidad|corrijo[^\d]*|ahora tienen)\s*(\d+)(?:\s+semanas)?", current)
                    corrected = int(current_ages[-1]) if current_ages else (int(correction.group(1)) if correction else None)
                    if corrected is not None and branch.age != corrected:
                        raise PlanningError("plan_age_correction_conflict")
            # laying_weeks nunca ejecuta recuperación: solicita edad de vida en
            # Graph.retrieve antes de considerar edad/etapa como filtros. Una
            # etapa inferida no aplicable no debe convertir esa aclaración en
            # indisponibilidad. El rechazo de life_weeks contradictorio permanece.
            if branch.age_basis != "laying_weeks":
                current_stages = re.findall(r"\b(?:en|durante|etapa|fase)(?:\s+(?:de|la|el|etapa|fase))*\s+(inicio(?: de)? postura|levante|postura|inicio|todas)\b", current)
                if branch.stage and current_stages and branch.stage != current_stages[-1].replace(" de ", " "):
                    raise PlanningError("plan_stage_current_conflict")
                if branch.stage and folded(branch.stage) not in text:
                    raise PlanningError("plan_stage_ungrounded")
                specific = re.search(r"\binicio(?: de)? postura\b", current)
                if specific and branch.stage and branch.stage != "inicio postura":
                    raise PlanningError("plan_stage_specificity_conflict")
        if branch.operation == "homology":
            normalize = lambda s: " ".join(folded(s).split())
            if normalize(branch.product) not in normalize(text):
                raise PlanningError("plan_product_ungrounded")
            if branch.brand and normalize(branch.brand) not in normalize(text):
                raise PlanningError("plan_brand_ungrounded")
        if branch.operation == "technical":
            # topic/stage son restricciones expresadas por el usuario, no la
            # clasificación que el modelo atribuye a la consulta o a una FAQ.
            # Quitar una inferencia no cambia la intención ni inventa evidencia.
            if branch.topic and not re.search(r"\b" + re.escape(folded(branch.topic)) + r"\b", text):
                branch.topic = None
            if branch.stage:
                phase = re.escape(folded(branch.stage)).replace(r"inicio\ postura", r"inicio(?: de)? postura")
                explicit_phase = re.search(r"\b(?:en|durante|para|al|etapa|fase)(?:\s+(?:de|la|el|etapa|fase))*\s+" + phase + r"\b", text)
                specific = re.search(r"\binicio(?: de)? postura\b", text)
                if not explicit_phase or (specific and branch.stage != "inicio postura"):
                    branch.stage = None
    return plan


class Planner:
    def __init__(self, settings, client=None):
        self.settings = settings
        self.client = client or httpx.AsyncClient(trust_env=False, timeout=settings.provider_timeout, follow_redirects=False, transport=httpx.AsyncHTTPTransport(retries=0))

    async def close(self):
        await self.client.aclose()

    async def check_model(self):
        if not self.settings.openai_key:
            raise PlanningError("provider_configuration")
        try:
            response = await self.client.get("https://api.openai.com/v1/models/" + self.settings.model, headers={"Authorization": "Bearer " + self.settings.openai_key}, timeout=3)
            if response.status_code != 200 or response.json().get("id") != self.settings.model:
                raise PlanningError("provider_model_unavailable")
        except (httpx.HTTPError, ValueError):
            raise PlanningError("provider_model_unavailable") from None

    async def plan(self, query, catalog, telemetry):
        if not self.settings.openai_key:
            raise PlanningError("provider_configuration")
        payload = {
            "model": self.settings.model,
            "reasoning": {"effort": self.settings.effort},
            "store": False,
            "max_output_tokens": 2400,
            "input": [
                {"role": "system", "content": PROMPT + "\nCATÁLOGO:\n" + json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))},
                {"role": "user", "content": json.dumps(query.model_dump(), ensure_ascii=False)},
            ],
            "text": {"format": {"type": "json_schema", "name": "knowledge_query_plan", "strict": True, "schema": planner_schema()}},
        }
        telemetry["model_calls"]["self_query"] += 1
        try:
            response = await self.client.post("https://api.openai.com/v1/responses", json=payload, headers={"Authorization": "Bearer " + self.settings.openai_key}, timeout=self.settings.provider_timeout)
            if response.status_code != 200:
                raise PlanningError("provider_http_error")
            data = response.json()
            telemetry["actual_model"] = data.get("model", self.settings.model)
            usage = data.get("usage") or {}
            telemetry["usage"].update({"input_tokens": usage.get("input_tokens", 0), "cached_input_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens", 0), "output_tokens": usage.get("output_tokens", 0), "total_tokens": usage.get("total_tokens", 0)})
            if data.get("status") != "completed":
                raise PlanningError("provider_incomplete")
            content = [item for output in data.get("output", []) if output.get("type") == "message" for item in output.get("content", [])]
            if any(item.get("type") == "refusal" for item in content):
                raise PlanningError("provider_refusal")
            texts = [item["text"] for item in content if item.get("type") == "output_text"]
            if len(texts) != 1:
                raise PlanningError("provider_invalid_output")
            plan = Plan.model_validate_json(texts[0])
            return validate_grounding(plan, query)
        except httpx.TimeoutException:
            raise PlanningError("provider_timeout") from None
        except httpx.HTTPError:
            raise PlanningError("provider_connection") from None
        except ValidationError as error:
            telemetry["plan_validation"] = [{"location": list(item["loc"]), "message": item["msg"]} for item in error.errors()]
            raise PlanningError("provider_invalid_plan") from None
        except (ValueError, KeyError, TypeError):
            raise PlanningError("provider_invalid_plan") from None
