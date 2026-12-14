'use strict';
const $=id=>document.getElementById(id); const gib=x=>Number.isFinite(x)?`${(x/1073741824).toFixed(1)} GiB`:'—';
const state={hardware:null,catalog:null,model:null,file:null};
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function button(text,fn,cls='secondary'){const b=el('button',text,cls);b.type='button';b.addEventListener('click',fn);return b;}
async function api(path,options){const r=await fetch('/api/'+path,options);if(!r.ok){let d;try{d=(await r.json()).detail}catch{}throw new Error(Array.isArray(d)?d.join('; '):d||`Request failed (${r.status})`)}return r.json()}
const names={overview:'Overview',hardware:'Hardware',models:'Models',harnesses:'Harnesses','benchmarks-view':'Benchmarks',experiments:'Runs',results:'Results',settings:'Settings'};
function view(v){if(!names[v])return;document.querySelectorAll('.view').forEach(e=>e.hidden=e.id!==v);document.querySelectorAll('.nav').forEach(e=>{const active=e.dataset.view===v;e.classList.toggle('active',active);if(active)e.setAttribute('aria-current','page');else e.removeAttribute('aria-current')});$('crumb').textContent=names[v];if(v==='experiments'){loadPlans();refreshEndpoint();loadJobs()}if(v==='results')loadJobs()}
document.querySelectorAll('[data-view],[data-go]').forEach(b=>b.addEventListener('click',()=>view(b.dataset.view||b.dataset.go)));
function readPref(key){try{return localStorage.getItem('ember.'+key)!=='false'}catch{return true}}
function writePref(key,value){try{localStorage.setItem('ember.'+key,String(value));$('pref-status').textContent='Preferences saved in this browser.'}catch{$('pref-status').textContent='Browser storage unavailable; preference applies to this session only.'}}
$('pref-blocked').checked=$('hide-blocked').checked=readPref('hideBlocked');$('pref-refresh').checked=readPref('refresh');$('pref-blocked').addEventListener('change',()=>{$('hide-blocked').checked=$('pref-blocked').checked;writePref('hideBlocked',$('pref-blocked').checked);renderFiles()});$('pref-refresh').addEventListener('change',()=>writePref('refresh',$('pref-refresh').checked));
const samples=[];let sampleDevice=null,loadingHardware=false;
function bar(id,free,total){const e=$(id);e.hidden=!Number.isFinite(free)||!Number.isFinite(total)||total<=0;if(!e.hidden)e.value=Math.max(0,Math.min(100,Math.round((total-free)/total*100)))}
function chart(h){const g=h?.gpus[0];const key=g?.uuid??null;if(key!==sampleDevice||!h){samples.length=0;sampleDevice=key}const val=g?.utilization;const stamp=h?.sampled_at;if(Number.isFinite(val)&&val>=0&&val<=100&&stamp&&samples.at(-1)?.time!==stamp){samples.push({value:val,time:stamp});if(samples.length>40)samples.shift()}$('gpu-current').textContent=Number.isFinite(val)?`${val}%`:'—';$('sample-time').textContent=h?`Last hardware sample: ${new Date(stamp).toLocaleTimeString()}`:'No current samples.';$('gpu-chart').hidden=samples.length<2;$('gpu-chart-empty').hidden=samples.length>=2;$('gpu-chart-empty').textContent=Number.isFinite(val)?'Collecting live samples…':h?'No GPU utilization telemetry available.':'Connect to the local service to collect samples.';if(samples.length>=2){const first=Date.parse(samples[0].time),last=Date.parse(samples.at(-1).time);$('gpu-line').setAttribute('points',samples.map((s,i)=>`${last>first?(Date.parse(s.time)-first)/(last-first)*600:i/(samples.length-1)*600},${119-s.value*1.18}`).join(' '))}}
function clearHardware(){state.hardware=null;for(const id of ['gpu-name','vram','ram','disk'])$(id).textContent='—';for(const id of ['gpu-meta','vram-meta','ram-meta','disk-meta'])$(id).textContent='Unavailable';for(const id of ['vram-bar','ram-bar','disk-bar'])$(id).hidden=true;$('hardware-details').replaceChildren(el('dt','System'),el('dd','Unavailable'));$('gpu-inventory').textContent='Hardware unavailable.';$('gpu-select').replaceChildren(new Option('Hardware unavailable','0'));$('system-status').textContent='Unavailable';chart(null);state.model=null;state.file=null;$('model-detail').hidden=true;$('plan-panel').hidden=true;}
async function loadHardware(){if(loadingHardware)return;loadingHardware=true;try{const h=await api('hardware');state.hardware=h;$('connection').textContent='Local service connected';$('connection-dot').classList.add('online');$('connection-message').hidden=true;const g=h.gpus[0];$('gpu-name').textContent=g?g.name:'No NVIDIA GPU';$('gpu-meta').textContent=g?`${h.gpus.length} GPU(s) detected`:'GPU execution unavailable';$('vram').textContent=g?gib(g.free):'—';$('vram-meta').textContent=g?`${gib(g.total)} total`:'No GPU telemetry';bar('vram-bar',g?.free,g?.total);$('ram').textContent=gib(h.ram.available);$('ram-meta').textContent=`${gib(h.ram.total)} total`;bar('ram-bar',h.ram.available,h.ram.total);$('disk').textContent=gib(h.disk.free);$('disk-meta').textContent=`${gib(h.disk.total)} total`;bar('disk-bar',h.disk.free,h.disk.total);$('system-status').textContent='Detected';const dl=$('hardware-details');dl.replaceChildren();for(const [k,v] of Object.entries({'CPU':h.cpu,'CPU cores / threads':`${h.cores??'—'} / ${h.threads??'—'}`,'CPU utilization':Number.isFinite(h.cpu_percent)?`${h.cpu_percent}%`:'Unavailable','RAM':`${gib(h.ram.available)} available / ${gib(h.ram.total)}`,'Storage':`${gib(h.disk.free)} free / ${gib(h.disk.total)}`,'Operating system':h.os,'NVIDIA driver':g?.driver||'Not detected','CUDA toolkit':h.cuda_toolkit||'Not detected','Docker':h.docker?'Available':'Not available','llama-server':h.llama_server?'Available':'Not available','Git':h.git?'Available':'Not available'}))dl.append(el('dt',k),el('dd',v));const inv=$('gpu-inventory');inv.replaceChildren();inv.className=h.gpus.length?'':'empty';if(!h.gpus.length)inv.textContent='No NVIDIA GPU detected.';for(const gpu of h.gpus){const row=el('div',undefined,'list-row'),left=el('div');left.append(el('b',`GPU ${gpu.index} · ${gpu.name}`),el('p',`${gib(gpu.free)} free / ${gib(gpu.total)} · ${gpu.temperature??'—'} °C · ${gpu.utilization??'—'}% utilization`));row.append(left);inv.append(row)}const sel=$('gpu-select'),old=sel.value;sel.replaceChildren();for(const gpu of h.gpus)sel.append(new Option(gpu.name,gpu.index));if(!h.gpus.length)sel.append(new Option('No NVIDIA GPU','0'));if([...sel.options].some(o=>o.value===old))sel.value=old;chart(h);if(state.model&&String(sel.value)!==old){state.model=null;state.file=null;$('model-detail').hidden=true;$('plan-panel').hidden=true;}}catch(e){$('connection').textContent='Local service unavailable';$('connection-dot').classList.remove('online');$('connection-message').hidden=false;$('connection-message').textContent='Connect to the local EMBER service to inspect hardware and save experiments. Start the service with ./start.sh.';clearHardware()}finally{loadingHardware=false}}
$('refresh').addEventListener('click',async()=>{const repo=state.model?.repo;await loadHardware();if(state.hardware&&repo)await inspect(repo).catch(()=>{})});
async function loadCatalog(){try{state.catalog=await api('catalog');renderCatalog(state.catalog)}catch{renderCatalog({benchmarks:[{id:'swe',name:'SWE-bench',kind:'Agent'},{id:'swe-pro',name:'SWE-bench Pro',kind:'Agent'},{id:'terminal',name:'Terminal-Bench',kind:'Agent'},{id:'humaneval',name:'HumanEval',kind:'Direct generation'},{id:'mbpp',name:'MBPP',kind:'Direct generation'}],harnesses:['Direct generation','Codex OSS','Freehand','OpenHands','OpenCode','mini-SWE-agent','SWE-agent','Pi Agent','Aider','Terminus / Harbor','Custom adapter'].map(name=>({name}))})}}
function renderCatalog(c){for(const [id,items] of [['benchmark-catalog',c.benchmarks],['harness-catalog',c.harnesses]]){const root=$(id);root.replaceChildren();root.className='';for(const item of items){const row=el('div',undefined,'list-row'),left=el('div');left.append(el('b',item.name));if(item.kind)left.append(el('p',item.kind));row.append(left,el('span',state.catalog?((id==='benchmark-catalog'&&c.runnable_benchmarks?.includes(item.id))||(id==='harness-catalog'&&item.id==='direct')?'Served-model evaluation':'Adapter pending'):'Declared scope · offline','tag'));root.append(row)}}if(state.catalog){$('harness').replaceChildren(...c.harnesses.map(h=>new Option(h.name,h.id)));renderBenches()}}
function renderBenches(){const root=$('benchmarks');root.replaceChildren();if(!state.catalog)return;const direct=$('harness').value==='direct';for(const b of state.catalog.benchmarks.filter(b=>direct=== (b.kind==='Direct generation'))){const l=el('label'),i=el('input');i.type='checkbox';i.value=b.id;l.append(i,document.createTextNode(b.name));root.append(l)}}$('harness').addEventListener('change',renderBenches);
$('search-form').addEventListener('submit',async e=>{e.preventDefault();const q=$('query').value.trim();$('search-status').textContent='Searching registry…';$('search-results').replaceChildren();$('model-detail').hidden=true;$('plan-panel').hidden=true;try{if(q.includes('/')){await inspect(q);$('search-status').textContent='Exact repository lookup.';return}const results=await api('models/search?q='+encodeURIComponent(q));$('search-status').textContent=results.length?`${results.length} GGUF repositories. Select one to screen its exact files.`:'No matching repositories.';for(const m of results){const row=el('div',undefined,'list-row');row.append(el('b',m.id),button('Inspect',()=>inspect(m.id).catch(()=>{})));$('search-results').append(row)}}catch(err){$('search-status').textContent=err.message}});
async function inspect(repo){$('model-detail').hidden=true;$('plan-panel').hidden=true;state.file=null;state.model=null;try{const m=await api('models/info?repo='+encodeURIComponent(repo)+'&gpu='+encodeURIComponent($('gpu-select').value||0));state.model=m;$('model-name').textContent=m.repo;$('model-revision').textContent=`Revision ${m.revision} · License ${m.license||'Not declared'}`;$('model-detail').hidden=false;renderFiles()}catch(e){$('search-status').textContent=e.message;throw e}}
function renderFiles(){const root=$('files');root.replaceChildren();if(!state.model)return;const entries=state.model.files.filter(f=>!$('hide-blocked').checked||f.screen.state!=='blocked');if(!entries.length){root.append(el('p','No files pass the preliminary screen. Uncheck the filter to inspect blocked files.','empty'));return}for(const f of entries){const row=el('div',undefined,'list-row'),left=el('div');left.append(el('b',f.name),el('p',`${gib(f.size)} · ${f.screen.reasons.join('; ')}`));const ok=Boolean(state.catalog&&state.hardware&&f.screen.state==='candidate');const action=ok?button('Plan',()=>{state.file=f;$('selected-file').textContent=f.name;$('plan-panel').hidden=false;$('plan-status').textContent='';$('plan-panel').scrollIntoView({behavior:'smooth'})}):el('span','Blocked','blocked');row.append(left,action);root.append(row)}}$('hide-blocked').addEventListener('change',renderFiles);$('gpu-select').addEventListener('change',()=>{if(state.model)inspect(state.model.repo).catch(()=>{})});
$('plan-form').addEventListener('submit',async e=>{e.preventDefault();if(!state.file)return;const benchmarks=[...$('benchmarks').querySelectorAll('input:checked')].map(x=>x.value);if(!benchmarks.length){$('plan-status').textContent='Select at least one benchmark.';return}const b=e.submitter;b.disabled=true;try{await api('plans',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({repo:state.model.repo,revision:state.model.revision,filename:state.file.name,gpu:Number($('gpu-select').value||0),harness:$('harness').value,benchmarks,results_repo:$('results-repo').value.trim()})});$('plan-status').textContent='Experiment plan saved.';await loadPlans();view('experiments')}catch(err){$('plan-status').textContent=err.message}finally{b.disabled=false}});
async function loadPlans(){try{const plans=await api('plans');for(const id of ['plans','recent']){const root=$(id);root.replaceChildren();root.className=plans.length?'':'empty';if(!plans.length){root.textContent='No saved experiments.';continue}for(const p of plans.slice(0,id==='recent'?3:undefined)){const row=el('div',undefined,'list-row'),left=el('div');left.append(el('b',p.repo),el('p',`${p.filename} · ${p.harness} · ${p.benchmarks.join(', ')}`),el('p',p.created));const actions=el('div',undefined,'row-actions');actions.append(el('span','Planned','tag'));if(id==='plans'){const a=el('a','Export JSON');a.href='/api/plans/'+encodeURIComponent(p.id)+'/export';a.download='ember-plan-'+p.id+'.json';actions.append(a)}row.append(left,actions);root.append(row)}}}catch{$('plans').textContent='Connect to the local service to load saved plans.';$('recent').textContent='Experiment history unavailable.'}}
loadHardware();loadCatalog();loadPlans();setInterval(()=>{if($('pref-refresh').checked)loadHardware()},15000);

