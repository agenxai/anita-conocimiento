import httpx
class KnowledgeClient:
    def __init__(self,url='http://127.0.0.1:18101'): self.url=url
    def query(self,question,context=None,channel='text',profile='synthetic',history=None):
        response=httpx.post(self.url+'/v1/query',json=dict(question=question,context=context or {},channel=channel,profile=profile,history=history or []),timeout=45)
        response.raise_for_status(); return response.json()
    def text(self,question,**kwargs): return self.query(question,channel='text',**kwargs)
    def voice(self,question,**kwargs): return self.query(question,channel='voice',**kwargs)
