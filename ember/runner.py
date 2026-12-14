"""Direct-generation evaluation, using original benchmark tests in isolated containers."""
import ast
import gzip
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from contextlib import closing
from . import core

DATASETS = {
    'humaneval': ('https://raw.githubusercontent.com/openai/human-eval/b9453e8f1865df0a0057a1383767caa400acfbcf/data/HumanEval.jsonl.gz', 164),
    'mbpp': ('https://raw.githubusercontent.com/google-research/google-research/4f8b1d34ffe4f6440b4ed5a14af16b22699e8546/mbpp/mbpp.jsonl', 500),
}
IMAGE = 'python:3.11-slim'
PROTOCOL = 'ember-direct-chat-v1'
ACTIVE = ('queued','preparing','running','cancelling')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def request_json(url, payload=None, token=None, timeout=120):
    headers = {'Accept':'application/json'}
    if token:
        headers['Authorization'] = 'Bearer '+token
    if payload is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=None if payload is None else json.dumps(payload).encode(), headers=headers)
    with urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
        raw = r.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:
            raise RuntimeError('Model response exceeds limit')
        return json.loads(raw)

def endpoint():
    url = os.environ.get('EMBER_MODEL_API','http://127.0.0.1:8080/v1').rstrip('/')
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.query or p.fragment or not p.path.endswith('/v1'):
        raise ValueError('Set EMBER_MODEL_API to a trusted OpenAI-compatible /v1 URL')
    if p.scheme=='http' and p.hostname not in ('localhost','127.0.0.1','::1'):
        raise ValueError('Non-loopback model endpoints must use HTTPS')
    return url

def models():
    items = request_json(endpoint()+'/models',token=os.environ.get('EMBER_MODEL_KEY'),timeout=8)['data']
    return sorted(set(x['id'] for x in items if isinstance(x.get('id'),str) and 0<len(x['id'])<=300))

def connect():
    core.ROOT.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(core.ROOT/'evaluation.sqlite3',timeout=15)
    c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, state TEXT NOT NULL, payload TEXT NOT NULL)')
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON jobs ((1)) WHERE state IN ('queued','preparing','running','cancelling')")
    return c

def read_jobs():
    with closing(connect()) as c:
        return [json.loads(r['payload']) for r in c.execute('SELECT payload FROM jobs ORDER BY rowid DESC')]

def get_job(job_id):
    with closing(connect()) as c:
        r=c.execute('SELECT payload FROM jobs WHERE id=?',(job_id,)).fetchone()
        return json.loads(r['payload']) if r else None

