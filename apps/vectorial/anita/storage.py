import json, uuid, math
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from qdrant_client import QdrantClient, models as qm
from openai import OpenAI
from . import config
from .packages import digest

def eligible_units(data,approval='approved',species=None):
    from datetime import date
    today=date.today().isoformat()
    return [u for u in data['units'] if u['approval']==approval and (not species or u['species']==species) and (not u.get('valid_from') or u['valid_from']<=today) and (not u.get('valid_until') or u['valid_until']>=today)]

class Store:
    def __init__(self):
        self.q=QdrantClient(url=config.QDRANT_URL,timeout=8,check_compatibility=False)
        self.ai=OpenAI(api_key=config.api_key(),timeout=18,max_retries=0)
    @contextmanager
    def db(self):
        with psycopg.connect(config.DSN,connect_timeout=4,row_factory=dict_row) as db: yield db
    def init(self):
        with self.db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS releases(id text PRIMARY KEY, profile text NOT NULL, hash text NOT NULL, data jsonb NOT NULL, model text NOT NULL, dimension int NOT NULL, collection text NOT NULL, created_at timestamptz DEFAULT now(), UNIQUE(profile,hash)); CREATE TABLE IF NOT EXISTS active(profile text PRIMARY KEY, release_id text NOT NULL REFERENCES releases(id)); CREATE TABLE IF NOT EXISTS embeddings(hash text PRIMARY KEY, model text NOT NULL, dimension int NOT NULL, vector jsonb NOT NULL);''')
    def active(self,profile):
        with self.db() as db: return db.execute('SELECT r.* FROM releases r JOIN active a ON a.release_id=r.id WHERE a.profile=%s',(profile,)).fetchone()
    def embed(self,text):
        return self.ai.embeddings.create(model=config.EMBED_MODEL,input=text).data[0].embedding
    def publish(self,data):
        with self.db() as db:
            db.execute('SELECT pg_advisory_xact_lock(7823144)')
            old=db.execute('SELECT * FROM releases WHERE profile=%s AND hash=%s',(data['profile'],data['hash'])).fetchone()
            if old:
                self.verify(old)
                db.execute('INSERT INTO active VALUES (%s,%s) ON CONFLICT(profile) DO UPDATE SET release_id=excluded.release_id',(data['profile'],old['id']))
                return old['id']
            rid=str(uuid.uuid4()); collection='release_'+rid.replace('-','')
            self.q.create_collection(collection,vectors_config=qm.VectorParams(size=config.DIMENSION,distance=qm.Distance.COSINE))
            try:
                points=[]
                for u in data['units']:
                    if u['approval']!='approved': continue
                    text=u['title']+'\n'+u['keywords']+'\n'+u['text']; h=digest([text,config.EMBED_MODEL,config.DIMENSION])
                    cached=db.execute('SELECT vector FROM embeddings WHERE hash=%s',(h,)).fetchone()
                    vector=cached['vector'] if cached else self.embed(text)
                    if len(vector)!=config.DIMENSION or not all(math.isfinite(x) for x in vector): raise ValueError('Dimensión incompatible')
                    if not cached: db.execute('INSERT INTO embeddings VALUES (%s,%s,%s,%s)',(h,config.EMBED_MODEL,config.DIMENSION,Jsonb(vector)))
                    points.append(qm.PointStruct(id=str(uuid.uuid5(uuid.UUID(rid),u['id'])),vector=vector,payload={'id':u['id'],'species':u['species'],'valid_from':u['valid_from'] or '0001-01-01','valid_until':u['valid_until'] or '9999-12-31','content_hash':digest(u)}))
                if points: self.q.upsert(collection,points,wait=True)
                if self.q.count(collection,exact=True).count!=len(points): raise RuntimeError('Índice incompleto')
                persisted,_=self.q.scroll(collection,limit=10000,with_payload=True,with_vectors=False)
                if {p.payload['id']:p.payload['content_hash'] for p in persisted}!={u['id']:digest(u) for u in data['units'] if u['approval']=='approved'}: raise RuntimeError('Índice no conserva hashes')
                db.execute('INSERT INTO releases(id,profile,hash,data,model,dimension,collection) VALUES(%s,%s,%s,%s,%s,%s,%s)',(rid,data['profile'],data['hash'],Jsonb(data),config.EMBED_MODEL,config.DIMENSION,collection))
                db.execute('INSERT INTO active VALUES(%s,%s) ON CONFLICT(profile) DO UPDATE SET release_id=excluded.release_id',(data['profile'],rid))
                return rid
            except Exception:
                self.q.delete_collection(collection)
                raise
    def verify(self,r):
        if r['model']!=config.EMBED_MODEL or r['dimension']!=config.DIMENSION: raise ValueError('Modelo/dimensión incompatibles')
        expected=sum(u['approval']=='approved' for u in r['data']['units'])
        if self.q.count(r['collection'],exact=True).count!=expected: raise RuntimeError('Índice incompleto')
        points,_=self.q.scroll(r['collection'],limit=10000,with_payload=True,with_vectors=True)
        hashes={p.payload['id']:p.payload.get('content_hash') for p in points}
        if hashes!={u['id']:digest(u) for u in r['data']['units'] if u['approval']=='approved'}: raise RuntimeError('Integridad del índice inválida')
        by_id={p.payload['id']:p for p in points}
        with self.db() as db:
            for u in r['data']['units']:
                if u['approval']!='approved': continue
                text=u['title']+'\n'+u['keywords']+'\n'+u['text'];h=digest([text,r['model'],r['dimension']])
                cache=db.execute('SELECT vector FROM embeddings WHERE hash=%s',(h,)).fetchone()
                if not cache: raise RuntimeError('Embedding canónico ausente')
                expected=cache['vector'];actual=by_id[u['id']].vector;norm=math.sqrt(sum(x*x for x in expected))
                if not norm or len(actual)!=r['dimension'] or any(abs(a-e/norm)>1e-5 for a,e in zip(actual,expected)): raise RuntimeError('Vector alterado')
    def rollback(self,profile,rid):
        with self.db() as db:
            db.execute('SELECT pg_advisory_xact_lock(7823144)')
            r=db.execute('SELECT * FROM releases WHERE id=%s AND profile=%s',(rid,profile)).fetchone()
            if not r: raise ValueError('Release no pertenece al perfil')
            self.verify(r)
            db.execute('INSERT INTO active VALUES(%s,%s) ON CONFLICT(profile) DO UPDATE SET release_id=excluded.release_id',(profile,rid))
    def retrieve(self,r,question,species,original_question=None):
        units={u['id']:u for u in eligible_units(r['data'],species=species)}
        queries=list(dict.fromkeys([original_question or question,question]))
        # Original and expansion remain independent signals; no generated expansion
        # may erase the terms or meaning of the user's original request.
        embeddings=self.ai.embeddings.create(model=config.EMBED_MODEL,input=queries).data
        if len(embeddings)!=len(queries): raise RuntimeError('Embeddings incompletos')
        vectors=[item.embedding for item in sorted(embeddings,key=lambda item:item.index)]
        point_ids=[str(uuid.uuid5(uuid.UUID(r['id']),key)) for key in units]
        if not point_ids:return []
        filt=qm.Filter(must=[qm.HasIdCondition(has_id=point_ids)])
        dense=[]
        for vector in vectors:
            hits=self.q.query_points(r['collection'],query=vector,query_filter=filt,limit=12).points
            dense.append([p.payload['id'] for p in hits if p.payload['id'] in units])
        lexical=[]
        with self.db() as db:
            for query in queries:
                rows=db.execute("""WITH lexemes AS (SELECT unnest(tsvector_to_array(to_tsvector('spanish',%s))) AS lexeme), query AS (SELECT to_tsquery('spanish',coalesce(string_agg(quote_literal(lexeme),' | '),'')) AS q FROM lexemes) SELECT u->>'id' AS id, ts_rank_cd(setweight(to_tsvector('spanish',coalesce(u->>'title','')),'A') || setweight(to_tsvector('spanish',coalesce(u->>'keywords','')),'B') || setweight(to_tsvector('spanish',coalesce(u->>'text','')),'D'), query.q) AS score FROM releases, jsonb_array_elements(data->'units') u, query WHERE releases.id=%s ORDER BY score DESC, u->>'id'""",(query,r['id'])).fetchall()
                lexical.append([row['id'] for row in rows if row['score']>0 and row['id'] in units])
        scores={}
        for ranking in dense+lexical:
            for i,key in enumerate(ranking):scores[key]=scores.get(key,0)+1/(30+i+1)
        ranked=sorted(scores,key=scores.get,reverse=True)
        # Retain the leader of every independent dense/lexical interpretation,
        # then fill by RRF: neither original nor expanded signals disappear.
        retained=[]
        for ranking in dense+lexical:
            if ranking and ranking[0] not in retained:retained.append(ranking[0])
        chosen=(retained+[key for key in ranked if key not in retained])[:5]
        chosen.sort(key=scores.get,reverse=True)
        return [units[key] for key in chosen]
