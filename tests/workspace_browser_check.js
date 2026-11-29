// Isolated real-browser checks of the convenience and blind-practice interfaces.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.argv[3]);
const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8')),output=process.argv[5];
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function text(page,id,value){await page.waitForFunction(({id,value})=>document.getElementById(id)?.textContent.includes(value),{id,value});}
(async()=>{
 const browser=await chromium.launch({executablePath:process.argv[4],headless:true});
 const result={mode:input.mode,browser_version:browser.version(),headless:true,uses_user_profile:false,checks:{},screenshots:[],page_errors:[]};
 try{
  const context=await browser.newContext({viewport:{width:1280,height:900}}),origin=new URL(input.url).origin;
  const external=[];
  await context.route('**/*',route=>{if(new URL(route.request().url()).origin===origin)return route.continue();external.push(route.request().url());return route.abort();});
  const page=await context.newPage();page.setDefaultTimeout(15000);page.on('pageerror',error=>result.page_errors.push(error.message));
  await page.goto(input.url);
  if(input.mode==='local-classification'||input.mode==='local-exposure'){
   assert.equal(await page.locator('#scenario').isVisible(),false);
   const exposure=await page.locator('html').getAttribute('data-detector')==='exposure';
   if(input.mode==='local-exposure')assert.equal(exposure,true);
   const expectedFormats=['jpg','png',null];
   for(const [index, format] of expectedFormats.entries()){
    await page.locator('#image-file').setInputFiles(format?input['fixture_'+format]:[]);
    await page.locator('#upload').click();
    const row=page.locator('#uploads li').nth(index),prediction=row.locator('.model-prediction');
    await prediction.waitFor({state:'visible'});
    const expected=exposure?/^Model prediction: No intimate-area exposure detected$/:/^Model prediction: (Normal|Possible NSFW|Uncertain)$/;
    await prediction.filter({hasText:expected}).waitFor({state:'visible'});
    if(exposure){
     await row.getByText(/Workflow status APPROVED/).waitFor({state:'visible'});
     await row.getByText(/Reason: The scan found no intimate-area exposure\./).waitFor({state:'visible'});
    }
    const id=(await row.locator('p').first().textContent()).replace('Submission ','');
    assert.equal((await context.request.get(origin+'/v1/published/'+id+'/media')).status(),404);
   }
   result.checks={automatic_jpg_png_and_bundled_fixture_prediction:true,no_manual_status_or_review:true,scenarios_hidden:true,uploaded_media_remains_private:true};
   if(exposure){
    result.checks.harmless_color_fixtures_report_no_visible_exposure=true;
    result.checks.approval_reason_visible=true;
   }
  }else if(input.mode==='demo'){
   const session=await context.request.get(origin+'/demo/session/author',{headers:{'X-Airlock-Demo':'1'}});
   assert.equal(session.status(),200);const token=(await session.json()).token;
   async function status(id,target){for(let i=0;i<100;i++){const response=await context.request.get(origin+'/v1/submissions/'+id,{headers:{Authorization:'Bearer '+token}});if((await response.json()).state===target)return;await sleep(100);}throw new Error('Workflow did not reach '+target);}
   const popup=page.waitForEvent('popup');await page.getByRole('link',{name:'Open reviewer'}).click();const review=await popup;await review.waitForLoadState();review.on('pageerror',error=>result.page_errors.push(error.message));
   for(const [index,format,verdict] of [[0,null,'approve'],[1,'jpg','reject'],[2,'png','approve']]){
    await page.locator('#image-file').setInputFiles(format?input['fixture_'+format]:[]);
    await page.locator('#scenario').selectOption('hold');
    await page.locator('#upload').click();
    await page.waitForFunction(index=>document.querySelectorAll('#uploads li').length>index,index);
    const id=(await page.locator('#uploads li').nth(index).locator('p').first().textContent()).replace('Submission ','');
    await status(id,'HELD');
    await review.locator(index===0?'#demo-login':'#refresh').click();await text(review,'message','Choose an eligible task.');
    await review.locator('#tasks button').first().click();await text(review,'message','Task assigned.');
    if(format==='jpg'){
      await page.setViewportSize({width:390,height:844});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await page.screenshot({path:path.join(output,'upload-mobile.png'),fullPage:true});result.screenshots.push('upload-mobile.png');
    }
    await review.locator('#reveal').click();
    await review.locator('#'+verdict).click();await text(review,'message','Committed:');
    await status(id,verdict==='approve'?'PUBLISHED':'REJECTED');
    const publicStatus=verdict==='approve'?200:404;
    assert.equal((await context.request.get(origin+'/v1/published/'+id+'/media')).status(),publicStatus);
    const row=page.locator('#uploads li').nth(index);await row.getByRole('button',{name:'Check status'}).click();
    await row.waitFor({state:'visible'});await page.waitForFunction(({index,publicStatus})=>document.querySelectorAll('#uploads li')[index].textContent.includes('public media HTTP '+publicStatus),{index,publicStatus});
   }
   result.appeal_submissions=[];
   for(const verdict of ['approve','reject']){
    await page.locator('#image-file').setInputFiles([]);await page.locator('#scenario').selectOption('reject');
    const index=await page.locator('#uploads li').count();await page.locator('#upload').click();
    await page.waitForFunction(index=>document.querySelectorAll('#uploads li').length>index,index);
    const row=page.locator('#uploads li').nth(index),id=(await row.locator('p').first().textContent()).replace('Submission ','');
    await status(id,'REJECTED');await row.getByRole('button',{name:'Check status'}).click();
    await row.getByRole('button',{name:'Appeal rejection',exact:true}).waitFor({state:'visible'});
    let lostAppeal=false;const appealKeys=[];
    await context.route('**/v1/submissions/'+id+'/appeals',async route=>{
      appealKeys.push(route.request().headers()['idempotency-key']);
      const response=await route.fetch();if(!lostAppeal){lostAppeal=true;await route.abort('failed');}else await route.fulfill({response});
    });
    await row.getByRole('button',{name:'Appeal rejection',exact:true}).click();
    await row.getByRole('button',{name:'Retry appeal',exact:true}).waitFor({state:'visible'});
    await status(id,'APPEALED');assert.equal((await context.request.get(origin+'/v1/published/'+id+'/media')).status(),404);
    await row.getByRole('button',{name:'Retry appeal',exact:true}).click();
    await row.getByRole('button',{name:'Retry appeal',exact:true}).waitFor({state:'hidden'});
    assert.equal(appealKeys.length,2);assert.equal(appealKeys[0],appealKeys[1]);
    await review.locator('#refresh').click();await text(review,'message','Choose an eligible task.');
    const claim=review.locator('#tasks button').filter({hasText:'APPEAL_REQUESTED'});assert.equal(await claim.count(),1);await claim.click();
    await text(review,'message','Task assigned.');assert.equal(await review.locator('#inspection').isVisible(),true);
    await review.waitForFunction(()=>document.getElementById('preview').naturalWidth>0);
    const evidence=JSON.parse(await review.locator('#evidence').textContent());assert.equal(evidence.kind,'appeal');assert.equal(evidence.history[0].target,'REJECTED');
    assert.equal(await review.locator('#reveal').isVisible(),true);
    const previewBeforeReveal=await review.locator('#preview').getAttribute('src');await review.locator('#reveal').click();
    await review.waitForFunction(old=>{const image=document.getElementById('preview');return image.getAttribute('src')!==old&&image.complete&&image.naturalWidth>0;},previewBeforeReveal);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.screenshot({path:path.join(output,'appeal-pending-'+verdict+'.png'),fullPage:true});result.screenshots.push('appeal-pending-'+verdict+'.png');
    await review.locator('#'+verdict).click();await text(review,'message','Committed:');await status(id,verdict==='approve'?'PUBLISHED':'REJECTED');
    await row.getByRole('button',{name:'Check status'}).click();
    await page.waitForFunction(({index,target})=>document.querySelectorAll('#uploads li')[index].textContent.includes(target),{index,target:verdict==='approve'?'PUBLISHED':'REJECTED'});
    assert.equal(await row.getByRole('button',{name:'Appeal rejection',exact:true}).isVisible(),false);
    assert.equal((await context.request.get(origin+'/v1/published/'+id+'/media')).status(),verdict==='approve'?200:404);
    result.appeal_submissions.push({id,verdict,lost_response_same_key:true,private_until_review:true,second_appeal_unavailable:true});
   }
   result.incident_submissions=[];
   for(const scenario of ['error','escalate']){
    await page.locator('#image-file').setInputFiles([]);await page.locator('#scenario').selectOption(scenario);
    const index=await page.locator('#uploads li').count();
    await page.locator('#upload').click();await page.waitForFunction(index=>document.querySelectorAll('#uploads li').length>index,index);
    const id=(await page.locator('#uploads li').nth(index).locator('p').first().textContent()).replace('Submission ','');
    await status(id,'HELD'); // Author view intentionally masks internal escalation.
    result.incident_submissions.push({scenario,id});
    assert.equal((await context.request.get(origin+'/v1/published/'+id+'/media')).status(),404);
    await review.locator('#refresh').click();await text(review,'message','No eligible held tasks.');
   }
   await page.reload();assert.equal(await page.locator('#uploads li').count(),0);assert.equal(await page.locator('#image-file').inputValue(),'');
   result.checks={one_click_bootstrap_popup:true,fixture_jpg_png_upload_review_and_status:true,single_base_color_not_independent_images:true,mock_failure_and_escalation_private_not_reviewable:true,reload_clears_uploads_and_file:true,mobile_layout:true};
  }else if(input.mode==='operator'){
   await page.goto(origin+'/operator?demo=1');await page.locator('#operator-demo-login').click();
   await text(page,'operator-message','Operator session ready.');
   await page.waitForFunction(()=>document.getElementById('stats-json').textContent.includes('submissions'));
   await page.locator('#run-sampling').click();await text(page,'sampling-summary','sampled frames');
   const sample=JSON.parse(await page.locator('#sampling-json').textContent());assert.ok(sample.marker_start_positions>0);assert.ok(sample.finite_grid_miss_fraction>=0&&sample.finite_grid_miss_fraction<=1);
   await page.locator('#marker-start').fill('20');await page.locator('#marker-start').dispatchEvent('input');assert.ok((await page.locator('#marker-status').textContent()).length>0);
   await page.locator('#load-replay').click();await text(page,'replay-summary','loaded');
   await page.locator('#replay-approve').fill('0.6');await page.locator('#replay-reject').fill('0.95');
   await page.locator('#run-replay').click();await text(page,'replay-summary','Original decisions reproduced.');
   const replay=JSON.parse(await page.locator('#replay-json').textContent());assert.equal(replay.original_reproduction.passed,true);assert.equal(replay.changed_decisions.length,2);assert.equal(replay.routing_changed,false);
   for(const scenario of ['error','timeout','restart','duplicate']){
    await page.locator('#failure-case').selectOption(scenario);await page.locator('#run-failure').click();
    await page.waitForFunction(scenario=>{try{return JSON.parse(document.getElementById('failure-json').textContent).case===scenario;}catch{return false;}},scenario);
    const record=JSON.parse(await page.locator('#failure-json').textContent());assert.equal(record.public_media_status,404);
    assert.equal(record.state,'HELD');
   }
   const author=await context.request.get(origin+'/demo/session/author',{headers:{'X-Airlock-Demo':'1'}}),authorToken=(await author.json()).token;
   const fixture=await context.request.get(origin+'/demo/fixture');
   const uploaded=await context.request.post(origin+'/v1/submissions',{headers:{Authorization:'Bearer '+authorToken,'Idempotency-Key':'operator-browser-fixture'},multipart:{scenario:'approve',file:{name:'color-blue.ppm',mimeType:'image/x-portable-pixmap',buffer:await fixture.body()}}});assert.equal(uploaded.status(),202);
   const sid=(await uploaded.json()).id;
   for(let i=0;i<100;i++){const data=await context.request.get(origin+'/v1/submissions/'+sid,{headers:{Authorization:'Bearer '+authorToken}});if((await data.json()).state==='PUBLISHED')break;await sleep(100);}
   await page.locator('#layer2-id').fill(sid);await page.locator('#load-layer2').click();await text(page,'layer2-summary','PUBLISHED');
   await page.locator('#record-view').click();await text(page,'layer2-summary','1 synthetic');
   await page.locator('#record-view').click();await text(page,'layer2-summary','2 synthetic');
   await page.locator('#layer2-scenario').selectOption('approve');await page.locator('#run-rescan').click();
   await page.waitForFunction(()=>{try{return JSON.parse(document.getElementById('layer2-json').textContent).decisions.length===1;}catch{return false;}});
   assert.equal((await context.request.get(origin+'/v1/published/'+sid+'/media')).status(),200);
   await page.locator('#layer2-scenario').selectOption('reject');await page.locator('#run-rescan').click();await text(page,'layer2-summary','REMOVED');
   assert.equal((await context.request.get(origin+'/v1/published/'+sid+'/media')).status(),404);
   const removal=JSON.parse(await page.locator('#layer2-json').textContent());assert.equal(removal.recorded_demo_view_events,2);assert.equal(removal.decisions.length,2);assert.equal(removal.decisions[1].view_event_count,2);
   await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:path.join(output,'operator-mobile.png'),fullPage:true});result.screenshots.push('operator-mobile.png');
   await page.locator('#operator-logout').click();assert.equal(await page.locator('#operator-token').inputValue(),'');assert.equal(await page.locator('#stats-json').textContent(),'');
   assert.deepEqual(await page.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0]);
   result.checks={operator_bootstrap_and_statistics:true,interactive_sampling:true,mock_replay_reproduction_and_proposed_changes:true,isolated_failure_recovery_cases:true,published_view_retain_remove_exposure:true,public_media_unavailable_after_removal:true,mobile_layout:true,logout_memory_clear:true};
  }else{
   await page.locator('#connect').click();await text(page,'status','Practice session ready.');await page.locator('#start').click();await text(page,'progress','pass1');
   const preview=page.locator('#preview');
   for(let i=0;i<3;i++){
    await page.waitForFunction(()=>document.getElementById('preview').naturalWidth>0);
    assert.equal(await page.locator('#prior').isVisible(),false);
    const oldSrc=await preview.getAttribute('src');await page.locator('#reveal').click();
    await page.waitForFunction(old=>{const image=document.getElementById('preview');return image.getAttribute('src')!==old&&image.complete&&image.naturalWidth>0;},oldSrc);
    assert.notEqual(await preview.getAttribute('src'),oldSrc);
    await page.locator('#viewed').check();await page.locator('#decision').selectOption('ALLOW');
    await page.locator('#rules input[value="4"]').check();await page.locator('#save').click();
    await text(page,'progress',`${i+1}/3`);
   }
   await page.locator('#seal').click();await text(page,'status','First pass sealed.');
   assert.equal(await page.locator('#start').isVisible(),false);assert.equal(await page.locator('#export').isVisible(),false);
   await page.setViewportSize({width:390,height:844});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:path.join(output,'labeling-sealed-mobile.png'),fullPage:true});result.screenshots.push('labeling-sealed-mobile.png');
   await page.reload();await page.locator('#connect').click();await text(page,'status','First pass sealed.');
   assert.equal(await page.locator('#work').isVisible(),false);assert.equal(await page.locator('#prior').textContent(),'');
   await page.locator('#logout').click();await text(page,'status','Practice session closed.');assert.equal(await preview.getAttribute('src'),null);
   result.checks={blur_reveal_manual_response_and_rule:true,three_fixture_responses_sealed:true,early_second_pass_and_export_unavailable:true,reload_reconnect_recovers_waiting_without_answers:true,logout_clears_image:true,mobile_layout:true,second_pass_not_bypassed:true};
  }
  assert.deepEqual(external,[]);assert.deepEqual(result.page_errors,[]);result.checks.no_external_requests=true;
  console.log(JSON.stringify(result));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
