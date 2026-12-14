import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from ember import core
from ember.app import app
G=core.GIB

def hw():
    return {'gpus':[{'index':0,'free':11*G,'total':12*G}], 'ram':{'available':24*G},'disk':{'free':100*G}}

class Safety(unittest.TestCase):
    def test_candidate_is_never_runnable(self):
        s=core.resource_screen(5*G,hw()); self.assertEqual(s['state'],'candidate'); self.assertFalse(s['runnable'])
    def test_large_blocked(self): self.assertEqual(core.resource_screen(14*G,hw())['state'],'blocked')
    def test_no_gpu(self): self.assertEqual(core.resource_screen(G,{**hw(),'gpus':[]})['state'],'blocked')
    def test_unknown_size(self): self.assertEqual(core.resource_screen(None,hw())['state'],'blocked')
    def test_low_ram(self): self.assertEqual(core.resource_screen(5*G,{**hw(),'ram':{'available':G}})['state'],'blocked')
    def test_low_disk(self): self.assertEqual(core.resource_screen(5*G,{**hw(),'disk':{'free':G}})['state'],'blocked')
    def test_busy_gpu(self): self.assertEqual(core.resource_screen(5*G,{**hw(),'gpus':[{'index':0,'total':12*G,'free':3*G}]})['state'],'blocked')
    def test_registry_excludes_split_unknown_and_projector(self):
        data={'sha':'a'*40,'siblings':[{'rfilename':'x.gguf','size':G},{'rfilename':'x-00001-of-00002.gguf','size':G},{'rfilename':'mmproj.gguf','size':G},{'rfilename':'unknown.gguf'}]}
        with patch.object(core,'hf',return_value=data): self.assertEqual([x['name'] for x in core.model_info('a/b')['files']],['x.gguf'])

class API(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=patch.object(core,'ROOT',Path(self.t.name));self.root.start();self.c=TestClient(app)
        self.payload={'repo':'a/b','revision':'a'*40,'filename':'x.gguf','gpu':0,'harness':'direct','benchmarks':['humaneval'],'results_repo':'a/results'}
        self.m={'repo':'a/b','revision':'a'*40,'files':[{'name':'x.gguf','size':5*G,'sha256':None}],'gated':False,'license':'mit'}
    def tearDown(self): self.root.stop();self.t.cleanup()
    def test_ui(self): self.assertEqual(self.c.get('/').status_code,200)
    def test_catalog_five(self): self.assertEqual(len(self.c.get('/api/catalog').json()['benchmarks']),5)
    def test_real_hardware(self): self.assertIn('ram',self.c.get('/api/hardware').json())
    def test_bad_host(self): self.assertEqual(self.c.get('/api/catalog',headers={'host':'evil.example'}).status_code,400)
    def test_csrf(self): self.assertEqual(self.c.post('/api/plans',json=self.payload,headers={'origin':'https://evil.example'}).status_code,403)
    def test_agent_protocol(self): self.assertEqual(self.c.post('/api/plans',json={**self.payload,'benchmarks':['swe']}).status_code,400)
    def test_plan_persists_not_runnable(self):
        with patch.object(core,'model_info',return_value=self.m),patch.object(core,'hardware',return_value=hw()):
            r=self.c.post('/api/plans',json=self.payload); self.assertEqual(r.status_code,201,r.text);self.assertFalse(r.json()['runnable']);self.assertEqual(self.c.get('/api/plans').json()[0]['id'],r.json()['id'])
    def test_stale_revision(self):
        with patch.object(core,'model_info',return_value={**self.m,'revision':'b'*40}): self.assertEqual(self.c.post('/api/plans',json=self.payload).status_code,409)
    def test_blocked_cannot_save(self):
        with patch.object(core,'model_info',return_value={**self.m,'files':[{'name':'x.gguf','size':20*G,'sha256':None}]}),patch.object(core,'hardware',return_value=hw()): self.assertEqual(self.c.post('/api/plans',json=self.payload).status_code,409)
    def test_gated_cannot_save(self):
        with patch.object(core,'model_info',return_value={**self.m,'gated':True}): self.assertEqual(self.c.post('/api/plans',json=self.payload).status_code,400)
    def test_export_plan(self):
        with patch.object(core,'model_info',return_value=self.m),patch.object(core,'hardware',return_value=hw()):
            plan=self.c.post('/api/plans',json=self.payload).json()
        r=self.c.get('/api/plans/'+plan['id']+'/export'); self.assertEqual(r.status_code,200); self.assertEqual(r.json()['plan'],plan); self.assertEqual(r.json()['artifact_type'],'experiment_plan');self.assertIn('attachment',r.headers['content-disposition'])
    def test_export_missing(self):
        self.assertEqual(self.c.get('/api/plans/00000000-0000-0000-0000-000000000000/export').status_code,404)
        self.assertEqual(self.c.get('/api/plans/not-a-uuid/export').status_code,422)
    def test_brand_assets(self):
        self.assertIn('EMBER',self.c.get('/').text);self.assertEqual(self.c.get('/assets/mark.svg').status_code,200)
    def test_no_execution_endpoint(self): self.assertEqual(self.c.post('/api/run',json={}).status_code,404)

if __name__=='__main__': unittest.main()
