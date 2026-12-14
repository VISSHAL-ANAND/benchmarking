import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from ember import core, runner
from ember.app import app

class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=patch.object(core,'ROOT',Path(self.tmp.name))
        self.root.start()
        self.client=TestClient(app)
        self.hw={'docker':True,'ram':{'available':8*core.GIB},'disk':{'free':20*core.GIB}}
    def tearDown(self):
        self.root.stop()
        self.tmp.cleanup()
    def create(self):
        with patch.object(core,'hardware',return_value=self.hw),patch.object(runner,'models',return_value=['served']),patch.object(runner.threading.Thread,'start'):
            return runner.start_job('served','humaneval',2)
    def test_job_persists(self):
        j=self.create()
        self.assertEqual(runner.get_job(j['id'])['state'],'queued')
        self.assertEqual(j['total'],2)
    def test_single_active(self):
        self.create()
        with self.assertRaisesRegex(ValueError,'Another'): self.create()
    def test_no_docker(self):
        with patch.object(core,'hardware',return_value={'docker':False}):
            with self.assertRaisesRegex(ValueError,'Docker'): runner.start_job('served','humaneval',None)
    def test_agent_bench_blocked(self):
        with self.assertRaises(ValueError): runner.start_job('served','swe',None)
    def test_restart_retains_evidence(self):
        j=self.create()
        runner.interrupt_old()
        self.assertEqual(runner.get_job(j['id'])['state'],'interrupted')
    def test_cancel(self):
        j=self.create()
        self.assertEqual(runner.cancel(j['id'])['state'],'cancelling')
        runner.transition(j['id'],'completed')
        self.assertEqual(runner.get_job(j['id'])['state'],'cancelled')
    def test_results_real_grader_outcomes(self):
        j=self.create()
        task={'task_id':'HumanEval/0','prompt':'def f():','entry_point':'f','test':'def check(f): assert f()==1'}
        with patch.object(runner,'dataset',return_value=([task,{**task,'task_id':'HumanEval/1'}],'sha')),patch.object(runner,'image_id',return_value='sha256:'+'a'*64),patch.object(runner,'generate',return_value='def f(): return 1'),patch.object(runner,'grade',side_effect=[(True,'passed'),(False,'failed_tests')]):
            runner.execute(j['id'])
        saved=runner.get_job(j['id'])
        self.assertEqual((saved['state'],saved['completed'],saved['passed'],saved['failed']),('completed',2,1,1))
        self.assertEqual(len(saved['tasks']),2)
        self.assertFalse(saved['full_dataset'])
        exported=self.client.get('/api/evaluation/jobs/'+j['id']+'/export')
        self.assertEqual(exported.json()['passed'],1)
    def test_failure_no_false_score(self):
        j=self.create()
        with patch.object(runner,'dataset',side_effect=OSError('secret')):
            runner.execute(j['id'])
        saved=runner.get_job(j['id'])
        self.assertEqual(saved['state'],'failed')
        self.assertEqual(saved['completed'],0)
        self.assertNotIn('secret',saved['error'])
    def test_endpoint_credentials_not_in_url(self):
        with patch.dict(runner.os.environ,{'EMBER_MODEL_API':'https://user:pw@example.com/v1'}):
            with self.assertRaises(ValueError): runner.endpoint()
    def test_extract_code(self):
        self.assertEqual(runner.extract_code('\x60\x60\x60python\ndef f(): return 1\n\x60\x60\x60'),'def f(): return 1')
    def test_http_agent_rejected(self):
        r=self.client.post('/api/evaluation/jobs',json={'model':'served','benchmark':'swe'})
        self.assertEqual(r.status_code,409)
    def test_grade_syntax_error_never_calls_docker(self):
        self.assertEqual(runner.grade('sha256:'+'a'*64,'def invalid:', 'fixture'),(False,'syntax_error'))

if __name__=='__main__': unittest.main()