let endpointReady=false, running=false, loadingJobs=false;
const activeStates=['queued','preparing','running','cancelling'];
function updateStart(){ $('run-start').disabled=!endpointReady||running||!$('run-model').value; }
async function refreshEndpoint(){
 const select=$('run-model'),old=select.value;endpointReady=false;updateStart();
 $('endpoint-status').textContent='Checking served models and Docker…';
 try{
  const data=await api('evaluation/models');
  select.replaceChildren(...data.models.map(m=>new Option(m,m)));
  if(data.models.includes(old))select.value=old;
  endpointReady=data.docker&&data.models.length>0;
  $('endpoint-status').textContent=data.endpoint+' · '+(data.docker?'Docker ready':'Docker unavailable')+' · '+data.models.length+' model(s)';
 }catch(e){select.replaceChildren();$('endpoint-status').textContent=e.message}
 updateStart();
}
$('endpoint-refresh').addEventListener('click',refreshEndpoint);
$('run-model').addEventListener('change',updateStart);
$('run-benchmark').addEventListener('change',()=>{$('run-limit').max=$('run-benchmark').value==='humaneval'?164:500});
$('run-limit').max=164;
$('run-form').addEventListener('submit',async e=>{
 e.preventDefault();if(!endpointReady||running)return;
 $('run-start').disabled=true;$('run-status').textContent='Starting benchmark…';
 try{
  await api('evaluation/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:$('run-model').value,benchmark:$('run-benchmark').value,limit:$('run-limit').value?Number($('run-limit').value):null})});
  $('run-status').textContent='Benchmark queued. Progress appears below.';await loadJobs();
 }catch(err){$('run-status').textContent=err.message;updateStart()}
});
function duration(s){if(s===null||s===undefined)return 'Estimating…';return Math.floor(s/3600)+'h '+Math.floor(s%3600/60)+'m '+Math.floor(s%60)+'s'}
function renderJob(j,withActions){
 const row=el('div',undefined,'list-row'),left=el('div'),actions=el('div',undefined,'row-actions');
 left.append(el('b',j.model+' · '+(j.benchmark==='humaneval'?'HumanEval':'MBPP')),el('p',j.completed+' / '+j.total+' tasks · '+j.passed+' passed · '+j.failed+' failed'));
 const progress=el('progress');progress.max=j.total;progress.value=j.completed;left.append(progress);
 if(activeStates.includes(j.state))left.append(el('p','ETA: '+duration(j.eta_seconds)));
 if(j.state==='completed')left.append(el('p',(j.passed/j.total*100).toFixed(2)+'% pass@1 · '+(j.full_dataset?'Full split':'Subset only')+' · '+j.protocol));
 if(j.error)left.append(el('p',j.error));
 actions.append(el('span',j.state,'tag'));
 if(withActions){
  if(activeStates.includes(j.state)&&j.state!=='cancelling')actions.append(button('Cancel',async()=>{try{await api('evaluation/jobs/'+j.id+'/cancel',{method:'POST'});await loadJobs()}catch(e){$('run-status').textContent=e.message}}));
  const a=el('a','Export JSON');a.href='/api/evaluation/jobs/'+j.id+'/export';a.download='ember-result-'+j.id+'.json';actions.append(a);
 }
 row.append(left,actions);return row;
}
async function loadJobs(){
 if(loadingJobs)return;loadingJobs=true;
 try{
  const jobs=await api('evaluation/jobs'),active=jobs.find(j=>activeStates.includes(j.state));
  running=Boolean(active);updateStart();
  const current=$('active-run');current.replaceChildren();current.className=active?'':'empty';
  $('active-state').textContent=active?active.state:'Idle';
  if(active)current.append(renderJob(active,false));else current.textContent='No active benchmark run.';
  for(const [id,items,empty] of [['job-list',jobs,'No runs yet.'],['run-results',jobs.filter(j=>j.state==='completed'),'No completed benchmark results.']]){
   const root=$(id);root.replaceChildren();root.className=items.length?'':'empty';
   if(!items.length)root.textContent=empty;else for(const j of items)root.append(renderJob(j,true));
  }
 }catch(e){running=true;updateStart();$('job-list').textContent='Run status unavailable: '+e.message;$('active-run').textContent='Run status unavailable.';$('run-results').textContent='Results unavailable.';$('active-state').textContent='Unknown'}
 finally{loadingJobs=false}
}
loadJobs();setInterval(loadJobs,3000);
