OPS={'eq':lambda a,b:a==b,'in':lambda a,b:a in b,'gte':lambda a,b:a>=b,'gt':lambda a,b:a>b,'lte':lambda a,b:a<=b,'lt':lambda a,b:a<b}
def recommend(data,context):
    if not data['routes'] or not data['products']: return 'insufficient_knowledge','No se recibieron rutas y portafolio aprobados para recomendar productos.',[],[]
    matches=[]; missing=set(); pending=[]
    for route in data['routes']:
        absent=[]; mismatch=False
        for c in route['conditions']:
            value=context.get(c['field'])
            if c['field']=='altitude_m' and context.get('altitude_source')!='declared': value=None
            if value is None: absent.append(c['field'])
            elif not OPS[c['op']](value,c['value']): mismatch=True
        if not mismatch:
            if absent: missing.update(absent); pending.append((route,absent))
            else: matches.append(route)
    if matches:
        best=max(r.get('priority',0) for r in matches)
        possibilities=[(r,a) for r,a in pending if r.get('priority',0)>=best and frozenset(r['products']) not in {frozenset(x['products']) for x in matches if x.get('priority',0)==best}]
        if possibilities:
            key=sorted({k for r,a in possibilities for k in a})[0]
            return 'needs_clarification',f'Para decidir entre las rutas, ¿cuál es el dato {key}?',[],[key]
        chosen=[r for r in matches if r.get('priority',0)==best]
        if len({frozenset(r['products']) for r in chosen})>1: return 'needs_clarification','Hay rutas incompatibles con igual prioridad; un asesor debe resolver el conflicto.',[],['route_conflict']
        products={p['id']:p for p in data['products']}; names=[products[p]['name'] for p in chosen[0]['products']]
        return 'answered','Opciones permitidas por la ruta: '+', '.join(names)+'.',[chosen[0]],[]
    if missing:
        key=sorted(missing)[0]
        return 'needs_clarification',f'Para evaluar la ruta, ¿cuál es el dato {key}?',[],[key]
    return 'insufficient_knowledge','No hay una ruta aprobada que coincida con los datos declarados.',[],[]
