from pathlib import Path
from uuid import UUID
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import core, runner
from contextlib import asynccontextmanager
import fcntl

@asynccontextmanager
async def lifespan(app):
    core.ROOT.mkdir(parents=True,exist_ok=True)
    with (core.ROOT/'service.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        runner.interrupt_old()
        yield


app=FastAPI(title='ASH // EMBER',version='0.3.0',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','[::1]','testserver'])
@app.middleware('http')
async def security(request:Request, call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin=request.headers.get('origin')
        if origin and origin!=str(request.base_url).rstrip('/'):
            return JSONResponse({'detail':'Cross-origin mutation denied'},status_code=403)
        if request.headers.get('sec-fetch-site') in ('cross-site','same-site'):
            return JSONResponse({'detail':'Cross-origin mutation denied'},status_code=403)
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response

class Plan(BaseModel):
    repo:str=Field(max_length=180)
    revision:str=Field(min_length=40,max_length=40)
    filename:str=Field(min_length=1,max_length=300)
    gpu:int=Field(ge=0,le=128)
    harness:str=Field(max_length=50)
    benchmarks:list[str]=Field(min_length=1,max_length=5)
    results_repo:str=Field(default='',max_length=200)

@app.get('/api/hardware')
def hw(): return core.hardware()
@app.get('/api/catalog')
def catalog(): return {'benchmarks':core.BENCHMARKS,'harnesses':core.HARNESSES,'execution_enabled':True,'runnable_benchmarks':list(runner.DATASETS)}
@app.get('/api/models/search')
def search(q:str=Query(min_length=2,max_length=100)):
    try: return core.search_models(q)
    except Exception: raise HTTPException(502,'Hugging Face registry unavailable; retry when connected')
@app.get('/api/models/info')
def info(repo:str=Query(max_length=180),gpu:int=Query(default=0,ge=0,le=128)):
    if not core.REPO.fullmatch(repo): raise HTTPException(400,'Enter owner/repository')
    try: m=core.model_info(repo)
    except Exception: raise HTTPException(502,'Could not retrieve exact model metadata')
    h=core.hardware()
    for f in m['files']:
        f['screen']=core.resource_screen(f['size'],h,gpu)
        if m['gated']: f['screen']={'state':'blocked','runnable':False,'reasons':['Gated model authentication is not supported yet']}
    return m
@app.get('/api/plans')
def list_plans(): return core.plans()
@app.get('/api/plans/{plan_id}/export')
def export_plan(plan_id:UUID):
    plan=core.get_plan(str(plan_id))
    if plan is None: raise HTTPException(404,'Plan not found')
    return JSONResponse({'schema_version':1,'product':'EMBER','artifact_type':'experiment_plan','plan':plan},headers={'Content-Disposition':f'attachment; filename="ember-plan-{plan_id}.json"'})

@app.post('/api/plans',status_code=201)
def create_plan(p:Plan):
    if not core.REPO.fullmatch(p.repo) or not core.SHA.fullmatch(p.revision): raise HTTPException(400,'Invalid repository or revision')
    if p.results_repo and not core.REPO.fullmatch(p.results_repo): raise HTTPException(400,'Results repository must use owner/repository')
    if p.harness not in {h['id'] for h in core.HARNESSES} or not set(p.benchmarks)<={b['id'] for b in core.BENCHMARKS}: raise HTTPException(400,'Unknown harness or benchmark')
    if len(set(p.benchmarks))!=len(p.benchmarks): raise HTTPException(400,'Duplicate benchmark')
    if p.harness=='direct' and set(p.benchmarks)-{'humaneval','mbpp'}: raise HTTPException(400,'Direct generation cannot run agent benchmarks')
    if p.harness!='direct' and set(p.benchmarks)&{'humaneval','mbpp'}: raise HTTPException(400,'Agent-assisted scores require a separate protocol')
    try: model=core.model_info(p.repo)
    except Exception: raise HTTPException(502,'Could not revalidate model metadata')
    if model['revision']!=p.revision: raise HTTPException(409,'Registry revision changed; select again')
    f=next((f for f in model['files'] if f['name']==p.filename),None)
    if not f or model['gated']: raise HTTPException(400,'File unavailable or unsupported')
    h=core.hardware(); screen=core.resource_screen(f['size'],h,p.gpu)
    if screen['state']!='candidate': raise HTTPException(409,screen['reasons'])
    return core.save_plan({**p.model_dump(), 'state':'planned','runnable':False,'weight_bytes':f['size'],'weight_sha256':f['sha256'],'license':model['license'],'screen':screen,'hardware':h})

class RunRequest(BaseModel):
    model: str = Field(min_length=1,max_length=300)
    benchmark: str = Field(max_length=30)
    limit: int | None = Field(default=None,ge=1,le=500)

@app.get('/api/evaluation/models')
def evaluation_models():
    try:
        return {'models':runner.models(),'endpoint':runner.endpoint(),'docker':core.hardware()['docker']}
    except Exception:
        raise HTTPException(503,'Configured model endpoint unavailable. Start a model server and check EMBER_MODEL_API.')

@app.get('/api/evaluation/jobs')
def evaluation_jobs():
    return [{k:v for k,v in j.items() if k!='tasks'} for j in runner.read_jobs()]

@app.post('/api/evaluation/jobs',status_code=202)
def evaluation_start(p: RunRequest):
    try: return runner.start_job(p.model,p.benchmark,p.limit)
    except ValueError as exc: raise HTTPException(409,str(exc))
    except Exception: raise HTTPException(503,'Model endpoint or local evaluation service unavailable')

@app.post('/api/evaluation/jobs/{job_id}/cancel')
def evaluation_cancel(job_id: UUID):
    try: return runner.cancel(str(job_id))
    except KeyError: raise HTTPException(404,'Run not found')

@app.get('/api/evaluation/jobs/{job_id}/export')
def evaluation_export(job_id: UUID):
    j=runner.get_job(str(job_id))
    if j is None: raise HTTPException(404,'Run not found')
    return JSONResponse(j,headers={'Content-Disposition':f'attachment; filename="ember-result-{job_id}.json"'})

static=Path(__file__).parent/'static'
app.mount('/assets',StaticFiles(directory=static),name='assets')
@app.get('/')
def index(): return FileResponse(static/'index.html')
