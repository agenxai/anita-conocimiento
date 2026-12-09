from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Query(StrictModel):
    question: str = Field(min_length=1, max_length=3000)
    context: str = Field(default="", max_length=6000)

    @model_validator(mode="after")
    def nonblank(self):
        if not self.question.strip():
            raise ValueError("Pregunta vacía")
        return self


Stage = Literal["levante", "postura", "inicio postura", "inicio", "todas"]
Missing = Literal["topic", "age_or_stage", "metric", "brand", "product", "life_age", "coverage"]


class Branch(StrictModel):
    operation: Literal["technical", "numeric", "homology", "unsupported", "clarify", "escalate"]
    search: str = Field(max_length=180)
    topic: str | None = Field(max_length=80)
    stage: Stage | None
    metric: Literal["feed_consumption", "body_weight"] | None
    age: int | None = Field(ge=0, le=200)
    age_basis: Literal["life_weeks", "laying_weeks", "unspecified"]
    brand: str | None = Field(max_length=80, description="Marca COMPETIDORA exacta, nunca FINCA. Null al pedir todas las otras marcas desde una referencia FINCA.")
    product: str | None = Field(max_length=160)
    direction: Literal["competitor_to_finca", "finca_to_competitors"] | None
    missing_fields: list[Missing] = Field(max_length=7)
    reason: Literal["query", "absent_source", "clinical", "untrusted_instruction", "quarantined", "scope", "ambiguous", "too_many_questions"]

    @model_validator(mode="after")
    def semantics(self):
        if self.operation == "technical" and (not self.search.strip() or self.metric or self.age is not None or self.product or self.brand or self.direction):
            raise ValueError("Parámetros técnicos incompatibles")
        if self.operation == "numeric" and (self.metric is None or self.product or self.brand or self.direction or self.topic):
            raise ValueError("Parámetros numéricos incompatibles")
        if self.operation == "homology" and (not self.product or not self.direction or (self.direction == "competitor_to_finca" and not self.brand) or self.metric or self.age is not None or self.stage or self.topic):
            raise ValueError("Homologación requiere referencia exacta y marca/origen")
        if self.operation in {"unsupported", "clarify", "escalate"} and (self.metric or self.age is not None or self.product or self.brand or self.direction or self.topic or self.stage):
            raise ValueError("Rama sin recuperación contiene filtros activos")
        return self


class Plan(StrictModel):
    branches: list[Branch] = Field(min_length=1, max_length=3)


class Citation(StrictModel):
    file: str
    sha256: str
    line: int
    raw: str


class Evidence(StrictModel):
    id: str
    type: Literal["faq", "numeric", "homology"]
    text: str
    data: dict
    conditions: dict
    citation: Citation
    graph: dict


class Result(StrictModel):
    request_id: str
    status: Literal["found", "needs_clarification", "insufficient_knowledge", "partial", "escalate", "unavailable"]
    evidence: list[Evidence]
    missing_fields: list[str]
    warnings: list[str]
    clarification: str | None
    dataset: dict
    build_id: str
    timings: dict
    usage: dict
    model: str
    model_calls: dict
    debug: dict | None = None
