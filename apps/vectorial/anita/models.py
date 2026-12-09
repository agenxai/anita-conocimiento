from typing import Literal, Any
from .config import PROFILE
from pydantic import BaseModel, Field, ConfigDict, field_validator, StrictBool
Status = Literal['answered','needs_clarification','insufficient_knowledge','escalate','unavailable','partial']
class Context(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    species: str | None = Field(None, max_length=80)
    age_weeks: float | None = Field(None, ge=0, le=200)
    production_phase: str | None = Field(None, max_length=80)
    municipality: str | None = Field(None, max_length=100)
    department: str | None = Field(None, max_length=100)
    altitude_m: float | None = Field(None, ge=0, le=6000)
    altitude_source: Literal['declared','municipal_reference'] | None = None
    flock_size: int | None = Field(None, ge=1, le=10000000)
    @field_validator('age_weeks','altitude_m','flock_size',mode='before')
    @classmethod
    def no_boolean(cls,value):
        if isinstance(value,bool): raise ValueError('Un booleano no es una cantidad')
        return value
    production_type: str | None = Field(None,max_length=100)
    other_feed: StrictBool | None = None
    pigmentation_goal: str | None = Field(None,max_length=100)
    measures_production: StrictBool | None = None
    bird_color: str | None = Field(None,max_length=100)
    num_sites: int | None = Field(None,ge=1,le=100000)
    desired_product_profile: str | None = Field(None,max_length=100)
    @field_validator('num_sites',mode='before')
    @classmethod
    def strict_sites(cls,value):
        if value is not None and type(value) is not int: raise ValueError('num_sites requiere entero')
        return value
class Turn(BaseModel):
    role: Literal['user','assistant']
    content: str = Field(max_length=1500)
class Query(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: str = Field(min_length=1, max_length=3000)
    profile: str = Field(default=PROFILE, pattern=r'^[a-z][a-z0-9_-]{0,40}$')
    channel: Literal['text','voice'] = 'text'
    operation: Literal['auto','technical','recommendation','product','homolog','contact'] = 'auto'
    context: Context = Field(default_factory=Context)
    history: list[Turn] = Field(default_factory=list, max_length=8)
class Evidence(BaseModel):
    id: str
    title: str
    file: str
    line: int | None = None
    locator: str
    sha256: str
    version: str
    excerpt: str
    approval: str
class Result(BaseModel):
    request_id: str
    status: Status
    answer: str
    evidence: list[Evidence] = []
    knowledge_version: str | None
    missing_fields: list[str] = []
    warnings: list[str] = []
    timings: dict[str,float] = {}
    metadata: dict[str,Any] = {}
KnowledgeStatus = Literal['answered','needs_clarification','insufficient_knowledge','escalate','partial']
class Draft(BaseModel):
    status: KnowledgeStatus
    answer: str
    evidence_ids: list[str]
    missing_fields: list[Literal[tuple(Context.model_fields)]]
    warnings: list[str]
    commercial_operation: Literal['none','recommendation','product','homolog','contact']
    technical_requested: bool
    requested_product_attributes: list[str]
class QueryPlan(BaseModel):
    search_query: str
    effective_context: Context

class Revision(BaseModel):
    status: KnowledgeStatus
    answer: str
    evidence_ids: list[str]
    missing_fields: list[Literal[tuple(Context.model_fields)]]
    warnings: list[str]
