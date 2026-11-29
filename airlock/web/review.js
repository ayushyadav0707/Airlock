'use strict';
const $ = id => document.getElementById(id);
let token='', task=null, capability='', imageUrl=null, cursor=null, pending=null, timer=null, epoch=0, selectedFrame="fixture";
let imageRevealed=false;
let approvedTrainingImage=null;
const experimental=document.documentElement?.dataset.mode==='experimental_local';
const imagePilot=document.documentElement?.dataset.imagePilot==='true';
if(experimental)$('review-mode-description').textContent='Local detector evidence. Not calibrated to Airlock’s policy. Review the image against the content policy before deciding.';
if(imagePilot){
 $('review-title').textContent='Review images';
 $('review-mode-description').textContent='Review the image against the content policy.';
 $('queue-title').textContent='Review queue';
 $('inspection-title').textContent='Review image';
 $('preview-description').textContent='Blurred preview';
 $('preview').alt='Authorized image preview';
 $('reveal').textContent='Reveal image';
 $('release').textContent='Return to queue';
 $('decision-description').hidden=true;
 $('evidence').hidden=true;
 $('local-score').hidden=true;
 $('training-label-field').hidden=true;
 $('review-note').open=false;
 showReviewerSession(false);
}
const random = () => Array.from(crypto.getRandomValues(new Uint8Array(32)), b => b.toString(16).padStart(2,'0')).join('');
function message(value){$('message').textContent=value;}
function clearImage(){if(imageUrl)URL.revokeObjectURL(imageUrl);imageUrl=null;$('preview').removeAttribute('src');}
function clearTask(){task=null;selectedFrame="fixture";$("timeline").hidden=true;$("coverage").replaceChildren();$("frame-buttons").replaceChildren();capability='';pending=null;clearInterval(timer);timer=null;$('inspection').hidden=true;$('release').hidden=true;$('expires').textContent='';$('approve-breastfeeding').hidden=true;$('note').value='';$('evidence').textContent='';$('local-score').textContent='';clearImage();
 if(imagePilot){
  imageRevealed=false;
  $('review-note').open=false;
  $('training-label').value='';
  $('training-label').disabled=false;
  updateLabelControls();
 }
}
function updateLabelControls(){
 $('training-label-field').hidden=!imageRevealed;
 $('approve-breastfeeding').hidden=!(imageRevealed&&task?.breastfeeding_exception_available===true);
 $('breastfeeding-guidance').hidden=$('approve-breastfeeding').hidden;
}
function showReviewerSession(active){
 $('credential-label').hidden=active;
 $('login').hidden=active;
 $('logout').hidden=!active;
 $('queue').hidden=!active;
 if(imagePilot)$('approved-training').hidden=!active;
}
function logout(){
 epoch++;token='';clearTask();$('tasks').replaceChildren();$('credential').value='';cursor=null;
 if(imagePilot){
  clearApprovedTraining(true);
  $('approved-training-message').textContent='';
  $('approved-training-set').hidden=true;
  $('approved-training-list').replaceChildren();
  $('approved-training-id').readOnly=false;
  showReviewerSession(false);
 }
 message(imagePilot?'Signed out.':'Session cleared. Reloading also clears credentials.');
}
async function call(path,body, key, cap=capability){
 const headers={'Authorization':'Bearer '+token};
 if(cap) headers['X-Airlock-Review-Claim']=cap;
 if(key) headers['Idempotency-Key']=key;
 if(body!==undefined) headers['Content-Type']='application/json';
 const response=await fetch(path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',credentials:'omit'});
 if(!response.ok){
  const error=await response.json();
  if(imagePilot&&response.status===401){logout();}
  else if([401,403,404].includes(response.status)){epoch++;clearTask();}
  const detail=imagePilot&&response.status===401?'Enter a valid reviewer credential.':error.detail;
  const failure=new Error(detail || 'Request failed');failure.status=response.status;failure.code=error.detail;throw failure;
 }
 return response;
}
async function showImage(reveal=false){const current=task,version=epoch;if(!current)return;
 clearImage();
 const response=await call('/v1/review/'+current.id+(reveal?'/reveal':'/preview/'+selectedFrame),reveal?{frame_id:selectedFrame}:undefined,reveal?random():undefined);
 const blob=await response.blob();if(version!==epoch||task!==current)return;
 imageUrl=URL.createObjectURL(blob);$('preview').src=imageUrl;
 if(imagePilot){
  imageRevealed ||= reveal;
  $('preview-description').hidden=reveal;
  $('reveal').hidden=reveal;
  updateLabelControls();
 }
}
async function queue(next=false){if(!token)throw new Error('Start a reviewer session first.');if(task)throw new Error('Release or finish the current task first.');
 const version=epoch;const url='/v1/review/queue'+(next&&cursor?'?cursor='+encodeURIComponent(cursor):'');
 const data=await(await call(url,undefined,undefined,'')).json();if(version!==epoch)return;cursor=data.next_cursor;$('tasks').replaceChildren();
 for(const item of data.items){
  const li=document.createElement('li'),button=document.createElement('button');
  button.textContent='Claim '+item.id+(imagePilot?'':' · '+item.reason);
  button.addEventListener('click',()=>safe(()=>claim(item)));li.append(button);$('tasks').append(li);
 }
 if(imagePilot){showReviewerSession(true);$('more').hidden=!cursor;}
 message(data.items.length?(imagePilot?'':'Choose an eligible task.'):(imagePilot?'No images waiting for review.':'No eligible held tasks.'));
}
async function claim(item){if(pending?.kind==='claim'){await continueClaim(epoch);return;}if(task)throw new Error('Release your current task first.');
 const cap=random(),key=random(),version=epoch;
 pending={kind:'claim',id:item.id,cap,key,body:{generation:item.generation}};
 await continueClaim(version);
}
async function continueClaim(version){const command=pending;if(!command||command.kind!=='claim')return;
 const result=await(await call('/v1/review/'+command.id+'/claim',command.body,command.key,command.cap)).json();if(version!==epoch)return;
 task=result;capability=command.cap;pending=null;
 $('release').hidden=false;
 watchClaim();
 await inspectActive(version);
}
function watchClaim(){
 clearInterval(timer);
 const update=()=>{
  if(!task)return;
  const remaining=Math.ceil(task.expires_at-Date.now()/1000);
  if(remaining<=0){epoch++;clearTask();message('Claim expired. Refresh and claim again.');return;}
  $('expires').textContent='Claim expires in '+remaining+' seconds';
 };
 update();
 if(task)timer=setInterval(update,500);
}
async function inspectActive(version=epoch){
 if(version!==epoch||!task)return;
 $('inspection').hidden=true;
 clearImage();
 const inspected=await(await call('/v1/review/'+task.id+'/inspection')).json();if(version!==epoch||!task)return;
 task={...task,...inspected};selectedFrame=(task.frames||['fixture'])[0];
 if(!imagePilot){
  buildTimeline();
  $('evidence').textContent=JSON.stringify({kind:task.kind,policy:task.policy_version,simulation:task.simulation,cutoffs:task.cutoffs,history:task.history,model_result:experimental?task.evidence:undefined},null,2);
  $('local-score').textContent=experimental&&task.evidence?.scores?'Model scores: normal '+task.evidence.scores.normal.toFixed(6)+' / NSFW '+task.evidence.scores.nsfw.toFixed(6)+'. Uncalibrated; automatic HOLD until validation.':'';
  $('approve-breastfeeding').hidden=!(experimental&&task.breastfeeding_exception_available===true);
  if(experimental&&task.evidence?.kind==='local_exposure'){
   const exposureLabels={possible_exposure:'Possible intimate-area exposure',no_exposure_detected:'No intimate-area exposure detected',uncertain:'Intimate-area exposure uncertain'};
   $('local-score').textContent=exposureLabels[task.evidence.prediction?.label]||'Exposure prediction unavailable';
  }
 }
 $('note').maxLength=task.note_limit;
 await showImage();
 if(version===epoch&&task){$('inspection').hidden=false;message(imagePilot?'':'Task assigned. Inspect before deciding.');}
}
function buildTimeline(){
 const evidence=task?.evidence;const video=Array.isArray(evidence?.frames)&&typeof evidence?.duration==='number';$('timeline').hidden=!video;$('coverage').replaceChildren();$('frame-buttons').replaceChildren();if(!video)return;
 $('sampling').textContent=(evidence.extended?'Extended':'Normal')+' path · '+evidence.sampling_fps+' fps · '+evidence.sample_indices.length+' sampled frames · simulated scores. Gray ranges were not sampled.';
 const ns='http://www.w3.org/2000/svg',width=800,duration=evidence.duration;
 function rectangle(x,w,fill){const rect=document.createElementNS(ns,'rect');for(const [key,value] of Object.entries({x,y:5,width:Math.max(2,w),height:35,fill}))rect.setAttribute(key,String(value));$('coverage').append(rect);}
 rectangle(0,width,'#dbe2df');
 for(const frame of evidence.frames){rectangle(frame.time/duration*width,width/duration/evidence.source_fps,'#35634e');const button=document.createElement('button');button.textContent='Frame '+frame.id+' · '+frame.time.toFixed(2)+'s · '+(frame.processed?String(frame.score):'not processed');button.addEventListener('click',()=>safe(async()=>{selectedFrame=frame.id;await showImage(false);}));$('frame-buttons').append(button);}
 for(const gap of evidence.unsampled_intervals){const label=document.createElement('p');label.textContent='Unsampled: '+gap.start.toFixed(2)+'–'+gap.end.toFixed(2)+' seconds';$('frame-buttons').append(label);}
}
async function decide(verdict,reason='HUMAN_DECISION'){if(!task)throw new Error('No assigned task.');
 const release=verdict==='release';
 if(pending&&pending.kind==='decision'){const previous=pending.body.verdict||'release';if(previous!==verdict||(!release&&pending.body.reason!==reason))throw new Error('The '+previous+' result is unknown. Retry that same action first.');await submitPending();return;}
 const body={generation:task.generation,revision:task.revision};
 if(!release){
  Object.assign(body,{base_decision_id:task.base_decision_id,verdict,reason,note:$('note').value});
  if(imagePilot){
   if(reason==='BREASTFEEDING_EXCEPTION'){
    if(!imageRevealed)throw new Error('Reveal the image before approving breastfeeding.');
    $('training-label').value='breastfeeding';
   }
   const label=imageRevealed?$('training-label').value:'';
   if(label)body.training_label=label;
  }
 }
 pending={kind:'decision',url:'/v1/review/'+task.id+(release?'/release':'/decision'),key:random(),body};
 await submitPending();
}
async function submitPending(){const command=pending,version=epoch;if(!command)return;
 const result=await(await call(command.url,command.body,command.key)).json();if(version!==epoch)return;epoch++;clearTask();message('Committed: '+result.state+'. Refresh to see available tasks.');}

function clearApprovedTraining(clearId=false){
 if(approvedTrainingImage)URL.revokeObjectURL(approvedTrainingImage.url);
 approvedTrainingImage=null;
 $('approved-training-preview').removeAttribute('src');
 $('approved-training-fields').hidden=true;
 $('approved-training-label').value='';
 if(clearId)$('approved-training-id').value='';
}

function selectApprovedTraining(id){
 clearApprovedTraining();
 $('approved-training-id').value=id;
 $('approved-training-message').textContent='';
}

function approvedTrainingShortcut(){
 const hash=window.location?.hash||'';
 const single=/^#label=([a-f0-9]{32})$/.exec(hash);
 if(single){
  window.history.replaceState(null,'',window.location.pathname+window.location.search);
  selectApprovedTraining(single[1]);
 }else{
  const batch=/^#labels=([a-f0-9]{32}(?:,[a-f0-9]{32})*)$/.exec(hash);
  if(!batch)return;
  const ids=[...new Set(batch[1].split(','))];
  const list=$('approved-training-list');
  ids.forEach((id,index)=>{
   const option=document.createElement('option');
   option.value=id;
   option.textContent=`Submission ${index+1} of ${ids.length} · ${id.slice(-8)}`;
   list.append(option);
  });
  list.value=ids[0];
  $('approved-training-id').readOnly=true;
  $('approved-training-set').hidden=false;
  selectApprovedTraining(list.value);
 }
 $('approved-training-reveal').focus();
}

async function approvedTrainingRequest(id,action,body){
 const response=await fetch('/v1/review/training/'+encodeURIComponent(id)+'/'+action,{
  method:'POST',
  headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
  body:JSON.stringify(body),cache:'no-store',credentials:'omit'
 });
 if(response.ok)return response;
 if(response.status===401){
  logout();
  message('Enter a valid reviewer credential.');
  throw new Error('Start a reviewer session first.');
 }
 const detail=(await response.json().catch(()=>null))?.detail;
 const descriptions={
  NOT_FOUND:'No eligible approved image has that submission ID.',
  REVIEWER_REQUIRED:'Reviewer access is required to label an approved image.',
  TRAINING_LABEL_REQUIRES_REVEAL:'Reveal the approved image again before saving a label.',
  TRAINING_LABEL_ALREADY_SAVED:'Reveal the approved image again to update its label.',
  STALE_TRAINING_LABEL:'This label changed. Reveal the approved image again before saving.'
 };
 throw new Error(descriptions[detail] || 'Airlock could not complete the request. Try again.');
}

async function handleApprovedTraining(action){
 if(!imagePilot||!token||$('approved-training').hidden)return;
 const version=epoch;
 const input=$('approved-training-id');
 const list=$('approved-training-list');
 const labelInput=$('approved-training-label');
 const id=input.value.trim();
 const output=$('approved-training-message');
 input.disabled=true;
 list.disabled=true;
 labelInput.disabled=true;
 output.textContent='';
 try{
  if(action==='reveal'){
   clearApprovedTraining();
   if(!/^[a-f0-9]{32}$/.test(id))throw new Error('Enter a valid submission ID.');
   const response=await approvedTrainingRequest(id,'reveal',{});
   const blob=await response.blob();
   if(version!==epoch||input.value.trim()!==id)return;
   const url=URL.createObjectURL(blob);
   const labelVersion=response.headers?.get('X-Airlock-Training-Label-Version');
   approvedTrainingImage={id,url,labelVersion};
   labelInput.value=response.headers?.get('X-Airlock-Training-Label')||'';
   $('approved-training-preview').src=url;
   $('approved-training-fields').hidden=false;
  }else{
   if(approvedTrainingImage?.id!==id)throw new Error('Reveal the approved image first.');
   const training_label=labelInput.value;
   if(!training_label)throw new Error('Choose a training label.');
   const {labelVersion}=approvedTrainingImage;
   const body=labelVersion?{training_label,label_version:Number(labelVersion)}:{training_label};
   const response=await approvedTrainingRequest(id,'label',body);
   const saved=await response.json();
   if(version!==epoch)return;
   if(saved.id!==id||saved.training_label!==training_label||saved.state!=='APPROVED'){
    throw new Error('Airlock could not confirm that the label was saved. Try again.');
   }
   clearApprovedTraining($('approved-training-set').hidden);
   output.textContent='Label saved.';
  }
 }catch(error){
  if(version===epoch)output.textContent=error.message;
 }finally{
  input.disabled=false;
  list.disabled=false;
  labelInput.disabled=false;
 }
}

let busy=false;
async function safe(action){
 if(busy)return;
 busy=true;
 document.querySelectorAll('button').forEach(b=>b.disabled=true);
 if(imagePilot)$('training-label').disabled=true;
 try{
  await action();
 }catch(error){
  if(error.status>=400&&error.status<500){
   pending=null;
   if(error.code==='REVIEW_POLICY_CHANGED'){epoch++;clearTask();}
  }
  message(error.message+(pending?' Retry the same action to recover its result.':''));
 }finally{
  busy=false;
  document.querySelectorAll('button').forEach(b=>b.disabled=false);
  if(imagePilot)$('training-label').disabled=pending?.kind==='decision';
 }
}
$('login').addEventListener('click',()=>safe(async()=>{
 const value=$('credential').value;
 logout();token=value;
 await queue();
 if(imagePilot)approvedTrainingShortcut();
}));
$('logout').addEventListener('click',logout);
$('refresh').addEventListener('click',()=>safe(()=>pending?.kind==='claim'?continueClaim(epoch):(task?inspectActive():queue())));
$('more').addEventListener('click',()=>safe(()=>queue(true)));
$('reveal').addEventListener('click',()=>safe(()=>showImage(true)));
$('approve').addEventListener('click',()=>safe(()=>decide('APPROVE')));
$('approve-breastfeeding').addEventListener('click',()=>safe(()=>decide('APPROVE','BREASTFEEDING_EXCEPTION')));
$('reject').addEventListener('click',()=>safe(()=>decide('REJECT')));
$('release').addEventListener('click',()=>safe(()=>decide('release')));
if(imagePilot){
 $('approved-training-list').addEventListener('change',()=>{
  selectApprovedTraining($('approved-training-list').value);
  $('approved-training-reveal').focus();
 });
 $('approved-training-id').addEventListener('input',()=>{
  clearApprovedTraining();
  $('approved-training-message').textContent='';
 });
 $('approved-training-reveal').addEventListener('click',()=>safe(()=>handleApprovedTraining('reveal')));
 $('approved-training-save').addEventListener('click',()=>safe(()=>handleApprovedTraining('label')));
}
window.addEventListener('pagehide',logout);
if(!imagePilot&&window.location && new URLSearchParams(window.location.search).get('demo')==='1'){
 $('credential-label').hidden=true;$('login').hidden=true;$('demo-login').hidden=false;
 $('demo-login').addEventListener('click',()=>safe(async()=>{
  logout();const version=epoch;
  const response=await fetch('/demo/session/reviewer',{headers:{'X-Airlock-Demo':'1'},cache:'no-store',credentials:'omit'});
  if(!response.ok)throw new Error('Demo session unavailable. Use the ui-demo launcher.');
  const session=await response.json();if(version!==epoch)return;token=session.token;await queue();
 }));
}
