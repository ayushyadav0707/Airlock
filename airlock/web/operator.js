'use strict';
const $=id=>document.getElementById(id);
let token='',epoch=0,options=null,packet=null,sampling=null,layer2=null,layer2Pending=null;
const obsoleteRequest=Symbol('operator session changed');
const random=()=>Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('');
const print=(id,value)=>{$(id).textContent=JSON.stringify(value,null,2);};
function message(value){$('operator-message').textContent=value;}
function clear(){epoch++;token='';options=null;packet=null;sampling=null;layer2=null;layer2Pending=null;$('operator-token').value='';$('operator-workspace').hidden=true;for(const id of ['stats-summary','stats-json','sampling-summary','sampling-json','failure-summary','failure-json','replay-summary','replay-json','layer2-summary','layer2-json','marker-status'])$(id).textContent='';$('stats-cards').replaceChildren();$('sampling-svg').replaceChildren();$('marker-start').disabled=true;$('layer2-id').value='';$('run-replay').disabled=true;$('record-view').disabled=true;$('run-rescan').disabled=true;}
async function call(path,body,key){
 if(!token)throw new Error('Start an operator session first.');
 const version=epoch,headers={Authorization:'Bearer '+token};
 if(body!==undefined)headers['Content-Type']='application/json';
 if(key)headers['Idempotency-Key']=key;
 let response,data;
 try{
  response=await fetch(path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:JSON.stringify(body),credentials:'omit',cache:'no-store'});
  data=await response.json();
 }catch(error){
  if(version!==epoch)throw obsoleteRequest;
  if(response?.ok!==false)throw error;
 }
 if(version!==epoch)throw obsoleteRequest;
 if(!response.ok){
  const error=new Error(data?.detail||'Request failed');
  error.status=response.status;
  if([401,403].includes(response.status))clear();
  throw error;
 }
 return data;
}
async function safe(action){try{await action();}catch(error){if(error!==obsoleteRequest)message(error.message);}}
function value(id){const number=Number($(id).value);if(!Number.isFinite(number))throw new Error('Enter finite numeric values.');return number;}
function card(label,amount,detail){const div=document.createElement('div'),title=document.createElement('p'),number=document.createElement('strong'),note=document.createElement('span');div.className='metric';title.textContent=label;number.textContent=amount;note.textContent=detail;div.append(title,number,note);$('stats-cards').append(div);}
function rate(value){return value.value===null?'Not available':(value.value*100).toFixed(1)+'%';}
function milliseconds(value){return value===null?'Not available':value.toFixed(1)+' ms';}
async function stats(){const version=epoch,data=await call('/v1/stats');if(version!==epoch)return;print('stats-json',data);$('stats-summary').textContent=data.submissions+' submissions recorded. '+(data.simulation?'Mock workflow activity only.':'Experimental local workflow activity; not model validation.');$('stats-cards').replaceChildren();card('Submitted items',String(data.submissions),'All submissions in this local store');card('Currently held',rate(data.hold_rate),data.hold_rate.numerator+' / '+data.hold_rate.denominator+' submitted items');card('Appeal rate',rate(data.appeal_rate),data.appeal_rate.numerator+' / '+data.appeal_rate.denominator+' ever rejected items');card('Appeals overturned',rate(data.reviewer_overturn_rate),data.reviewer_overturn_rate.numerator+' / '+data.reviewer_overturn_rate.denominator+' completed appeals');const latency=data.latency.submission_to_first_automatic_decision;card('Scan turnaround p50',milliseconds(latency.p50_ms),latency.valid_records+' valid observed records');card('Scan turnaround p95',milliseconds(latency.p95_ms),latency.excluded_invalid_records+' invalid timestamp records excluded');}
async function session(credential){clear();token=credential;const version=epoch;try{const currentOptions=await call('/v1/operator/options');if(version!==epoch)return;options=currentOptions;for(const [id,key]of [['sample-frames','frame_count'],['sample-source-fps','source_fps'],['sample-fps','sample_fps'],['sample-cap','sample_cap'],['sample-marker','marker_frames']])$(id).value=options.sampling[key];for(const button of document.querySelectorAll('.mock-action'))button.disabled=!options.mock_controls_available;$('run-replay').disabled=true;$('record-view').disabled=true;$('run-rescan').disabled=true;$('operator-workspace').hidden=false;await stats();if(version===epoch)message(options.mock_controls_available?'Operator session ready.':'Statistics ready. Mock demonstrations are disabled in real-detector mode.');}catch(error){if(version===epoch)clear();throw error;}}
$('operator-login').addEventListener('click',()=>safe(()=>session($('operator-token').value)));
$('operator-logout').addEventListener('click',()=>{clear();message('Operator session cleared.');});
$('refresh-stats').addEventListener('click',()=>safe(stats));
if(new URLSearchParams(location.search).get('demo')==='1'){$('operator-demo-login').hidden=false;$('operator-credential-label').hidden=true;$('operator-login').hidden=true;$('operator-demo-login').addEventListener('click',()=>safe(async()=>{const version=epoch,response=await fetch('/demo/session/operator',{headers:{'X-Airlock-Demo':'1'},credentials:'omit',cache:'no-store'});if(!response.ok)throw new Error('Demo operator bootstrap unavailable.');const data=await response.json();if(version!==epoch)return;await session(data.token);}));}
function draw(){if(!sampling)return;const svg=$('sampling-svg');svg.replaceChildren();const width=800,max=sampling.frame_count-1,start=Number($('marker-start').value);const rectangle=(x,y,w,h,color)=>{const node=document.createElementNS('http://www.w3.org/2000/svg','rect');for(const [k,v]of Object.entries({x,y,width:w,height:h,fill:color}))node.setAttribute(k,String(v));svg.append(node);};rectangle(start/max*width,8,Math.max(2,sampling.marker_frames/max*width),54,'#d8a94b');for(const frame of sampling.sample_indices)rectangle(frame/max*(width-2),16,2,38,'#225a48');const detected=sampling.sample_indices.some(frame=>frame>=start&&frame<start+sampling.marker_frames);$('marker-status').textContent='Marker starts at frame '+start+': '+(detected?'at least one sampled frame intersects it.':'this marker position is missed.');}
$('marker-start').addEventListener('input',draw);
$('run-sampling').addEventListener('click',()=>safe(async()=>{const version=epoch,data=await call('/v1/operator/sampling',{frame_count:value('sample-frames'),source_fps:value('sample-source-fps'),sample_fps:value('sample-fps'),sample_cap:value('sample-cap'),marker_frames:value('sample-marker')});if(version!==epoch)return;sampling=data;print('sampling-json',data);$('sampling-summary').textContent=data.sample_count+' sampled frames; '+data.missed_positions+' / '+data.marker_start_positions+' marker positions missed ('+(100*data.finite_grid_miss_fraction).toFixed(2)+'%). '+(data.frame_cap_applied?'The frame cap changes the plan; no uncapped reference is applied.':'Finite-grid enumeration; the continuous reference has different boundary assumptions.');$('marker-start').max=data.frame_count-data.marker_frames;$('marker-start').value=0;$('marker-start').disabled=false;draw();}));
$('run-failure').addEventListener('click',()=>safe(async()=>{const version=epoch,button=$('run-failure');button.disabled=true;try{$('failure-summary').textContent='Running an isolated fixture exercise…';const data=await call('/v1/operator/failure-demo',{case:$('failure-case').value});if(version!==epoch)return;print('failure-json',data);$('failure-summary').textContent=data.case+': '+data.state+', public media HTTP '+data.public_media_status+'. Temporary fixture store removed. '+(data.lease_clock_advance_simulated?'Lease expiry was simulated.':'');}finally{if(version===epoch)button.disabled=!options?.mock_controls_available;}}));
$('load-replay').addEventListener('click',()=>safe(async()=>{const version=epoch,data=await call('/v1/operator/replay-fixture');if(version!==epoch)return;packet=data;$('replay-approve').value=data.original_policy.approve_max;$('replay-reject').value=data.original_policy.reject_min;$('run-replay').disabled=!options?.mock_controls_available;$('replay-summary').textContent='Bundled harmless development packet loaded. No real labels or policy changes.';}));
$('run-replay').addEventListener('click',()=>safe(async()=>{if(!packet)throw new Error('Load the fixture replay packet first.');const version=epoch,data=await call('/v1/policy/replay',{packet,proposed_policy:{policy_version:$('replay-version').value,approve_max:value('replay-approve'),reject_min:value('replay-reject'),required_features:['mock_violation_signal']}});if(version!==epoch)return;print('replay-json',data);$('replay-summary').textContent=data.rescoring_required?'Rescoring is required; proposed decisions were not guessed.':(data.original_reproduction.passed?'Original decisions reproduced. ':'Original mismatches require attention. ')+data.changed_decisions.length+' proposed decisions would change. Active policy and posts are unchanged.';}));
async function loadLayer2(){const id=$('layer2-id').value.trim();if(!id)throw new Error('Enter a published fixture submission ID.');if(layer2Pending&&layer2Pending.id!==id)throw new Error('Retry the pending action on its original submission first.');const version=epoch,data=await call('/v1/operator/layer2/'+encodeURIComponent(id));if(version!==epoch)return;layer2=data;print('layer2-json',data);$('layer2-summary').textContent=data.state+'; '+data.recorded_demo_view_events+' synthetic view events. '+(layer2Pending?'An action result is unknown; retry that same action.':'');const available=options?.mock_controls_available&&data.state==='PUBLISHED';$('record-view').disabled=!available&&!layer2Pending;$('run-rescan').disabled=!available&&!layer2Pending;}
$('load-layer2').addEventListener('click',()=>safe(loadLayer2));
async function layerAction(kind){
 const id=$('layer2-id').value.trim();
 if(!layer2||layer2.id!==id)throw new Error('Load this fixture history first.');
 if(layer2Pending&&(layer2Pending.kind!==kind||layer2Pending.id!==id))throw new Error('Retry the pending '+layer2Pending.kind+' action on its original submission first.');
 if(!layer2Pending)layer2Pending={id,kind,key:random(),body:{published_decision_id:layer2.published_decision_id,revision:layer2.revision,...(kind==='rescan'?{scenario:$('layer2-scenario').value}:{})}};
 const command=layer2Pending,version=epoch;
 if(command.inFlight)return;
 command.inFlight=true;
 try{
  await call('/v1/operator/'+(kind==='view'?'views':'rescan')+'/'+encodeURIComponent(command.id),command.body,command.key);
 }catch(error){
  if(version===epoch){
   if(error.status>=400&&error.status<500&&error.status!==408)layer2Pending=null;
   else $('layer2-summary').textContent='Action result unknown. Retry the same '+kind+' action before another action.';
  }
  throw error;
 }finally{
  command.inFlight=false;
 }
 if(version!==epoch)return;
 layer2Pending=null;
 layer2=null;
 $('record-view').disabled=true;
 $('run-rescan').disabled=true;
 $('layer2-summary').textContent='Action committed. Reload fixture history if refresh fails.';
 await loadLayer2();
 await stats();
}
$('record-view').addEventListener('click',()=>safe(()=>layerAction('view')));$('run-rescan').addEventListener('click',()=>safe(()=>layerAction('rescan')));
window.addEventListener('pagehide',clear);
