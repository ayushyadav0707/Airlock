// Execute the shipped client in a DOM/transport harness; this is not a browser run.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class Element{constructor(){this.value='';this.hidden=false;this.children=[];this.listeners={};}addEventListener(type,fn){this.listeners[type]=fn;}append(child){this.children.push(child);}replaceChildren(){this.children=[];}removeAttribute(key){delete this[key];}setAttribute(key,value){this[key]=value;} }
const elements={};const el=id=>elements[id]??=(new Element());
const requests=[];let loseClaim=true,loseDecision=true,failInspection=false;
const json=data=>({ok:true,status:200,json:async()=>data});
const task={id:'task',generation:1,expires_at:Date.now()/1000+300,base_decision_id:'base',revision:1};
const context={console,Uint8Array,Date,Math,JSON,Error,Array,encodeURIComponent,
 crypto:{getRandomValues:array=>{array.fill(requests.length+1);return array;}},
 document:{getElementById:el,querySelectorAll:()=>[],createElement:()=>new Element(),createElementNS:()=>new Element()},
 window:{addEventListener(){}},setInterval:()=>1,clearInterval(){},
 URL:{createObjectURL:()=> 'blob:fixture',revokeObjectURL(){}},
 fetch:async(path,options)=>{requests.push({path,options});
 if(path.startsWith('/v1/review/queue'))return json({items:[{id:'task',generation:0,reason:'MOCK_UNCERTAIN'}],next_cursor:null});
 if(path.endsWith('/claim')){if(loseClaim){loseClaim=false;throw new Error('response lost');}return json(task);}
 if(path.endsWith('/inspection'))return failInspection?{ok:false,status:503,json:async()=>({detail:'STORAGE_INTEGRITY_ERROR'})}:json({...task,history:[{source:'automatic',target:'HELD'}],simulation:true,note_limit:1024});
 if(path.includes('/preview/'))return {ok:true,status:200,blob:async()=>({})};
 if(path.endsWith('/decision')){if(loseDecision){loseDecision=false;throw new Error('response lost');}return json({state:'APPROVED',decision_id:'human'});}
 if(path.endsWith('/release'))return json({state:'HELD',released:true});
 throw new Error('Unexpected request');
 }};