def mutate(job_id, fn):
    with closing(connect()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT payload FROM jobs WHERE id=?',(job_id,)).fetchone()
        if not r: raise KeyError(job_id)
        j=json.loads(r['payload'])
        fn(j)
        c.execute('UPDATE jobs SET state=?,payload=? WHERE id=?',(j['state'],json.dumps(j),job_id))
        return j

def interrupt_old():
    for j in read_jobs():
        if j['state'] in ACTIVE:
            mutate(j['id'],lambda x:x.update(state='interrupted',error='Service stopped before completion. Partial evidence retained.'))

def start_job(model, benchmark, limit):
    if benchmark not in DATASETS: raise ValueError('Only HumanEval and MBPP direct evaluation are implemented')
    hw=core.hardware()
    if not hw['docker']: raise ValueError('A working Docker daemon is required; generated code is never run on the host')
    if hw['ram']['available']<2*core.GIB or hw['disk']['free']<3*core.GIB: raise ValueError('At least 2 GiB available host RAM and 3 GiB free workspace storage are required for grading')
    if model not in models(): raise ValueError('Select a model currently advertised by the configured endpoint')
    full=DATASETS[benchmark][1]
    if limit is not None and not 1<=limit<=full: raise ValueError('Invalid task limit')
    j=dict(id=str(uuid.uuid4()),state='queued',model=model,model_identity='Endpoint-reported model ID; weights not independently verified',endpoint=endpoint(),benchmark=benchmark,protocol=PROTOCOL,total=limit or full,full_dataset=limit is None or limit==full,completed=0,passed=0,failed=0,created=time.time(),tasks=[],error=None,eta_seconds=None,temperature=0,max_tokens=2048)
    try:
        with closing(connect()) as c,c:
            c.execute('INSERT INTO jobs VALUES(?,?,?)',(j['id'],j['state'],json.dumps(j)))
    except sqlite3.IntegrityError as e:
        raise ValueError('Another benchmark is active') from e
    threading.Thread(target=execute,args=(j['id'],),daemon=True).start()
    return j

def cancelled(job_id):
    return get_job(job_id)['state']=='cancelling'

def cancel(job_id):
    def apply(j):
        if j['state'] in ACTIVE: j['state']='cancelling'
    return mutate(job_id,apply)

def transition(job_id, state, **fields):
    def apply(j):
        if j['state']!='cancelling': j.update(state=state,**fields)
        elif state in ('completed','failed','cancelled'): j.update(state='cancelled',eta_seconds=None)
    return mutate(job_id,apply)

def dataset(benchmark):
    url,count=DATASETS[benchmark]
    with urllib.request.build_opener(NoRedirect()).open(url,timeout=40) as response:
        raw=response.read(8*1024*1024+1)
    if len(raw)>8*1024*1024: raise RuntimeError('Dataset exceeds limit')
    digest=hashlib.sha256(raw).hexdigest()
    decoded=gzip.decompress(raw) if benchmark=='humaneval' else raw
    items=[json.loads(line) for line in decoded.splitlines() if line.strip()]
    if benchmark=='mbpp': items=sorted((x for x in items if 11<=x['task_id']<=510),key=lambda x:x['task_id'])
    if len(items)!=count or len({x['task_id'] for x in items})!=count: raise RuntimeError('Unexpected dataset size or duplicate tasks')
    return items,digest

def prompt_for(benchmark, task):
    if benchmark=='humaneval':
        return 'Return only runnable Python source, including the requested function definition. Do not include explanations or tests.\n\n'+task['prompt']
    # Original MBPP test split. Public assertions are supplied as examples; this is explicitly recorded in the protocol.
    return 'Return only runnable Python source implementing the requested function. Do not include explanations or tests.\n\n'+task['text']+'\nExamples:\n'+'\n'.join(task['test_list'])

def extract_code(text):
    if not isinstance(text,str): raise RuntimeError('Endpoint did not return textual code')
    m=re.search(r'\x60\x60\x60(?:python|py)?\s*\n(.*?)\x60\x60\x60',text,re.S|re.I)
    return (m.group(1) if m else text).strip()

def generate(j,task):
    if endpoint()!=j['endpoint']: raise RuntimeError('Configured endpoint changed')
    response=request_json(j['endpoint']+'/chat/completions',{'model':j['model'],'messages':[{'role':'user','content':prompt_for(j['benchmark'],task)}],'temperature':0,'max_tokens':j['max_tokens'],'stream':False},os.environ.get('EMBER_MODEL_KEY'))
    return extract_code(response['choices'][0]['message']['content'])

def program(benchmark,task,code):
    if benchmark=='humaneval':
        return code+'\n'+task['test']+'\ncheck('+task['entry_point']+')\n'
    return task.get('test_setup_code','')+'\n'+code+'\n'+'\n'.join(task['test_list'])+'\n'

def docker_cmd(args, timeout):
    return subprocess.run(['docker',*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=timeout,check=True)

def image_id():
    # Resolve once to the actual local image ID; record it in every result.
    try: return docker_cmd(['image','inspect','--format','{{.Id}}',IMAGE],15).stdout.strip()
    except subprocess.CalledProcessError:
        docker_cmd(['pull',IMAGE],600)
        return docker_cmd(['image','inspect','--format','{{.Id}}',IMAGE],15).stdout.strip()

def grade(image,source,job_id):
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',image): raise RuntimeError('Invalid grader image ID')
    try: ast.parse(source)
    except SyntaxError: return False,'syntax_error'
    name='ember-grade-'+job_id+'-'+uuid.uuid4().hex[:8]
    marker='EMBER_PASS_'+uuid.uuid4().hex
    # No host mounts, network, credentials or GPU access. Code runs as non-root.
    command=['docker','run','--rm','-i','--name',name,'--network','none','--read-only','--tmpfs','/tmp:rw,noexec,nosuid,size=16m','--memory','256m','--memory-swap','256m','--cpus','1','--pids-limit','32','--ulimit','nofile=64:64','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65534:65534','--log-driver','none',image,'timeout','--kill-after=2s','15s','python','-I','-B','-c','import sys; exec(compile(sys.stdin.read(), "<candidate>", "exec"), {"__name__":"__main__"})']
    # Only a success marker after all assertions is accepted; stdout is bounded.
    wrapped="import sys as _ember_sys, os as _ember_os\n_ember_out=_ember_sys.stdout\n_ember_sys.stdout=open(_ember_os.devnull,'w')\n"+ "exec(compile("+repr(source)+", '<candidate>', 'exec'), {'__name__': '__main__'})\n"+"_ember_out.write("+repr(marker+"\n")+")\n_ember_out.flush()\n"
    try:
        # Capture at most a bounded marker using a temporary file backed by a size-capped host pipe reader.
        import selectors
        p=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        def feed():
            try:
                p.stdin.write(wrapped.encode());p.stdin.close()
            except (BrokenPipeError,OSError): pass
        threading.Thread(target=feed,daemon=True).start()
        output=bytearray(); deadline=time.monotonic()+20
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout,selectors.EVENT_READ)
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0 or not sel.select(remaining):
                    return False,'timeout'
                chunk=os.read(p.stdout.fileno(),1024)
                if not chunk: break
                output.extend(chunk)
                if len(output)>4096: return False,'output_limit'
        rc=p.wait(timeout=max(0.1,deadline-time.monotonic()))
        if rc==124: return False,'timeout'
        if rc in (125,126,127): raise RuntimeError('Docker grader failed to launch')
        if rc==137: raise RuntimeError('Docker grader killed; investigate resource limits')
        return (rc==0 and marker.encode() in output, 'passed' if rc==0 and marker.encode() in output else 'failed_tests')
    except subprocess.TimeoutExpired: return False,'timeout'
    finally:
        if 'p' in locals() and p.poll() is None:
            p.kill();p.wait()
        if 'p' in locals():
            p.stdout.close()
        try: docker_cmd(['rm','-f',name],10)
        except subprocess.SubprocessError: pass

def execute(job_id):
    try:
        j=transition(job_id,'preparing')
        if cancelled(job_id): transition(job_id,'cancelled');return
        items,digest=dataset(j['benchmark'])
        image=image_id()
        j=transition(job_id,'running',dataset_url=DATASETS[j['benchmark']][0],dataset_sha256=digest,grader_image=image,started=time.time())
        for task in items[:j['total']]:
            if cancelled(job_id): transition(job_id,'cancelled');return
            t=time.monotonic()
            code=generate(j,task)
            if cancelled(job_id): transition(job_id,'cancelled');return
            passed,reason=grade(image,program(j['benchmark'],task,code),job_id)
            elapsed=time.monotonic()-t
            def record(x):
                x['tasks'].append(dict(task_id=task['task_id'],passed=passed,outcome=reason,seconds=elapsed,completion=code))
                x['completed']+=1;x['passed']+=int(passed);x['failed']+=int(not passed)
                x['eta_seconds']=round(sum(t['seconds'] for t in x['tasks'])/x['completed']*(x['total']-x['completed']))
            mutate(job_id,record)
        transition(job_id,'completed',eta_seconds=0,finished=time.time())
    except Exception as exc:
        # Do not store endpoint response bodies or credentials in logs.
        transition(job_id,'failed',error='Evaluation stopped: '+type(exc).__name__+'. Check endpoint availability, dataset access and Docker.',eta_seconds=None,finished=time.time())
