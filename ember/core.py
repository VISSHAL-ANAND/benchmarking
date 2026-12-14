import json, os, re, shutil, subprocess, platform, urllib.parse, urllib.request, sqlite3, uuid
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing
import psutil

GIB = 1024**3
ROOT = Path(os.environ.get('EMBER_HOME', Path.home()/'.local/share/ash-ember')).expanduser()
REPO = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$')
SHA = re.compile(r'^[0-9a-f]{40}$')
BENCHMARKS = [
 {'id':'swe','name':'SWE-bench','kind':'Agent','url':'https://github.com/SWE-bench/SWE-bench'},
 {'id':'swe-pro','name':'SWE-bench Pro','kind':'Agent','url':'https://github.com/scaleapi/SWE-bench_Pro-os'},
 {'id':'terminal','name':'Terminal-Bench','kind':'Agent','url':'https://www.tbench.ai/'},
 {'id':'humaneval','name':'HumanEval','kind':'Direct generation','url':'https://github.com/openai/human-eval'},
 {'id':'mbpp','name':'MBPP','kind':'Direct generation','url':'https://github.com/google-research/google-research/tree/master/mbpp'},
]
HARNESSES = [{'id':'direct','name':'Direct generation'}, {'id':'codex','name':'Codex OSS'}, {'id':'freehand','name':'Freehand'}, {'id':'openhands','name':'OpenHands'}, {'id':'opencode','name':'OpenCode'}, {'id':'mini-swe','name':'mini-SWE-agent'}, {'id':'swe-agent','name':'SWE-agent'}, {'id':'pi','name':'Pi Agent'}, {'id':'aider','name':'Aider'}, {'id':'terminus','name':'Terminus / Harbor'}, {'id':'custom','name':'Custom adapter'}]

def command(args):
    if not shutil.which(args[0]): return None
    try: return subprocess.run(args, capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError): return None

def hardware():
    ROOT.mkdir(parents=True,exist_ok=True)
    vm=psutil.virtual_memory(); disk=shutil.disk_usage(ROOT)
    output=command(['nvidia-smi','--query-gpu=index,uuid,name,memory.total,memory.free,memory.used,temperature.gpu,utilization.gpu,driver_version','--format=csv,noheader,nounits'])
    gpus=[]
    for line in (output or '').splitlines():
        a=[s.strip() for s in line.split(',')]
        if len(a)!=9: continue
        try: gpus.append(dict(index=int(a[0]),uuid=a[1],name=a[2],total=int(a[3])*1024**2,free=int(a[4])*1024**2,used=int(a[5])*1024**2,temperature=int(a[6]) if a[6].isdigit() else None,utilization=int(a[7]) if a[7].isdigit() else None,driver=a[8]))
        except ValueError: continue
    cpu=platform.processor() or platform.machine()
    try:
        for line in Path('/proc/cpuinfo').read_text().splitlines():
            if line.startswith('model name'): cpu=line.split(':',1)[1].strip(); break
    except OSError: pass
    return dict(os=platform.platform(),cpu=cpu,cores=psutil.cpu_count(logical=False),threads=psutil.cpu_count(),cpu_percent=psutil.cpu_percent(interval=None),ram=dict(total=vm.total,available=vm.available),disk=dict(total=disk.total,free=disk.free,path=str(ROOT)),gpus=gpus,docker=bool(command(['docker','info','--format','{{.ServerVersion}}'])),llama_server=bool(shutil.which('llama-server')),git=bool(shutil.which('git')),cuda_toolkit=command(['nvcc','--version']),sampled_at=datetime.now(timezone.utc).isoformat())

def hf(path, params=None):
    url='https://huggingface.co/api/'+path
    if params: url+='?'+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={'User-Agent':'ASH-EMBER/0.2','Accept':'application/json'})
    with urllib.request.urlopen(req,timeout=18) as response:
        if urllib.parse.urlsplit(response.geturl()).hostname != 'huggingface.co': raise ValueError('Unexpected registry redirect')
        data=response.read(8*1024*1024+1)
        if len(data)>8*1024*1024: raise ValueError('Registry response too large')
        return json.loads(data)

def search_models(q):
    return [{'id':m['id'],'downloads':m.get('downloads'),'likes':m.get('likes')} for m in hf('models',{'search':q,'filter':'gguf','limit':24,'sort':'downloads','direction':-1}) if REPO.fullmatch(m.get('id',''))]

def model_info(repo):
    if not REPO.fullmatch(repo): raise ValueError('Use owner/repository')
    info=hf('models/'+urllib.parse.quote(repo,safe='/'),{'blobs':'true'})
    revision=info.get('sha','')
    if not SHA.fullmatch(revision): raise ValueError('Registry did not return an immutable revision')
    files=[]
    for s in info.get('siblings',[]):
        name=s.get('rfilename','')
        if not name.lower().endswith('.gguf'): continue
        # Exclude split weights and multimodal projector files until supported.
        if re.search(r'-\d{5}-of-\d{5}\.gguf$',name,re.I) or 'mmproj' in name.lower(): continue
        size=s.get('size') or (s.get('lfs') or {}).get('size')
        if isinstance(size,int) and size>0: files.append({'name':name,'size':size,'sha256':(s.get('lfs') or {}).get('sha256')})
    return {'repo':repo,'revision':revision,'gated':bool(info.get('gated')),'license':(info.get('cardData') or {}).get('license'),'files':files}

def resource_screen(size, hw, gpu_index=0):
    """A conservative rejection screen, NOT a proof of model fit."""
    reasons=[]; gpu=next((g for g in hw['gpus'] if g['index']==gpu_index),None)
    if not isinstance(size,int) or isinstance(size,bool) or size<=0: reasons.append('Unknown weight size')
    if gpu is None: reasons.append('No selected NVIDIA GPU detected')
    if reasons: return {'state':'blocked','reasons':reasons,'runnable':False}
    # 2 GiB or 20% free VRAM reserve, plus 25% weight overhead. KV cache not known yet.
    budget=max(0,min(gpu['free'],gpu['total'])-max(2*GIB,int(gpu['total']*.20)))
    estimate=(size*5+3)//4
    if estimate>budget: reasons.append('Weights and preliminary overhead exceed VRAM budget')
    if hw['ram']['available']<max(4*GIB, size+2*GIB): reasons.append('Insufficient available host RAM for conservative staging')
    if hw['disk']['free']<2*size+10*GIB: reasons.append('Insufficient disk for weights and staging')
    return {'state':'blocked' if reasons else 'candidate','reasons':reasons or ['Passes preliminary size screen; architecture, context/KV cache and isolated runtime preflight still required'], 'runnable':False,'weight_bytes':size,'estimated_bytes':estimate,'gpu_budget_bytes':budget}

def db():
    ROOT.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(ROOT/'workspace.sqlite3'); c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)'); return c

def save_plan(payload):
    ident=str(uuid.uuid4()); created=datetime.now(timezone.utc).isoformat()
    with closing(db()) as c, c: c.execute('INSERT INTO plans VALUES(?,?,?)',(ident,created,json.dumps(payload)))
    return {'id':ident,'created':created,**payload}

def plans():
    with closing(db()) as c: return [{'id':r['id'],'created':r['created'],**json.loads(r['payload'])} for r in c.execute('SELECT * FROM plans ORDER BY created DESC')]


def get_plan(ident):
    with closing(db()) as c:
        r=c.execute('SELECT * FROM plans WHERE id=?',(ident,)).fetchone()
        return {'id':r['id'],'created':r['created'],**json.loads(r['payload'])} if r else None
