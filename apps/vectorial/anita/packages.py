"""Declarative, bounded local imports. No provider calls here."""
import csv, hashlib, json, re, io, base64
from pathlib import Path

def digest(value):
    if not isinstance(value, bytes): value=json.dumps(value,sort_keys=True,ensure_ascii=False).encode()
    return hashlib.sha256(value).hexdigest()
def confined(root, name):
    path=(root/name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file(): raise ValueError('Fuente fuera del paquete o ausente')
    if path.stat().st_size>2_000_000: raise ValueError('Fuente excede 2 MB')
    return path

def load_package(directory):
    root=Path(directory).resolve(); manifest=json.loads(confined(root,'manifest.json').read_text())
    if set(manifest)-{'profile','label','sources','products','routes','contacts','homologs'}: raise ValueError('Campo de manifiesto desconocido')
    profile=manifest['profile']
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,40}',profile): raise ValueError('Perfil inválido')
    units=[]; originals=[]
    def archive(name,blob):
        sha=digest(blob)
        if not any(x['file']==name and x['sha256']==sha for x in originals): originals.append({'file':name,'sha256':sha,'bytes':len(blob),'base64':base64.b64encode(blob).decode('ascii')})
    archive('manifest.json',confined(root,'manifest.json').read_bytes())
    for source in manifest.get('sources',[]):
        if set(source)-{'file','format','id','approval','species','mapping'}: raise ValueError('Campo de fuente desconocido')
        path=confined(root,source['file']); blob=path.read_bytes(); sha=digest(blob)
        archive(source['file'],blob)
        fmt=source['format']; text=blob.decode('utf-8-sig'); records=[]
        if fmt=='legacy_faq':
            for n,line in enumerate(text.splitlines()[1:],1):
                parts=line.split(',')
                cuts=([0,1,2,3,6,7,len(parts)] if n==1 else [0,1,2,3,5,7,len(parts)] if n==12 else [0,1,2,3,4,6,len(parts)] if n==21 else [0,1,2,3,4,5,6] if len(parts)==6 else [0,1,2,3,5,6,len(parts)])
                vals=[','.join(parts[a:b]) for a,b in zip(cuts,cuts[1:])]
                if ','.join(vals)!=line or len(vals)!=6: raise ValueError('Parser no reversible')
                records.append(dict(id=f'faq-{n:02}',title=vals[1],text=vals[4]+' '+vals[5],stage=vals[2],keywords=vals[3],raw=line,line=n+1,approval='quarantine' if n in (17,25) else 'approved'))
        elif fmt=='jsonl': records=[json.loads(line) for line in text.splitlines() if line.strip()]
        elif fmt=='csv':
            mapping=source.get('mapping',{})
            reader=csv.DictReader(io.StringIO(text,newline=''))
            headers=reader.fieldnames or []
            targets=[mapping.get(k,k) for k in headers]
            if len(set(headers))!=len(headers) or len(set(targets))!=len(targets): raise ValueError('Cabeceras/mapping duplicados')
            records=[{mapping.get(k,k):v for k,v in row.items()} for row in reader]
        elif fmt=='markdown':
            for n,section in enumerate(re.split(r'(?m)^## ',text)):
                if section.strip():
                    title,_,body=section.partition('\n')
                    if not body.strip(): continue
                    records.append(dict(id=f'{source.get("id","md")}-{n}',title=title.lstrip('# '),text=body.strip(),line=text[:text.find(section)].count('\n')+1))
        else: raise ValueError('Formato no admitido')
        for i,r in enumerate(records):
            if set(r)-{'id','title','text','approval','species','stage','keywords','raw','line','valid_from','valid_until'}: raise ValueError('Campo de FAQ desconocido')
            for key in ('species','stage','keywords'):
                if key in r and not isinstance(r[key],str): raise ValueError('Metadato de FAQ requiere texto')
            if 'line' in r and (type(r['line']) is not int or r['line']<1): raise ValueError('Línea inválida')
            if not all(isinstance(r.get(k),str) and r[k].strip() for k in ('id','title','text')): raise ValueError('FAQ requiere id/title/text de texto no vacío')
            unit=dict(id=r['id'],title=r['title'],text=r['text'],approval=r.get('approval',source.get('approval','draft')),species=r.get('species',source.get('species','gallinas_ponedoras')),stage=r.get('stage','todas'),keywords=r.get('keywords',''),file=source['file'],line=int(r.get('line',i+1)),sha256=sha,raw=r.get('raw',r['text']),valid_from=r.get('valid_from'),valid_until=r.get('valid_until'))
            if unit['approval'] not in ('approved','draft','quarantine','retired'): raise ValueError('Aprobación inválida')
            if not unit['id'] or len(unit['text'])>18000: raise ValueError('Unidad inválida')
            units.append(unit)
    if len(units)>10000 or len({x['id'] for x in units})!=len(units): raise ValueError('IDs duplicados o exceso de unidades')
    data=dict(profile=profile,label=manifest.get('label',profile),units=units,originals=originals,manifest_sha256=digest(confined(root,'manifest.json').read_bytes()))
    data['table_provenance']={}
    for kind in ('products','routes','contacts','homologs'):
        val=manifest.get(kind,[])
        if isinstance(val,str):
            path=confined(root,val);blob=path.read_bytes();data[kind]=json.loads(blob);data['table_provenance'][kind]={'file':val,'sha256':digest(blob)}
            archive(val,blob)
        else:
            data[kind]=val;data['table_provenance'][kind]={'file':'manifest.json','sha256':data['manifest_sha256']}
        if len({r['id'] for r in data[kind]})!=len(data[kind]): raise ValueError('IDs comerciales duplicados')
    products={p['id']:p for p in data['products']}
    for p in products.values():
        if not all(k in p for k in ('id','name','brand')): raise ValueError('Producto incompleto')
    for r in data['routes']:
        if not r.get('products') or len(r['products'])>2 or any(p not in products or products[p]['brand']!='Finca' for p in r['products']): raise ValueError('Referencia de ruta inválida')
        aliases={'Fase':'production_phase','fase_produccion':'production_phase','tipo_produccion':'production_type','edad_semanas':'age_weeks','suministra_alimento':'other_feed','objetivo_pigmentacion':'pigmentation_goal','altura_msnm':'altitude_m','mide_produccion':'measures_production','color_ave':'bird_color','cantidad_ave':'flock_size','cantidad_sitios_productivos':'num_sites','perfil_producto_deseado':'desired_product_profile','municipio':'municipality','departamento':'department','especie':'species'}
        for c in r.get('conditions',[]): c['field']=aliases.get(c.get('field'),c.get('field'))
    data['table_sources']={}
    for kind in ('homologs','products','contacts','routes'):
        for row in data[kind]:
            if row.get('file'):
                path=confined(root,row['file']);blob=path.read_bytes();data['table_sources'][row['file']]=digest(blob);archive(row['file'],blob)
    from .validation import validate_data
    validate_data(data)
    data['hash']=digest(data)
    return data
