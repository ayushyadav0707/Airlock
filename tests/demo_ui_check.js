// DOM/transport check of the demo author client, not a real browser acceptance run.
'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class Element{constructor(){this.children=[];this.listeners={};this.value='hold';this.textContent='';this.attributes={};}addEventListener(k,f){this.listeners[k]=f;}setAttribute(k,v){this.attributes[k]=v;}append(...x){this.children.push(...x);}replaceChildren(){this.children=[];}}
const elements={},el=id=>elements[id]??=new Element(),events={},requests=[];
let lost=true;
const json=data=>({ok:true,status:200,json:async()=>data});
const context={Uint8Array,Array,Error,Blob,FormData,encodeURIComponent,
 crypto:{getRandomValues:a=>{a.fill(requests.length+1);return a;}},
 document:{getElementById:el,createElement:()=>new Element()},
 window:{addEventListener:(k,f)=>events[k]=f},
 fetch:async(path,options)=>{requests.push({path,options});
  if(path==='/demo/session/author')return json({token:'ephemeral-author'});
  if(path==='/demo/fixture')return {ok:true,blob:async()=>new Blob(['fixture'])};
  if(path==='/v1/submissions'){if(lost){lost=false;throw new Error('lost response');}return json({id:'one',state:'QUARANTINED'});}
  if(path==='/v1/submissions/one')return json({state:'HELD',reason_codes:['MOCK_UNCERTAIN']});
  if(path==='/v1/published/one/media')return {status:404};
  throw new Error('Unexpected request '+path);
 }};
