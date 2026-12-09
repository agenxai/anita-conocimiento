from datetime import date
import re
from typing import Literal,Any
from pydantic import BaseModel,ConfigDict,Field,model_validator,StrictStr,StrictInt,StrictFloat
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
class Product(Strict):
    id: str
    name: str
    brand: str
    attributes: dict[str,str|int|float] = {}
class Contact(Strict):
    id: str
    name: str
    phone: str
    municipality: str
    department: str
class Homolog(Strict):
    id: str
    brand: str
    reference: str
    finca_reference: str
    file: str
    line: int
class Condition(Strict):
    field: Literal['species','age_weeks','production_phase','municipality','department','altitude_m','flock_size','production_type','other_feed','pigmentation_goal','measures_production','bird_color','num_sites','desired_product_profile']
    op: Literal['eq','in','gte','gt','lte','lt']
    value: Any
    @model_validator(mode='after')
    def types(self):
        boolean=self.field in ('other_feed','measures_production')
        numeric=self.field in ('age_weeks','altitude_m','flock_size','num_sites')
        values=self.value if self.op=='in' else [self.value]
        if self.op=='in' and (not isinstance(values,list) or not values): raise ValueError('in requiere lista no vacía')
        if self.op in ('gte','gt','lte','lt') and not numeric: raise ValueError('Rango textual')
        for value in values:
            if numeric and (type(value) not in (int,float) or value<0): raise ValueError('Número requerido')
            if boolean and (type(value) is not bool or self.op not in ('eq','in')): raise ValueError('Booleano requiere eq/in y valor booleano')
            if self.field=='num_sites' and (type(value) is not int or value<1): raise ValueError('num_sites requiere entero >=1')
            if not numeric and not boolean and (not isinstance(value,str) or not value): raise ValueError('Texto requerido')
        return self
class Route(Strict):
    id: str
    priority: int=0
    conditions: list[Condition]
    products: list[str]=Field(min_length=1,max_length=2)
    @model_validator(mode='after')
    def ranges(self):
        for field in {c.field for c in self.conditions}:
            c=[x for x in self.conditions if x.field==field]
            lower=[(x.value,x.op=='gt') for x in c if x.op in ('gt','gte')]; upper=[(x.value,x.op=='lt') for x in c if x.op in ('lt','lte')]
            if lower and upper:
                lo=max(lower);hi=min(upper)
                if lo[0]>hi[0] or (lo[0]==hi[0] and (lo[1] or hi[1])): raise ValueError('Rangos contradictorios')
            for eq in [x.value for x in c if x.op=='eq']:
                for other in c:
                    from .rules import OPS
                    if not OPS[other.op](eq,other.value): raise ValueError('Condiciones contradictorias')
        return self

def validate_data(data):
    for kind,model in [('products',Product),('contacts',Contact),('homologs',Homolog),('routes',Route)]:
        data[kind]=[model.model_validate(x).model_dump() for x in data[kind]]
    for u in data['units']:
        for key in ('species','stage','keywords'):
            if not isinstance(u[key],str) or (key=='species' and not u[key].strip()): raise ValueError('Metadato normalizado inválido')
        if len(u['species'])>80 or len(u['stage'])>100 or len(u['keywords'])>2000 or len(u['title'])>500: raise ValueError('Metadato excede límite')
        for key in ('valid_from','valid_until'):
            if u[key] is not None:
                if not isinstance(u[key],str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',u[key]): raise ValueError('Fecha ISO YYYY-MM-DD requerida')
                date.fromisoformat(u[key])
        if u['valid_from'] and u['valid_until'] and u['valid_from']>u['valid_until']: raise ValueError('Vigencia invertida')