vm.createContext(context);vm.runInContext(fs.readFileSync('airlock/web/review.js','utf8'),context);
const evaluate=code=>vm.runInContext(code,context);
(async()=>{
 assert.equal(requests.length,0,'No automatic credential or media requests');
 el('credential').value='synthetic-test-credential';await el('login').listeners.click();
 assert.equal(el('credential').value,'');assert.equal(evaluate('token'),'synthetic-test-credential');
 await evaluate('safe(()=>claim({id:"task",generation:0}))');
 assert.match(el('message').textContent,/Retry/);
 const originalClaim=requests.find(r=>r.path.endsWith('/claim'));
 await el('refresh').listeners.click();
 const claims=requests.filter(r=>r.path.endsWith('/claim'));
 assert.equal(claims.length,2);assert.equal(claims[0].options.headers['Idempotency-Key'],claims[1].options.headers['Idempotency-Key']);
 assert.equal(claims[0].options.headers['X-Airlock-Review-Claim'],claims[1].options.headers['X-Airlock-Review-Claim']);
 assert.equal(el('inspection').hidden,false);assert(!requests.some(r=>r.path.endsWith('/reveal')),'Reveal must require explicit click');
 el('note').value='<script>not markup</script>';await el('approve').listeners.click();
 const attempts=requests.filter(r=>r.path.endsWith('/decision'));assert.equal(attempts.length,1);
 await el('reject').listeners.click();assert.match(el('message').textContent,/APPROVE result is unknown/);
 assert.equal(requests.filter(r=>r.path.endsWith('/decision')).length,1,'Different action must not replace an uncertain approval');
 await el('approve').listeners.click();const decisions=requests.filter(r=>r.path.endsWith('/decision'));
 assert.equal(decisions.length,2);assert.equal(decisions[0].options.body,decisions[1].options.body);assert.equal(decisions[0].options.headers['Idempotency-Key'],decisions[1].options.headers['Idempotency-Key']);
 assert.equal(el('inspection').hidden,true);assert.equal(evaluate('capability'),'');
 failInspection=true;
 await evaluate('safe(()=>claim({id:"task",generation:0}))');
 assert.match(el('message').textContent,/STORAGE_INTEGRITY_ERROR/);
 assert.equal(el('inspection').hidden,true);
 assert.equal(el('release').hidden,false);
 assert.match(el('expires').textContent,/Claim expires in/);
 await el('release').listeners.click();
 assert.match(requests.at(-1).path,/\/release$/);
 assert.equal(el('release').hidden,true);
 assert.equal(evaluate('capability'),'');
 failInspection=false;
 // Render video metadata and verify that selecting another frame requests blur,
 // while reveal explicitly names that selected frame.
 evaluate('task={id:"task",generation:1,revision:1,base_decision_id:"base",evidence:{duration:2,source_fps:2,sampling_fps:1,extended:false,sample_indices:[0,2,3],frames:[{id:"0",time:0,processed:true,score:.5},{id:"1",time:1,processed:true,score:.5},{id:"2",time:1.5,processed:true,score:.5}],unsampled_intervals:[{start:.5,end:1}]}};buildTimeline()');
 assert.equal(el('timeline').hidden,false);assert.equal(el('coverage').children.length,4);
 assert.equal(el('frame-buttons').children.length,4);
 await el('frame-buttons').children[1].listeners.click();
 assert(requests.at(-1).path.endsWith('/preview/1'));
 context.fetch=async(path,options)=>{requests.push({path,options});return {ok:true,status:200,blob:async()=>({})};};
 await el('reveal').listeners.click();assert.equal(JSON.parse(requests.at(-1).options.body).frame_id,'1');
 // A definite validation failure must allow correcting the note, unlike a lost response.
 evaluate('task={id:"task",generation:1,revision:1,base_decision_id:"base"};capability="test";pending=null');
 context.fetch=async()=>({ok:false,status:422,json:async()=>({detail:'INVALID_NOTE'})});
 el('note').value='invalid note';await el('approve').listeners.click();
 assert.equal(evaluate('pending'),null);assert.notEqual(evaluate('task'),null);
 el('logout').listeners.click();assert.equal(evaluate('token'),'');assert.equal(el('note').value,'');
 assert(!fs.readFileSync('airlock/web/review.js','utf8').includes('localStorage'));
 // Explicit demo-session button uses memory, while normal login stays unchanged.
 const demoElements={},demoEl=id=>demoElements[id]??=new Element();
 const demoContext={...context,URLSearchParams,
  document:{getElementById:demoEl,querySelectorAll:()=>[],createElement:()=>new Element(),createElementNS:()=>new Element()},
  window:{location:{search:'?demo=1'},addEventListener(){}},
  fetch:async(path,options)=>{
   if(path==='/demo/session/reviewer'){assert.equal(options.headers['X-Airlock-Demo'],'1');return json({token:'demo-only'});}
   assert.equal(options.headers.Authorization,'Bearer demo-only');return json({items:[],next_cursor:null});
  }};
 vm.createContext(demoContext);vm.runInContext(fs.readFileSync('airlock/web/review.js','utf8'),demoContext);
 assert.equal(demoEl('demo-login').hidden,false);assert.equal(demoEl('credential-label').hidden,true);
 await demoEl('demo-login').listeners.click();assert.equal(vm.runInContext('token',demoContext),'demo-only');
 assert.equal(demoEl('credential').value,'');demoEl('logout').listeners.click();assert.equal(vm.runInContext('token',demoContext),'');
 const realElements={},realEl=id=>realElements[id]??=new Element();
 const realContext={...context,document:{...context.document,documentElement:{dataset:{mode:'experimental_local'}},getElementById:realEl},fetch:async(path)=>path.endsWith('/inspection')?json({...task,note_limit:1024,simulation:false,history:[],evidence:{kind:'local_detector',scores:{normal:.8,nsfw:.2}}}):{ok:true,status:200,blob:async()=>({})}};
 vm.createContext(realContext);vm.runInContext(fs.readFileSync('airlock/web/review.js','utf8'),realContext);
 await vm.runInContext('task={id:"task"};inspectActive()',realContext);
 assert.equal(realEl('timeline').hidden,true);assert.match(realEl('local-score').textContent,/NSFW 0.200000.*automatic HOLD/);
 assert.equal(realEl('approve-breastfeeding').hidden,true);
 assert.match(realEl('evidence').textContent,/model_result/);assert.match(realEl('review-mode-description').textContent,/Not calibrated/);
 const exposureInspection=async(available,path)=>path.endsWith('/inspection')?json({...task,note_limit:1024,simulation:false,history:[],breastfeeding_exception_available:available,evidence:{kind:'local_exposure',prediction:{label:'uncertain',score:null}}}):{ok:true,status:200,blob:async()=>({})};
 realContext.fetch=path=>exposureInspection(false,path);
 await vm.runInContext('inspectActive()',realContext);
 assert.equal(realEl('approve-breastfeeding').hidden,true);
 realContext.fetch=path=>exposureInspection(true,path);
 await vm.runInContext('inspectActive()',realContext);
 assert.equal(realEl('local-score').textContent,'Intimate-area exposure uncertain');
 assert.equal(realEl('approve-breastfeeding').hidden,false);
 let breastfeedingDecision;
 realContext.fetch=async(path,options)=>{
  assert.match(path,/\/decision$/);
  breastfeedingDecision=JSON.parse(options.body);
  return json({state:'APPROVED'});
 };
 await realEl('approve-breastfeeding').listeners.click();
 assert.equal(breastfeedingDecision.verdict,'APPROVE');
 assert.equal(breastfeedingDecision.reason,'BREASTFEEDING_EXCEPTION');
 assert.equal(Object.hasOwn(breastfeedingDecision,'training_label'),false);
 realEl('logout').listeners.click();assert.equal(realEl('local-score').textContent,'');
 const pilotElements={},pilotEl=id=>pilotElements[id]??=new Element();
 const pilotPaths=[],pilotDecisions=[],trainingRequests=[],revokedPreviews=[];
 const approvedId='a'.repeat(32);
 const shortcutLocation={pathname:'/review',search:'',hash:'#label='+approvedId};
 pilotEl('approved-training-reveal').focus=()=>{};
 let approvedAvailable=true;
 let losePilotDecision=false;
 const pilotContext={...demoContext,
  window:{location:shortcutLocation,history:{replaceState(_state,_title,path){assert.equal(path,'/review');shortcutLocation.hash='';}},addEventListener(){}},
  URL:{createObjectURL:()=> 'blob:fixture',revokeObjectURL:url=>revokedPreviews.push(url)},
  document:{...demoContext.document,documentElement:{dataset:{mode:'experimental_local',imagePilot:'true'}},getElementById:pilotEl},
  fetch:async(path,options)=>{
   pilotPaths.push(path);
   assert.equal(options.headers.Authorization,'Bearer pilot-reviewer');
   if(path.startsWith('/v1/review/training/')){
    trainingRequests.push({path,options});
    assert.equal(options.method,'POST');
    assert.deepEqual(Object.keys(options.headers).sort(),['Authorization','Content-Type']);
    assert.equal(options.credentials,'omit');
    assert.equal(options.cache,'no-store');
    if(!approvedAvailable)return {ok:false,status:404,json:async()=>({detail:'NOT_FOUND'})};
    if(path.endsWith('/reveal'))return {ok:true,status:200,blob:async()=>({})};
    if(path.endsWith('/label'))return json({id:approvedId,training_label:JSON.parse(options.body).training_label,state:'APPROVED'});
   }
   if(path.endsWith('/queue'))return json({items:[],next_cursor:null});
   if(path.endsWith('/claim'))return json(task);
   if(path.endsWith('/inspection'))return json({...task,note_limit:1024,breastfeeding_exception_available:true,
    evidence:{kind:'local_exposure',scores:{normal:.2,nsfw:.8},prediction:{label:'possible_exposure'}}});
   if(path.includes('/preview/')||path.endsWith('/reveal'))return {ok:true,status:200,blob:async()=>({})};
   if(path.endsWith('/decision')){
    pilotDecisions.push(options);
    if(losePilotDecision){losePilotDecision=false;throw new Error('response lost');}
    return json({state:'APPROVED'});
   }
   throw new Error('Unexpected pilot request');
  }
 };
 vm.createContext(pilotContext);vm.runInContext(fs.readFileSync('airlock/web/review.js','utf8'),pilotContext);
 assert.equal(pilotEl('demo-login').listeners.click,undefined);
 assert.match(pilotEl('review-mode-description').textContent,/Review the image against the content policy/);
 assert.equal(pilotEl('reveal').textContent,'Reveal image');
 assert.equal(pilotEl('evidence').hidden,true);
 assert.equal(pilotEl('queue').hidden,true);
 assert.equal(pilotEl('approved-training').hidden,true);
 await pilotEl('approved-training-reveal').listeners.click();
 assert.equal(trainingRequests.length,0);
 pilotEl('credential').value='pilot-reviewer';
 await pilotEl('login').listeners.click();
 assert.deepEqual(pilotPaths,['/v1/review/queue']);
 assert.equal(pilotEl('queue').hidden,false);
 assert.equal(pilotEl('approved-training').hidden,false);
 assert.equal(pilotEl('approved-training-id').value,approvedId);
 assert.equal(shortcutLocation.hash,'');
 assert.equal(trainingRequests.length,0);
 assert.equal(pilotEl('more').hidden,true);
 const claimPilot=()=>vm.runInContext('safe(()=>claim({id:"task",generation:0}))',pilotContext);
 await claimPilot();
 assert.equal(pilotEl('training-label-field').hidden,true);
 assert.equal(pilotEl('approve-breastfeeding').hidden,true);
 assert.equal(pilotEl('local-score').hidden,true);
 assert.equal(pilotEl('local-score').textContent,'');
 await pilotEl('approve-breastfeeding').listeners.click();
 assert.match(pilotEl('message').textContent,/Reveal the image/);
 assert.equal(pilotDecisions.length,0);
 await pilotEl('reveal').listeners.click();
 assert.equal(pilotEl('training-label-field').hidden,false);
 assert.equal(pilotEl('approve-breastfeeding').hidden,false);
 assert.equal(pilotEl('training-label').value,'');
 await pilotEl('approve').listeners.click();
 assert.equal(Object.hasOwn(JSON.parse(pilotDecisions.at(-1).body),'training_label'),false);
 assert.equal(pilotEl('training-label-field').hidden,true);
 await claimPilot();
 await pilotEl('reveal').listeners.click();
 pilotEl('training-label').value='skin_to_skin';
 losePilotDecision=true;
 await pilotEl('reject').listeners.click();
 const labeledRejection=pilotDecisions.at(-1),savedBody=JSON.parse(labeledRejection.body);
 assert.equal(savedBody.training_label,'skin_to_skin');
 assert.equal(savedBody.verdict,'REJECT');
 assert.equal(savedBody.reason,'HUMAN_DECISION');
 assert.equal(pilotEl('training-label').disabled,true);
 const beforeConflict=pilotDecisions.length;
 await pilotEl('approve').listeners.click();
 assert.match(pilotEl('message').textContent,/REJECT result is unknown/);
 assert.equal(pilotDecisions.length,beforeConflict);
 pilotEl('training-label').value='unclear';
 await pilotEl('reject').listeners.click();
 assert.equal(pilotDecisions.at(-1).body,labeledRejection.body);
 assert.equal(pilotDecisions.at(-1).headers['Idempotency-Key'],labeledRejection.headers['Idempotency-Key']);
 assert.equal(pilotEl('training-label').value,'');
 await claimPilot();
 await pilotEl('reveal').listeners.click();
 await pilotEl('approve-breastfeeding').listeners.click();
 const pilotBreastfeeding=JSON.parse(pilotDecisions.at(-1).body);
 assert.equal(pilotBreastfeeding.verdict,'APPROVE');
 assert.equal(pilotBreastfeeding.reason,'BREASTFEEDING_EXCEPTION');
 assert.equal(pilotBreastfeeding.training_label,'breastfeeding');
 await claimPilot();
 pilotEl('approved-training-id').value=approvedId;
 await pilotEl('approved-training-save').listeners.click();
 assert.match(pilotEl('approved-training-message').textContent,/Reveal the approved image first/);
 assert.equal(trainingRequests.length,0);
 approvedAvailable=false;
 await pilotEl('approved-training-reveal').listeners.click();
 assert.match(pilotEl('approved-training-message').textContent,/No eligible approved image/);
 assert.equal(pilotEl('approved-training-fields').hidden,true);
 assert.equal(vm.runInContext('task.id',pilotContext),'task');
 approvedAvailable=true;
 await pilotEl('approved-training-reveal').listeners.click();
 assert.equal(trainingRequests.at(-1).path,'/v1/review/training/'+approvedId+'/reveal');
 assert.equal(trainingRequests.at(-1).options.body,'{}');
 assert.equal(pilotEl('approved-training-fields').hidden,false);
 assert.equal(pilotEl('approved-training-preview').src,'blob:fixture');
 assert.equal(pilotEl('approved-training-label').value,'');
 pilotEl('approved-training-id').value='b'.repeat(32);
 pilotEl('approved-training-id').listeners.input();
 assert.equal(pilotEl('approved-training-fields').hidden,true);
 assert.equal(pilotEl('approved-training-preview').src,undefined);
 await pilotEl('approved-training-save').listeners.click();
 assert.equal(trainingRequests.length,2);
 pilotEl('approved-training-id').value=approvedId;
 await pilotEl('approved-training-reveal').listeners.click();
 pilotEl('approved-training-label').value='bottle_feeding';
 await pilotEl('approved-training-save').listeners.click();
 assert.equal(trainingRequests.at(-1).path,'/v1/review/training/'+approvedId+'/label');
 assert.deepEqual(JSON.parse(trainingRequests.at(-1).options.body),{training_label:'bottle_feeding'});
 assert.equal(pilotEl('approved-training-message').textContent,'Label saved.');
 assert.equal(pilotEl('approved-training-fields').hidden,true);
 assert.equal(pilotEl('approved-training-preview').src,undefined);
 assert.equal(pilotEl('approved-training-id').value,'');
 assert.equal(pilotEl('approved-training-label').value,'');
 assert.equal(vm.runInContext('task.id',pilotContext),'task');
 pilotEl('approved-training-id').value=approvedId;
 await pilotEl('approved-training-reveal').listeners.click();
 pilotEl('approved-training-label').value='other';
 const revokedBeforeLogout=revokedPreviews.length;
 pilotEl('logout').listeners.click();
 assert.equal(vm.runInContext('token',pilotContext),'');
 assert.equal(pilotEl('queue').hidden,true);
 assert.equal(pilotEl('approved-training').hidden,true);
 assert.equal(pilotEl('approved-training-preview').src,undefined);
 assert.equal(pilotEl('approved-training-id').value,'');
 assert.equal(pilotEl('approved-training-label').value,'');
 assert.equal(revokedPreviews.length,revokedBeforeLogout+2);
 const nextApprovedId='b'.repeat(32);
 shortcutLocation.hash='#labels='+[approvedId,nextApprovedId,approvedId].join(',');
 const requestsBeforeBatch=trainingRequests.length;
 pilotEl('credential').value='pilot-reviewer';
 await pilotEl('login').listeners.click();
 const batchSelector=pilotEl('approved-training-list');
 assert.deepEqual(batchSelector.children.map(option=>option.value),[approvedId,nextApprovedId]);
 assert.equal(pilotEl('approved-training-id').value,approvedId);
 assert.equal(pilotEl('approved-training-id').readOnly,true);
 assert.equal(pilotEl('approved-training-set').hidden,false);
 assert.equal(trainingRequests.length,requestsBeforeBatch);
 await pilotEl('approved-training-reveal').listeners.click();
 batchSelector.value=nextApprovedId;
 batchSelector.listeners.change();
 assert.equal(pilotEl('approved-training-id').value,nextApprovedId);
 assert.equal(pilotEl('approved-training-fields').hidden,true);
 assert.equal(pilotEl('approved-training-preview').src,undefined);
 assert.equal(trainingRequests.length,requestsBeforeBatch+1);
 await pilotEl('approved-training-reveal').listeners.click();
 assert.equal(trainingRequests.at(-1).path,'/v1/review/training/'+nextApprovedId+'/reveal');
 pilotEl('logout').listeners.click();
 assert.equal(pilotEl('approved-training-set').hidden,true);
 assert.equal(batchSelector.children.length,0);
 assert.equal(pilotEl('approved-training-id').readOnly,false);
 console.log(JSON.stringify({client_logic:'PASS',lost_claim_retry:true,lost_decision_retry:true,conflicting_action_blocked:true,explicit_reveal_only:true,session_clear:true,validation_error_editable:true,video_timeline:true,selected_frame_reveal:true,demo_session_memory_only:true,image_pilot_manual_reviewer_credentials:true,pilot_training_label_after_reveal:true,pilot_label_retry_preserves_payload:true,pilot_model_evidence_hidden:true,approved_training_authenticated_reveal_then_label:true,approved_training_clears_private_preview:true,actual_browser_run:false},null,2));
})().catch(error=>{console.error(error);process.exitCode=1;});