vm.createContext(context);vm.runInContext(fs.readFileSync('airlock/web/demo.js','utf8'),context);
(async()=>{
 await el('upload').listeners.click();assert.equal(el('upload').textContent,'Retry upload');assert.equal(el('scenario').disabled,true);
 await el('upload').listeners.click();const uploads=requests.filter(r=>r.path==='/v1/submissions');
 assert.equal(uploads[0].options.headers['Idempotency-Key'],uploads[1].options.headers['Idempotency-Key']);
 assert.equal(uploads[0].options.body,uploads[1].options.body);assert.equal(el('uploads').children.length,1);
 const row=el('uploads').children[0];await row.children[2].listeners.click();assert.match(row.children[1].textContent,/HELD.*404/);
 assert.equal(requests[0].options.headers['X-Airlock-Demo'],'1');

 const personal=new Blob(['generated test bytes'],{type:'image/jpeg'});el('image-file').files=[personal];
 const previousFetch=context.fetch;let personalLost=true;
 context.fetch=async(path,options)=>{
  if(path.startsWith('/v1/images/submissions?')){requests.push({path,options});if(personalLost){personalLost=false;throw new Error('lost personal upload');}return json({id:'two',state:'QUARANTINED'});}
  return previousFetch(path,options);
 };
 await el('upload').listeners.click();assert.equal(el('image-file').disabled,true);
 await el('upload').listeners.click();const personalRequests=requests.filter(r=>r.path.startsWith('/v1/images/submissions?'));
 assert.equal(personalRequests.length,2);assert.equal(personalRequests[0].options.body,personal);
 assert.equal(personalRequests[1].options.body,personal);assert.equal(personalRequests[0].options.headers['Idempotency-Key'],personalRequests[1].options.headers['Idempotency-Key']);
 assert.equal(personalRequests[0].options.headers['Content-Type'],'application/octet-stream');assert.equal(el('uploads').children.length,2);

 context.fetch=async()=>({ok:false,status:503,json:async()=>({detail:'IMAGE_DECODE_TIMEOUT'})});
 await el('upload').listeners.click();assert.equal(vm.runInContext('pending',context),null);assert.equal(el('image-file').disabled,false);
 assert.match(el('message').textContent,/smaller image/);
 context.fetch=async()=>({ok:false,status:503,json:async()=>({detail:'IMAGE_DECODER_UNAVAILABLE'})});
 await el('upload').listeners.click();
 assert.match(el('message').textContent,/The image decoder is unavailable\. Try again shortly\./);
 assert.equal(vm.runInContext('pending',context),null);
 assert.equal(el('image-file').disabled,false);
 events.pagehide();assert.equal(vm.runInContext('token',context),'');assert.equal(el('uploads').children.length,0);
 const realElements={},realEl=id=>realElements[id]??=new Element(),realEvents={},realRequests=[];
 const realContext={
  ...context,AbortController,performance,setTimeout,clearTimeout,
  window:{addEventListener:(key,listener)=>realEvents[key]=listener},
  document:{documentElement:{dataset:{mode:'experimental_local'}},getElementById:realEl,createElement:()=>new Element()}
 };
 vm.createContext(realContext);vm.runInContext(fs.readFileSync('airlock/web/demo.js','utf8'),realContext);
 assert.equal(realEl('scenario-label').hidden,true);assert.equal(realEl('scenario').value,'hold');
 assert.match(realEl('mode-description').textContent,/automatic prediction.*HOLD/);
 realEl('image-file').files=[personal];
 let caseName='normal',statusChecks=0;
 realContext.fetch=async(path,options)=>{
  realRequests.push({path,options});
  if(path==='/demo/session/author')return json({token:'ephemeral-author'});
  if(path==='/v1/images/submissions?scenario=hold')return json({id:caseName,state:'QUARANTINED',simulation:false});
  if(path==='/v1/submissions/'+caseName){
   assert.equal(options.headers.Authorization,'Bearer ephemeral-author');
   assert.ok(options.signal);
   if(caseName==='normal'){
    if(++statusChecks===1)return json({state:'SCANNING',simulation:false});
    return json({state:'HELD',simulation:false,reason_codes:['LOCAL_SCORES_UNVALIDATED'],detector_prediction:{label:'normal',score:.8}});
   }
   if(caseName==='uncertain')return json({state:'HELD',simulation:false,reason_codes:['LOCAL_SCORES_UNVALIDATED'],detector_prediction:{label:'uncertain',score:null}});
   if(caseName==='nsfw')return json({state:'HELD',simulation:false,reason_codes:['LOCAL_SCORES_UNVALIDATED'],detector_prediction:{label:'nsfw',score:.9}});
   if(caseName==='error')return json({state:'HELD',simulation:false,reason_codes:['LOCAL_DETECTOR_ERROR']});
   if(caseName==='simulated')return json({state:'HELD',simulation:true,detector_prediction:{label:'nsfw',score:.9}});
   if(caseName==='hanging'){
    return new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new Error('aborted'))));
   }
  }
  throw new Error('Unexpected real request '+path);
 };
 const lastPrediction=()=>realEl('uploads').children.at(-1).children.find(node=>node.className==='model-prediction');
 await realEl('upload').listeners.click();
 assert.equal(statusChecks,2);
 assert.equal(lastPrediction().textContent,'Model prediction: Normal');
 assert.match(realEl('uploads').children[0].children[2].textContent,/Uncalibrated model score 0.800.*HELD/);
 caseName='uncertain';
 await realEl('upload').listeners.click();
 assert.equal(lastPrediction().textContent,'Model prediction: Uncertain');
 caseName='nsfw';
 await realEl('upload').listeners.click();
 assert.equal(lastPrediction().textContent,'Model prediction: Possible NSFW');
 assert.match(realEl('uploads').children.at(-1).children[2].textContent,/Clothing that conceals them, including swimwear, does not count as exposure\./);
 caseName='error';
 await realEl('upload').listeners.click();
 assert.equal(lastPrediction().textContent,'Model prediction unavailable');
 assert.match(realEl('uploads').children.at(-1).children[2].textContent,/Reason: The scan could not finish\./);
 caseName='simulated';
 await realEl('upload').listeners.click();
 assert.equal(lastPrediction().textContent,'Model prediction unavailable');
 assert.equal(realRequests.some(request=>request.path.startsWith('/v1/published/')),false);
 assert.equal(realRequests.find(request=>request.path.startsWith('/v1/images/submissions')).options.body,personal);
 caseName='hanging';
 const interrupted=realEl('upload').listeners.click();
 await new Promise(resolve=>setImmediate(resolve));
 const stalled=realRequests.find(request=>request.path==='/v1/submissions/hanging');
 assert.ok(stalled);
 realEvents.pagehide();
 await interrupted;
 assert.equal(stalled.options.signal.aborted,true);
 assert.equal(realEl('uploads').children.length,0);

 const exposureElements={},exposureEl=id=>exposureElements[id]??=new Element();
 let exposureStatus, exposureStatusRequests=0;
 const exposureContext={
  ...realContext,
  document:{documentElement:{dataset:{mode:'experimental_local',detector:'exposure'}},getElementById:exposureEl,createElement:()=>new Element()},
  fetch:async(path,options)=>{
   if(path==='/demo/session/author')return json({token:'ephemeral-exposure-author'});
   if(path==='/v1/images/submissions?scenario=hold')return json({id:'expo',state:'QUARANTINED',simulation:false});
   if(path==='/v1/submissions/expo'){
    assert.equal(options.headers.Authorization,'Bearer ephemeral-exposure-author');
    exposureStatusRequests++;
    return json({simulation:false,...exposureStatus});
   }
   throw new Error('Unexpected exposure request '+path);
  }
 };
 vm.createContext(exposureContext);vm.runInContext(fs.readFileSync('airlock/web/demo.js','utf8'),exposureContext);
 exposureEl('image-file').files=[personal];
 assert.match(exposureEl('mode-description').textContent,/approves when it detects no intimate-area exposure.*Breast exposure alone.*HOLD/);
 const clearScan={label:'no_exposure_detected',score:null};
 const possibleExposure={label:'possible_exposure',score:.9};
 const uncertainScan={label:'uncertain',score:null};
 const exposureCases=[
  [clearScan,'APPROVED','EXPOSURE_NOT_DETECTED','No intimate-area exposure detected',
   'The scan found no intimate-area exposure.',/scan can miss exposure/],
  [possibleExposure,'REJECTED','EXPOSURE_DETECTED','Possible intimate-area exposure',
   'The scan flagged possible genital, anal, or buttock exposure.',/Uncalibrated model score 0.900/],
  [{label:'possible_exposure',score:.827},'HELD','LOCAL_SCORES_UNVALIDATED','Possible intimate-area exposure',
   'The scan flagged possible exposure. A reviewer will check the image.'],
  [uncertainScan,'HELD','LOCAL_SCORES_UNVALIDATED','Intimate-area exposure uncertain',
   'The scan could not make a clear finding.'],
  [undefined,'HELD','LOCAL_DETECTOR_TIMEOUT',null,'The scan took too long.'],
  [undefined,'HELD','LOCAL_DETECTOR_ERROR',null,'The scan could not finish.'],
  [clearScan,'REJECTED','HUMAN_DECISION','No intimate-area exposure detected','A reviewer rejected this image.'],
  [possibleExposure,'APPROVED','HUMAN_APPEAL_DECISION','Possible intimate-area exposure',
   'A reviewer approved this image after an appeal.'],
  [possibleExposure,'APPEALED','APPEAL_PENDING','Possible intimate-area exposure','An appeal is waiting for review.'],
  [undefined,'HELD','UNDER_REVIEW',null,'This image is waiting for review.'],
  [{label:'nsfw',score:.99},'HELD','UNRECOGNIZED_REASON',null,'No decision reason is available.'],
  [possibleExposure,'HELD',null,'Possible intimate-area exposure','No decision reason is available.']
 ];
 for(const [prediction,state,code,expected,reason,details] of exposureCases){
  exposureStatus={state,detector_prediction:prediction,reason_codes:code?[code]:[]};
  await exposureEl('upload').listeners.click();
  const exposureRow=exposureEl('uploads').children.at(-1);
  assert.equal(exposureRow.children[1].textContent,expected?'Model prediction: '+expected:'Model prediction unavailable');
  const output=exposureRow.children[2].textContent;
  assert.ok(output.includes('Reason: '+reason),output);
  if(details)assert.match(output,details);
  assert.match(output,new RegExp('Workflow status '+state));
  assert.doesNotMatch(output,/breastfeeding exception|possible breast exposure/);
  if(code)assert.ok(!output.includes(code),output);
 }
 assert.equal(exposureStatusRequests,exposureCases.length);
 const heldRow=exposureEl('uploads').children[2];
 exposureStatus={
  ...exposureStatus,state:'REJECTED',reason_codes:['HUMAN_DECISION'],
  detector_prediction:{label:'possible_exposure',score:.827}
 };
 await heldRow.children.find(node=>node.textContent==='Check status').listeners.click();
 assert.equal(exposureStatusRequests,exposureCases.length+1);
 assert.match(heldRow.children[2].textContent,/Workflow status REJECTED.*Reason: A reviewer rejected this image\./);
 assert.doesNotMatch(heldRow.children[2].textContent,/breastfeeding exception/);
 const approvalHeading=new Element(), approvalDetails=new Element();
 exposureContext.approval={state:'APPROVED',simulation:false,detector_prediction:{label:'possible_exposure',score:.9},reason_codes:['BREASTFEEDING_EXCEPTION']};
 exposureContext.approvalHeading=approvalHeading;
 exposureContext.approvalDetails=approvalDetails;
 vm.runInContext('showPrediction(approval, approvalHeading, approvalDetails)',exposureContext);
 assert.equal(approvalHeading.textContent,'Approved: breastfeeding');
 assert.match(approvalDetails.textContent,/Reason: A reviewer confirmed breastfeeding/);
 exposureContext.approval={state:'APPROVED',simulation:false,detector_prediction:{label:'no_exposure_detected',score:null},approval_context:'breastfeeding_reference'};
 vm.runInContext('showPrediction(approval, approvalHeading, approvalDetails)',exposureContext);
 assert.equal(approvalHeading.textContent,'Approved: breastfeeding');
 assert.match(approvalDetails.textContent,/Reason: Matches the confirmed breastfeeding reference/);
 exposureContext.approval={
  state:'REJECTED',simulation:false,detector_prediction:possibleExposure,
  reason_codes:['EXPOSURE_DETECTED'],approval_context:'breastfeeding_reference'
 };
 vm.runInContext('showPrediction(approval, approvalHeading, approvalDetails)',exposureContext);
 assert.equal(approvalHeading.textContent,'Model prediction: Possible intimate-area exposure');
 assert.match(approvalDetails.textContent,/Reason: The scan flagged possible genital, anal, or buttock exposure\./);

 const pilotElements={},pilotEl=id=>pilotElements[id]??=new Element(),pilotRequests=[];
 const imageId='a'.repeat(32);
 let pilotDecision={state:'HELD',reason_codes:['LOCAL_SCORES_UNVALIDATED'],detector_prediction:clearScan};
 const pilotContext={
  ...realContext,
  document:{documentElement:{dataset:{mode:'experimental_local',detector:'exposure',imagePilot:'true'}},getElementById:pilotEl,createElement:()=>new Element()},
  fetch:async(path,options)=>{
   pilotRequests.push({path,options});
   assert.equal(options.headers['X-Airlock-Local-Author'],undefined);
   assert.equal(options.referrerPolicy,undefined);
   if(options.headers.Authorization!=='Bearer pilot-author')return {ok:false,status:401,json:async()=>({detail:'AUTHENTICATION_REQUIRED'})};
   if(path==='/v1/images/submissions')return json({id:imageId,state:'QUARANTINED',simulation:false});
   if(path==='/v1/submissions/'+imageId)return json({id:imageId,simulation:false,...pilotDecision});
   throw new Error('Unexpected image pilot request '+path);
  }
 };
 vm.createContext(pilotContext);vm.runInContext(fs.readFileSync('airlock/web/demo.js','utf8'),pilotContext);
 for(const id of ['author-credential','submission-id'])pilotEl(id).value='';
 assert.equal(pilotEl('review-link').href,'/review');
 assert.match(pilotEl('mode-description').textContent,/A reviewer makes the moderation decision/);
 await pilotEl('upload').listeners.click();
 assert.match(pilotEl('message').textContent,/Enter your author credential/);
 pilotEl('author-credential').value='pilot-author';
 await pilotEl('upload').listeners.click();
 assert.match(pilotEl('message').textContent,/Choose a JPG or PNG/);
 assert.equal(pilotRequests.length,0);
 pilotEl('image-file').files=[personal];
 await pilotEl('upload').listeners.click();
 assert.equal(pilotEl('author-credential').value,'');
 assert.equal(pilotRequests[0].options.body,personal);
 const pilotRow=pilotEl('uploads').children[0];
 assert.equal(pilotRow.children[1].textContent,'Held');
 assert.equal(pilotRow.children[2].textContent,'Waiting for a reviewer.\nScan: No intimate-area exposure detected');
 assert.equal(pilotEl('author-credential-label').hidden,true);
 pilotEl('author-logout').listeners.click();
 assert.equal(vm.runInContext('token',pilotContext),'');
 assert.equal(pilotEl('uploads').children.length,0);
 assert.equal(pilotEl('author-credential').disabled,false);
 assert.equal(pilotEl('author-logout').hidden,true);
 pilotEl('submission-id').value=imageId;
 pilotEl('author-credential').value='incorrect';
 await pilotEl('find-submission').listeners.click();
 assert.match(pilotEl('lookup-message').textContent,/credential was rejected/);
 assert.equal(pilotEl('author-credential').disabled,false);
 pilotEl('submission-id').value=imageId;
 pilotEl('author-credential').value='pilot-author';
 pilotDecision={state:'APPROVED',reason_codes:['BREASTFEEDING_EXCEPTION'],detector_prediction:possibleExposure};
 await pilotEl('find-submission').listeners.click();
 assert.equal(pilotEl('uploads').children[0].children[1].textContent,'Approved: breastfeeding');
 assert.match(pilotEl('uploads').children[0].children[2].textContent,/reviewer confirmed breastfeeding/);
 assert.deepEqual(pilotRequests.map(({path})=>path),[
  '/v1/images/submissions',...Array(3).fill('/v1/submissions/'+imageId)
 ]);

 const localElements={},localEl=id=>localElements[id]??=new Element(),localRequests=[],localEvents={};
 const statusPath='/v1/submissions/'+imageId;
 const unauthenticated={ok:false,status:401,json:async()=>({detail:'AUTHENTICATION_REQUIRED'})};
 let lostLocalUpload=true, lostLocalAppeal=true, denyLocalAccess=false;
 let pilotStorageFull=false;
 let localDecision={state:'HELD',reason_codes:['LOCAL_SCORES_UNVALIDATED'],detector_prediction:clearScan};
 const localContext={
  ...pilotContext,
  crypto:{getRandomValues:bytes=>{bytes.fill(localRequests.length+1);return bytes;}},
  document:{...pilotContext.document,
   documentElement:{dataset:{...pilotContext.document.documentElement.dataset,localAuthor:'true',autoExposure:'true'}},
   getElementById:localEl
  },
  window:{addEventListener:(key,listener)=>localEvents[key]=listener},
  fetch:async(path,options)=>{
   localRequests.push({path,options});
   assert.equal(options.headers['X-Airlock-Local-Author'],'1');
   assert.equal(options.headers.Authorization,undefined);
   assert.equal(options.referrerPolicy,'same-origin');
   assert.equal(options.credentials,'omit');
   if(denyLocalAccess)return unauthenticated;
   if(path==='/v1/images/submissions'){
    if(lostLocalUpload){lostLocalUpload=false;throw new Error('lost local upload');}
    if(pilotStorageFull)return {ok:false,status:413,json:async()=>({detail:'IMAGE_PILOT_STORAGE_FULL'})};
    return json({id:imageId,state:'QUARANTINED',simulation:false});
   }
   if(path===statusPath)return json({id:imageId,simulation:false,...localDecision});
   if(path===statusPath+'/appeals'){
    if(lostLocalAppeal){lostLocalAppeal=false;throw new Error('lost local appeal');}
    localDecision={state:'APPEALED',reason_codes:['APPEAL_PENDING']};
    return json({id:imageId,state:'APPEALED'});
   }
   throw new Error('Unexpected direct local request '+path);
  }
 };
 vm.createContext(localContext);vm.runInContext(fs.readFileSync('airlock/web/demo.js','utf8'),localContext);
 localEl('author-credential').value='';
 assert.equal(localEl('author-session').hidden,true);
 assert.equal(localEl('author-logout').listeners.click,undefined);
 assert.equal(localEl('submission-lookup').hidden,false);
 assert.match(localEl('mode-description').textContent,/scans for exposure and approves, rejects, or sends the image to review/);
 await localEl('upload').listeners.click();
 assert.match(localEl('message').textContent,/Choose a JPG or PNG/);
 assert.equal(localRequests.length,0);
 localEl('image-file').files=[personal];
 await localEl('upload').listeners.click();
 assert.equal(localEl('upload').textContent,'Retry upload');
 await localEl('upload').listeners.click();
 assert.equal(localRequests[0].options.body,localRequests[1].options.body);
 assert.equal(localRequests[0].options.headers['Idempotency-Key'],localRequests[1].options.headers['Idempotency-Key']);
 assert.equal(localEl('uploads').children[0].children[1].textContent,'Held');
 denyLocalAccess=true;
 await localEl('upload').listeners.click();
 assert.match(localEl('message').textContent,/Local author access is unavailable/);
 assert.equal(localEl('uploads').children.length,1);
 assert.equal(localEl('image-file').disabled,false);
 localEvents.pagehide();
 assert.equal(localEl('uploads').children.length,0);
 localEl('submission-id').value=imageId;
 await localEl('find-submission').listeners.click();
 assert.match(localEl('lookup-message').textContent,/Local author access is unavailable/);
 assert.equal(localEl('submission-id').value,imageId);
 denyLocalAccess=false;
 localDecision={state:'REJECTED',reason_codes:['HUMAN_DECISION'],appeal:{available:true,base_decision_id:'decision',revision:1}};
 await localEl('find-submission').listeners.click();
 const localRow=localEl('uploads').children[0];
 assert.equal(localRow.children[1].textContent,'Rejected');
 await localRow.children[4].listeners.click();
 assert.equal(localRow.children[4].textContent,'Retry appeal');
 await localRow.children[4].listeners.click();
 const appeals=localRequests.filter(({path})=>path===statusPath+'/appeals');
 assert.equal(appeals.length,2);
 assert.equal(appeals[0].options.headers['Idempotency-Key'],appeals[1].options.headers['Idempotency-Key']);
 assert.equal(appeals[0].options.body,appeals[1].options.body);
 assert.equal(localRow.children[2].textContent,'An appeal is waiting for review.');
 denyLocalAccess=true;
 await localRow.children[3].listeners.click();
 assert.match(localRow.children[2].textContent,/Local author access is unavailable/);
 denyLocalAccess=false;
 const pilotDecisions=[
  ['APPROVED','EXPOSURE_NOT_DETECTED',clearScan,'Approved','The scan found no intimate-area exposure.'],
  ['APPROVED','EXPOSURE_BELOW_REVIEW_THRESHOLD',{label:'possible_exposure',score:.45},'Approved','The exposure signal was below the review threshold.'],
  ['REJECTED','EXPOSURE_DETECTED',possibleExposure,'Rejected','The scan flagged possible genital, anal, or buttock exposure.'],
  ['HELD','EXPOSURE_BREAST_ONLY_REVIEW',possibleExposure,'Held','The scan found possible breast exposure. A reviewer will check the context, including whether the breastfeeding exception applies.'],
  ['HELD','EXPOSURE_UNCERTAIN',uncertainScan,'Held','The scan was inconclusive. A reviewer will check the image.'],
  ['HELD','EXPOSURE_UNCERTAIN',possibleExposure,'Held','The scan was inconclusive. A reviewer will check the image.'],
  ['HELD','LOCAL_DETECTOR_ERROR',undefined,'Held','The scan could not finish.'],
  ['HELD','LOCAL_DETECTOR_TIMEOUT',undefined,'Held','The scan took too long.']
 ];
 for(const [state,code,prediction,title,reason] of pilotDecisions){
  localDecision={state,reason_codes:[code],detector_prediction:prediction};
  await localRow.children[3].listeners.click();
  assert.equal(localRow.children[1].textContent,title);
  assert.equal(localRow.children[2].textContent,reason);
  assert.equal(localRow.children[5].hidden,state!=='APPROVED');
 }
 assert.equal(localRow.children[5].href,'/review#label='+imageId);
 assert.equal(localRow.children[5].target,'_blank');
 localDecision={state:'APPROVED',reason_codes:['HUMAN_DECISION']};
 await localRow.children[3].listeners.click();
 assert.equal(localRow.children[5].hidden,true);
 pilotStorageFull=true;
 const unavailableUploadIndex=localRequests.length;
 const rejectedImage=new Blob(['generated rejected test image'],{type:'image/png'});
 localEl('image-file').files=[rejectedImage];
 await localEl('upload').listeners.click();
 assert.equal(localEl('message').textContent,'Airlock has reached its storage limit. Try again after the storage capacity is increased.');
 assert.equal(localEl('image-file').disabled,false);
 assert.equal(localEl('upload').disabled,false);
 assert.equal(localEl('upload').textContent,'Upload image');
 assert.equal(localRequests.length,unavailableUploadIndex+1);
 const rejectedRequest=localRequests[unavailableUploadIndex];
 assert.equal(rejectedRequest.options.body,rejectedImage);
 pilotStorageFull=false;
 localEl('image-file').files=[personal];
 await localEl('upload').listeners.click();
 const freshRequest=localRequests[unavailableUploadIndex+1];
 assert.equal(freshRequest.options.body,personal);
 assert.notEqual(freshRequest.options.headers['Idempotency-Key'],rejectedRequest.options.headers['Idempotency-Key']);
 assert.equal(localEl('author-session').hidden,true);
 assert.equal(vm.runInContext('token',localContext),'');
 assert.ok(localRequests.every(({path})=>[statusPath,statusPath+'/appeals','/v1/images/submissions'].includes(path)));
 console.log(JSON.stringify({demo_client:'PASS',lost_upload_retry_same_key:true,private_status:true,memory_clear:true,personal_image_file_input:true,personal_image_retry_same_bytes_key:true,definitive_decode_failure_allows_new_selection:true,automatic_local_prediction:true,uncertain_and_failed_predictions_distinct:true,simulated_output_not_shown_as_real:true,prediction_poll_cancelled_on_pagehide:true,automatic_exposure_prediction:true,exposure_misses_and_failures_distinct:true,broad_result_excluded_from_exposure_mode:true,decision_reasons_explain_current_state:true,image_pilot_manual_author_credentials:true,image_pilot_status_recall:true,direct_local_author_upload_status_and_appeals:true,actual_browser_run:false}));
})().catch(e=>{console.error(e);process.exitCode=1;});
