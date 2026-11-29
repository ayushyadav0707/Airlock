// Transport/DOM logic checks; not native browser acceptance or a real clock.
'use strict';
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
class Element {
  constructor() {this.value='';this.textContent='';this.hidden=false;this.disabled=false;this.checked=false;this.listeners={};this.children=[];this.classList={toggle:()=>{}};}
  addEventListener(kind,fn) {this.listeners[kind]=fn;}
  append(child) {this.children.push(child);}
  replaceChildren() {this.children=[];}
  removeAttribute(key) {delete this[key];}
  click() {downloads.push({href:this.href,name:this.download});}
}
const elements={}, el=id=>elements[id]??=new Element(), events={}, requests=[], urls=[], revoked=[], downloads=[];
const ruleBoxes=['1','2','3','4','5','E1','E2','E3','E4'].map(x=>Object.assign(new Element(),{value:x}));
el('decision').options=['','ALLOW','VIOLATION','ambiguous','skip','unresolved'].map(x=>Object.assign(new Element(),{value:x}));
const state={mode:'fixture_practice_only',phase:'ready',item_id:null,item_ids:['item-001','item-002'],completed:0,total:2,can_start:true,can_seal:false,study_authorized:false,server_time:'2000-01-01T00:00:00+00:00',pass2_ready_at:null,invalid_current:false};
const response=(data,status=200)=>({ok:status<400,status,json:async()=>structuredClone(data),blob:async()=>new Blob([JSON.stringify(data)])});
const mutations=new Map();let counter=0,lostRecord=true,rejectRecord=false,sessionExpired=false,paused=null;
function pauseBody(path, format) {
  let reportRead, release;
  const reading = new Promise(resolve => {reportRead = resolve;});
  const value = new Promise(resolve => {release = resolve;});
  paused = {path,format,read:() => {reportRead();return value;}};
  return {reading,release};
}
const context={Blob,Error,JSON,Uint8Array,Array,structuredClone,
  crypto:{randomUUID:()=> (++counter).toString(16).padStart(32,'0')},
  URL:{createObjectURL:blob=>{const value='blob:practice-'+urls.length;urls.push({value,blob});return value;},revokeObjectURL:value=>revoked.push(value)},
  document:{getElementById:el,createElement:()=>new Element(),querySelectorAll:selector=>selector.endsWith(':checked')?ruleBoxes.filter(x=>x.checked):ruleBoxes},
  window:{addEventListener:(kind,fn)=>events[kind]=fn},
  fetch:async(path,options)=>{
    requests.push({path,options});
    assert.equal(options.cache,'no-store');assert.equal(options.credentials,'same-origin');
    if (paused?.path === path) {const body = paused;paused = null;return {...response({}), [body.format]:body.read};}
    if(path==='/session') {assert.equal(options.headers['X-Label-Bootstrap'],'1');return response({csrf:'memory-csrf'});}
    if(path==='/logout') return response({logged_out:true});
    assert.equal(options.headers['X-Label-CSRF'],'memory-csrf');
    if(sessionExpired) return response({detail:'SESSION_REQUIRED'},403);
    if(path==='/api/state') return response(state);
    if(path==='/api/instructions') return response({policy:'<policy> literal text',guide:'guide'});
    if(path==='/api/export') return response({practice:true});
    const match=path.match(/^\/api\/action\/(\w+)$/);assert.ok(match,path);
    const kind=match[1],body=JSON.parse(options.body);
    assert.equal(options.method,'POST');assert.match(body.command_id,/^[0-9a-f]{32}$/);
    if(kind==='preview'||kind==='reveal') {assert.equal(body.payload.item_id,state.item_id);return response({image:kind});}
    if(mutations.has(body.command_id)) return response(mutations.get(body.command_id));
    if(kind==='start') Object.assign(state,{phase:'pass1',item_id:'item-001',can_start:false});
    if(kind==='record') {
      if(rejectRecord) {rejectRecord=false;return response({detail:'INVALID_SCORE_FREE_RECORD'},422);}
      if(state.completed===0) Object.assign(state,{item_id:'item-002',completed:1});
      else Object.assign(state,{phase:'waiting',item_id:null,completed:2,can_start:false,pass2_ready_at:'2000-01-15T00:00:00+00:00'});
    }
    if(kind==='seal') Object.assign(state,{phase:'complete',item_id:null,can_seal:false});
    if(kind==='adjudicate') Object.assign(state,{item_id:null,completed:2,can_seal:true});
    mutations.set(body.command_id,structuredClone(state));
    if(kind==='record'&&lostRecord) {lostRecord=false;throw new Error('lost response after commit');}
    return response(state);
  }
};
vm.createContext(context);vm.runInContext(fs.readFileSync('airlock/web/label.js','utf8'),context);
const click=id=>el(id).listeners.click();
(async()=>{
  await click('connect');assert.equal(el('work').hidden,true);assert.equal(el('start').hidden,false);
  await click('start');assert.equal(el('work').hidden,false);assert.equal(el('prior').hidden,true);
  assert.equal(requests.filter(x=>x.path.endsWith('/reveal')).length,0);
  assert.equal(requests.filter(x=>x.path.endsWith('/preview')).length,1);
  await click('save');assert.match(el('status').textContent,/Choose a decision/);
  await click('reveal');el('viewed').checked=true;el('decision').value='ALLOW';ruleBoxes[3].checked=true;
  await click('save');assert.match(el('status').textContent,/lost response/);
  const failed=requests.filter(x=>x.path.endsWith('/record'))[0];
  el('decision').value='VIOLATION';await click('save');assert.equal(requests.filter(x=>x.path.endsWith('/record')).length,1);
  el('decision').value='ALLOW';await click('save');
  const retry=requests.filter(x=>x.path.endsWith('/record'))[1];assert.equal(failed.options.body,retry.options.body);
  assert.equal(el('item').textContent,'item-002');assert.equal(el('viewed').checked,false);assert.equal(el('decision').value,'');assert.equal(ruleBoxes[3].checked,false);
  // A definitive 422 releases the retry identity and allows a corrected decision.
  await click('reveal');el('viewed').checked=true;el('decision').value='ambiguous';rejectRecord=true;
  await click('save');assert.match(el('status').textContent,/INVALID_SCORE_FREE_RECORD/);
  const rejected=JSON.parse(requests.filter(x=>x.path.endsWith('/record')).at(-1).options.body);
  el('decision').value='skip';await click('save');
  const corrected=JSON.parse(requests.filter(x=>x.path.endsWith('/record')).at(-1).options.body);
  assert.notEqual(corrected.command_id,rejected.command_id);assert.equal(corrected.payload.skipped,true);assert.equal(corrected.payload.label,null);assert.equal(corrected.payload.viewing_complete,false);
  assert.equal(el('start').hidden,true);assert.equal(el('work').hidden,true);assert.match(el('status').textContent,/Second pass unlocks/);assert.equal(el('export').hidden,true);
  // Mock only: test adjudication rendering, never advance the production clock.
  Object.assign(state,{phase:'adjudication',item_id:'item-001',completed:1,can_seal:false,human_passes:[{label:'ALLOW'},{label:null,ambiguous:true}]});
  await click('refresh');assert.equal(el('prior').hidden,false);assert.match(el('prior').textContent,/adjudication only.*ALLOW \/ ambiguous/);
  el('decision').value='unresolved';await click('save');assert.equal(el('seal').hidden,false);
  await click('seal');assert.equal(el('export').hidden,false);
  await click('export');assert.equal(downloads[0].name,'airlock-fixture-practice-export.json');
  await click('instructions');assert.match(el('instruction-text').textContent,/<policy> literal text/);
  await click('logout');assert.equal(el('prior').textContent,'');assert.equal(el('instruction-text').textContent,'');assert.equal(el('preview').src,undefined);assert.equal(el('refresh').disabled,true);
  await click('connect');events.pagehide();assert.equal(el('prior').textContent,'');assert.equal(el('decision').value,'');assert.equal(el('work').hidden,true);assert.equal(el('refresh').disabled,true);
  const bootstrap = pauseBody('/session', 'json');
  const connecting = click('connect');
  await bootstrap.reading;
  events.pagehide();
  const stateRequestCount = requests.filter(x => x.path === '/api/state').length;
  bootstrap.release({csrf:'late-csrf'});
  await connecting;
  assert.equal(requests.filter(x => x.path === '/api/state').length, stateRequestCount);
  assert.equal(el('refresh').disabled, true);
  await click('connect');
  const lateExport = pauseBody('/api/export', 'blob');
  const exporting = click('export');
  await lateExport.reading;
  events.pagehide();
  lateExport.release(new Blob(['late export']));
  await exporting;
  assert.equal(downloads.length, 1);
  Object.assign(state,{phase:'adjudication',item_id:'item-002',can_seal:false,human_passes:[{label:'ALLOW'},{label:'VIOLATION'}]});
  await click('connect');
  assert.equal(el('prior').hidden, false);
  const lateReveal = pauseBody('/api/action/reveal', 'blob');
  const revealing = click('reveal');
  await lateReveal.reading;
  events.pagehide();
  lateReveal.release(new Blob(['late reveal']));
  await revealing;
  assert.equal(el('preview').src, undefined);
  await click('connect');
  sessionExpired = true;
  await click('refresh');
  assert.equal(el('refresh').disabled, true);
  assert.equal(el('prior').textContent, '');
  assert.equal(el('preview').src, undefined);
  assert.match(el('status').textContent, /SESSION_REQUIRED/);
  assert.ok(revoked.length>0);assert.ok(requests.every(x=>!x.path.includes('/v1/')&&!x.path.includes('detector')));
  console.log(JSON.stringify({label_client:'PASS',preview_before_reveal:true,lost_response_same_command:true,definitive_error_correction:true,skip_retained:true,waiting_state:true,adjudication_only_prior_labels:true,final_export:true,session_and_pagehide_clear:true,actual_browser_run:false}));
})().catch(error=>{console.error(error);process.exitCode=1;});
