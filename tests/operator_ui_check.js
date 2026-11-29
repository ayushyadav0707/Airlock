// Operator DOM/transport checks only; not real browser or model evaluation.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element{
 constructor(){this.value='';this.textContent='';this.children=[];this.listeners={};this.attributes={};this.disabled=false;this.hidden=false;}
 addEventListener(name,handler){this.listeners[name]=handler;}
 append(...nodes){this.children.push(...nodes);}
 replaceChildren(...nodes){this.children=[...nodes];}
 setAttribute(name,value){this.attributes[name]=value;}
}
const elements={},el=id=>elements[id]??=new Element(),events={},requests=[];
const actions=['run-sampling','run-failure','load-replay','run-replay','load-layer2','record-view','run-rescan'];
const defaults={frame_count:20,source_fps:10,sample_fps:1,sample_cap:20,marker_frames:1};
const rate={numerator:0,denominator:0,value:null};
const stats={submissions:0,simulation:true,hold_rate:rate,appeal_rate:rate,reviewer_overturn_rate:rate,latency:{submission_to_first_automatic_decision:{p50_ms:null,p95_ms:null,valid_records:0,excluded_invalid_records:0}}};
const fixture={original_policy:{policy_version:'mock-original',approve_max:.25,reject_min:.75},kind:'mock_fixture_replay',records:[]};
let mock=true,rescore=false,viewLost=true,viewEvents=0,layerState='PUBLISHED',revision=2,bootstrapResolve=null,deferBootstrap=false;
let nextView=null,failLayer2History=false;
const deferredOptions=new Map();
function deferred(){let resolve;const promise=new Promise(done=>{resolve=done;});return {promise,resolve};}
const usedViews=new Map(),json=data=>({ok:true,status:200,json:async()=>data});
const context={Uint8Array,Array,Error,Number,Math,JSON,Object,String,URLSearchParams,
 crypto:{getRandomValues:bytes=>{bytes.fill(requests.length+1);return bytes;}},
 location:{search:'?demo=1'},
 document:{getElementById:el,querySelectorAll:()=>actions.map(el),createElement:()=>new Element(),createElementNS:()=>new Element()},
 window:{addEventListener:(name,handler)=>{events[name]=handler;}},
 fetch:async(path,options)=>{
  requests.push({path,options});
  if(path==='/demo/session/operator')return deferBootstrap?new Promise(resolve=>{bootstrapResolve=resolve;}):json({token:'demo-operator-test'});
  if(path==='/v1/operator/options')return deferredOptions.get(options.headers.Authorization)?.promise??json({sampling:defaults,limits:{},mock_controls_available:mock});
  if(path==='/v1/stats')return json(stats);
  if(path==='/v1/operator/sampling')return json({...defaults,sample_indices:[0,10,19],sample_count:3,missed_positions:17,marker_start_positions:20,finite_grid_miss_fraction:.85,frame_cap_applied:false});
  if(path==='/v1/operator/failure-demo')return json({case:'error',state:'HELD',public_media_status:404,lease_clock_advance_simulated:false});
  if(path==='/v1/operator/replay-fixture')return json(fixture);
  if(path==='/v1/policy/replay')return json(rescore?{rescoring_required:true,changed_decisions:null}:{rescoring_required:false,original_reproduction:{passed:true},changed_decisions:[{item_id:'mock'}]});
  if(path==='/v1/operator/layer2/fixture-id'){
   if(failLayer2History){failLayer2History=false;throw new Error('history refresh failed');}
   return json({id:'fixture-id',state:layerState,revision,published_decision_id:'d'.repeat(32),recorded_demo_view_events:viewEvents,decisions:[]});
  }
  if(path==='/v1/operator/views/fixture-id'){
   const key=options.headers['Idempotency-Key'];
   if(!usedViews.has(key)){usedViews.set(key,true);viewEvents++;}
   if(viewLost){viewLost=false;throw new Error('lost view response');}
   if(nextView){const pending=nextView;nextView=null;return pending.promise;}
   return json({recorded_demo_view_events:viewEvents});
  }
  if(path==='/v1/operator/rescan/fixture-id'){layerState='REMOVED';revision++;return json({action:'REMOVE'});}
  throw new Error('Unexpected request '+path);
 }
};
Object.defineProperty(context,'localStorage',{get(){throw new Error('Persistent credential storage used');}});
Object.defineProperty(context,'sessionStorage',{get(){throw new Error('Persistent credential storage used');}});
vm.createContext(context);vm.runInContext(fs.readFileSync('airlock/web/operator.js','utf8'),context);
(async()=>{
 el('operator-token').value='operator-test';await el('operator-login').listeners.click();
 assert.equal(el('operator-token').value,'');assert.equal(el('operator-workspace').hidden,false);assert.match(el('stats-summary').textContent,/0 submissions/);
 assert.equal(el('stats-cards').children.length,6);assert.equal(el('sample-frames').value,20);
 await el('run-sampling').listeners.click();assert.match(el('sampling-summary').textContent,/17 \/ 20/);assert.equal(el('sampling-svg').children.length,4);
 el('marker-start').value=1;el('marker-start').listeners.input();assert.match(el('marker-status').textContent,/missed/);
 el('failure-case').value='error';await el('run-failure').listeners.click();assert.match(el('failure-summary').textContent,/HELD.*404/);
 await el('load-replay').listeners.click();el('replay-version').value='mock-proposal';
 await el('run-replay').listeners.click();assert.match(el('replay-summary').textContent,/1 proposed decisions/);
 let replayRequest=requests.find(r=>r.path==='/v1/policy/replay');let replayBody=JSON.parse(replayRequest.options.body);
 assert.deepEqual(replayBody.proposed_policy.required_features,['mock_violation_signal']);assert.equal(replayBody.packet.kind,'mock_fixture_replay');
 rescore=true;await el('run-replay').listeners.click();assert.match(el('replay-summary').textContent,/Rescoring is required/);
 el('layer2-id').value='fixture-id';await el('load-layer2').listeners.click();assert.equal(el('record-view').disabled,false);
 await el('record-view').listeners.click();assert.match(el('layer2-summary').textContent,/result unknown/);
 const before=requests.length;await el('run-rescan').listeners.click();assert.equal(requests.length,before);assert.match(el('operator-message').textContent,/pending view/);
 el('layer2-id').value='different';await el('load-layer2').listeners.click();assert.equal(requests.length,before);el('layer2-id').value='fixture-id';
 await el('record-view').listeners.click();const views=requests.filter(r=>r.path==='/v1/operator/views/fixture-id');
 assert.equal(views.length,2);assert.equal(views[0].options.headers['Idempotency-Key'],views[1].options.headers['Idempotency-Key']);assert.equal(views[0].options.body,views[1].options.body);assert.equal(viewEvents,1);
 const inFlightView=deferred();nextView=inFlightView;
 const savingView=el('record-view').listeners.click();
 await el('record-view').listeners.click();
 assert.equal(requests.filter(r=>r.path==='/v1/operator/views/fixture-id').length,3);
 inFlightView.resolve(json({recorded_demo_view_events:2}));
 await savingView;
 assert.equal(viewEvents,2);
 failLayer2History=true;
 await el('record-view').listeners.click();
 assert.equal(viewEvents,3);
 assert.match(el('layer2-summary').textContent,/^Action committed/);
 assert.equal(el('record-view').disabled,true);
 assert.equal(vm.runInContext('layer2Pending',context),null);
 await el('load-layer2').listeners.click();
 assert.equal(el('record-view').disabled,false);
 el('layer2-scenario').value='reject';await el('run-rescan').listeners.click();assert.match(el('layer2-summary').textContent,/REMOVED/);assert.equal(el('record-view').disabled,true);
 const scan=JSON.parse(requests.find(r=>r.path.includes('/rescan/')).options.body);assert.equal(scan.revision,2);assert.equal(scan.published_decision_id,'d'.repeat(32));
 assert.ok(requests.filter(r=>r.path.startsWith('/v1/')).every(r=>r.options.credentials==='omit'&&r.options.cache==='no-store'&&r.options.headers.Authorization==='Bearer operator-test'));
 el('operator-logout').listeners.click();assert.equal(vm.runInContext('token',context),'');assert.equal(el('operator-workspace').hidden,true);assert.equal(el('stats-json').textContent,'');assert.equal(vm.runInContext('packet',context),null);
 deferBootstrap=true;const boot=el('operator-demo-login').listeners.click();await Promise.resolve();el('operator-logout').listeners.click();bootstrapResolve(json({token:'late-token'}));await boot;assert.equal(vm.runInContext('token',context),'');
 const olderFailure=deferred(),olderSuccess=deferred();
 deferredOptions.set('Bearer old-failure',olderFailure);
 deferredOptions.set('Bearer old-success',olderSuccess);
 el('operator-token').value='old-failure';const failedLogin=el('operator-login').listeners.click();
 el('operator-token').value='old-success';const slowLogin=el('operator-login').listeners.click();
 mock=false;el('operator-token').value='operator-test';await el('operator-login').listeners.click();assert.ok(actions.every(id=>el(id).disabled));
 olderSuccess.resolve(json({sampling:{...defaults,frame_count:999},limits:{},mock_controls_available:true}));
 await slowLogin;
 olderFailure.resolve({ok:false,status:403,json:async()=>({detail:'STALE_TOKEN_DENIED'})});
 await failedLogin;
 assert.equal(vm.runInContext('token',context),'operator-test');
 assert.equal(vm.runInContext('options.mock_controls_available',context),false);
 assert.notEqual(el('sample-frames').value,999);
 assert.equal(el('operator-workspace').hidden,false);
 assert.doesNotMatch(el('operator-message').textContent,/STALE_TOKEN_DENIED/);
 events.pagehide();assert.equal(vm.runInContext('token',context),'');assert.equal(el('stats-json').textContent,'');
 console.log(JSON.stringify({operator_client:'PASS',aggregate_display:true,sampling_interaction:true,replay_rescore_not_guessed:true,layer2_lost_response_same_key_body:true,conflicting_action_blocked:true,memory_clear:true,late_bootstrap_after_logout_ignored:true,real_mode_controls_disabled:true,actual_browser_run:false}));
})().catch(error=>{console.error(error);process.exit(1);});
