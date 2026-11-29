// Actual isolated Chromium interactions. Never attaches to a user's browser.
'use strict';
const assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path');
const {chromium} = require(process.argv[3]);
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const output = process.argv[5];
const reviewer = 'r'.repeat(32), author = 'a'.repeat(32);
const sleep = ms => new Promise(resolve=>setTimeout(resolve,ms));
async function text(page, id, value) {
  await page.waitForFunction(({id,value})=>document.getElementById(id)?.textContent.includes(value),{id,value});
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.argv[4],headless:true,timeout:30000});
  const results={headless:true,uses_user_profile:false,mode:input.mode,browser_version:browser.version(),checks:{},screenshots:[],page_errors:[]};
  try {
    const context=await browser.newContext({viewport:{width:1280,height:900}});
    const origin=new URL(input.url).origin;
    const external=[];
    await context.route('**/*',route=>{
      const url=new URL(route.request().url());
      if(url.origin===origin)return route.continue();
      external.push(url.origin);return route.abort();
    });
    const page=await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror',error=>results.page_errors.push(error.message));
    const claims=[],decisions=[],reveals=[];let inspection=null;
    page.on('request',request=>{
      if(request.url().endsWith('/claim'))claims.push({url:request.url(),headers:request.headers(),body:request.postData()});
      if(request.url().endsWith('/decision'))decisions.push({url:request.url(),headers:request.headers(),body:request.postData()});
      if(request.url().endsWith('/reveal'))reveals.push(request);
    });
    page.on('response',async response=>{if(response.url().endsWith('/inspection')&&response.ok())inspection=await response.json();});
    async function login(){await page.locator('#credential').fill(reviewer);await page.locator('#login').click();await text(page,'message','Choose an eligible task.');assert.equal(await page.locator('#credential').inputValue(),'');}
    async function queue(){await page.locator('#refresh').click();await text(page,'message','Choose an eligible task.');}
    async function claim(item){
      const found=page.waitForResponse(r=>r.url().endsWith('/inspection')&&r.ok());
      await page.getByRole('button',{name:'Claim '+item.task_id+' · MOCK_UNCERTAIN',exact:true}).click();
      inspection=await(await found).json();
      await text(page,'message','Task assigned.');
      await page.waitForFunction(()=>{const image=document.getElementById('preview');return image.complete&&image.naturalWidth>0;});
      assert.equal(await page.locator('#inspection').isVisible(),true);
    }
    async function screenshot(name){
      await page.waitForFunction(()=>[...document.querySelectorAll('button')].every(button=>!button.disabled));
      await page.waitForFunction(()=>{const image=document.getElementById('preview');return !image.getAttribute('src')||(image.complete&&image.naturalWidth>0);});
      await page.screenshot({path:path.join(output,name),fullPage:true});results.screenshots.push(name);
    }
    async function publicState(item,target,publicStatus){
      for(let attempt=0;attempt<100;attempt++){
        const response=await context.request.get(origin+'/v1/submissions/'+item.submission_id,{headers:{Authorization:'Bearer '+author}});
        const data=await response.json();if(data.state===target){
          assert.equal((await context.request.get(origin+'/v1/published/'+item.submission_id+'/media')).status(),publicStatus);return;
        }await sleep(100);
      }throw new Error('Expected workflow state '+target);
    }
    await page.goto(input.url);
    assert.equal(await page.title(),'Airlock reviewer');
    assert.equal(await page.locator('#inspection').isVisible(),false);
    await login();
    if(input.mode==='expiry'){
      await claim(input.cases[0]);
      const old=claims.at(-1);
      await text(page,'message','Claim expired.');
      assert.equal(await page.locator('#inspection').isVisible(),false);
      const expired=await context.request.get(old.url.replace(/\/claim$/,'/inspection'),{headers:old.headers});
      assert.equal(expired.status(),404);
      await queue();await claim(input.cases[0]);
      await page.locator('#release').click();await text(page,'message','Committed:');
      results.checks.actual_short_ttl_expiry_and_reclaim=true;
      results.checks.expired_access_denied=true;
      await screenshot('expiry-after-release.png');
    }else{
      const image=input.cases.find(x=>x.name==='image');
      let loseClaim=true;
      await page.route('**/v1/review/*/claim',async route=>{
        if(loseClaim){loseClaim=false;await route.fetch();return route.abort('failed');}
        return route.continue();
      });
      await page.getByRole('button',{name:'Claim '+image.task_id+' · MOCK_UNCERTAIN',exact:true}).click();
      await text(page,'message','Retry the same action');
      await page.locator('#refresh').click();await text(page,'message','Task assigned.');
      await page.waitForFunction(()=>document.getElementById('preview').naturalWidth>0);
      assert.equal(claims[0].headers['idempotency-key'],claims[1].headers['idempotency-key']);
      assert.equal(claims[0].headers['x-airlock-review-claim'],claims[1].headers['x-airlock-review-claim']);
      assert.equal(await page.locator('#timeline').isVisible(),false);
      assert.match(await page.locator('#evidence').textContent(),/history/);
      assert.equal(inspection.simulation,true);
      assert.equal(reveals.length,0);
      await screenshot('image-default-preview.png');
      const reveal=page.waitForResponse(r=>r.url().endsWith('/reveal')&&r.ok());
      await page.locator('#reveal').click();await reveal;
      results.checks.image_default_preview_and_explicit_reveal=true;
      results.checks.lost_claim_same_key_and_capability=true;
      let loseDecision=true;
      await page.route('**/v1/review/*/decision',async route=>{
        if(loseDecision){loseDecision=false;await route.fetch();return route.abort('failed');}
        return route.continue();
      });
      await page.locator('#approve').click();await text(page,'message','Retry the same action');
      const beforeConflict=decisions.length;
      await page.locator('#reject').click();await text(page,'message','result is unknown');
      assert.equal(decisions.length,beforeConflict);
      await page.locator('#approve').click();await text(page,'message','Committed:');
      assert.equal(decisions[0].headers['idempotency-key'],decisions[1].headers['idempotency-key']);
      assert.equal(decisions[0].body,decisions[1].body);
      await publicState(image,'PUBLISHED',200);
      assert.equal((await context.request.get(claims[0].url.replace(/\/claim$/,'/inspection'),{headers:claims[0].headers})).status(),404);
      results.checks.lost_decision_retry_and_conflicting_action_refusal=true;
      results.checks.image_approval_publication_and_completed_access_denial=true;
      await queue();
      const short=input.cases.find(x=>x.name==='short_video');await claim(short);
      assert.equal(await page.locator('#timeline').isVisible(),true);
      assert.match(await page.locator('#sampling').textContent(),/Normal path/);
      assert.ok(await page.locator('#coverage rect').count()>1);
      assert.ok(await page.locator('#frame-buttons p').count()>0);
      const selected=page.locator('#frame-buttons button').nth(1);
      const frameId=(await selected.textContent()).match(/^Frame (\S+)/)[1];
      const preview=page.waitForResponse(r=>r.url().endsWith('/preview/'+frameId)&&r.ok());
      await selected.click();await preview;
      const selectedReveal=page.waitForRequest(r=>r.url().endsWith('/reveal'));
      const selectedRevealResponse=page.waitForResponse(r=>r.url().endsWith('/reveal')&&r.ok());
      await page.locator('#reveal').click();assert.equal((await selectedReveal).postDataJSON().frame_id,frameId);
      await selectedRevealResponse;
      await screenshot('short-video-selected-frame.png');
      await page.locator('#reject').click();await text(page,'message','Committed:');
      await publicState(short,'REJECTED',404);
      results.checks.short_video_timeline_gaps_selected_reveal_and_rejection=true;
      await queue();
      const extended=input.cases.find(x=>x.name==='extended_video');await claim(extended);
      assert.match(await page.locator('#sampling').textContent(),/Extended path · 0.5 fps/);
      await page.setViewportSize({width:390,height:844});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
      await screenshot('extended-video-mobile.png');
      await page.locator('#release').click();await text(page,'message','Committed:');
      await queue();await claim(extended);
      const active=claims.at(-1), activeInspection=inspection;
      await page.locator('#logout').click();await text(page,'message','Session cleared.');
      assert.equal(await page.locator('#inspection').isVisible(),false);
      assert.equal(await page.locator('#preview').getAttribute('src'),null);
      assert.equal(await page.locator('#evidence').textContent(),'');
      assert.equal(await page.locator('#credential').inputValue(),'');
      // Test-only cleanup of still-live server claim: logout clears client state,
      // it does not revoke a previously captured capability. Do not claim it does.
      const released=await context.request.post(active.url.replace(/\/claim$/,'/release'),{headers:{...active.headers,'idempotency-key':'headless-cleanup'},data:{generation:activeInspection.generation,revision:activeInspection.revision}});
      assert.equal(released.status(),200);
      await login();await claim(extended);
      await page.locator('#reject').click();await text(page,'message','Committed:');
      await publicState(extended,'REJECTED',404);
      await page.reload();
      assert.equal(await page.locator('#inspection').isVisible(),false);
      assert.equal(await page.locator('#credential').inputValue(),'');
      await page.locator('#refresh').click();await text(page,'message','Start a reviewer session first.');
      assert.equal(await page.evaluate(()=>localStorage.length+sessionStorage.length),0);
      results.checks.extended_path_release_reclaim_mobile_layout=true;
      results.checks.logout_and_reload_clear_client_credentials_and_claim=true;
      results.checks.logout_is_client_clear_not_server_capability_revocation=true;
      await screenshot('logged-out-mobile.png');
    }
    assert.deepEqual(external,[]);assert.deepEqual(results.page_errors,[]);
    results.checks.no_external_page_requests=true;
    console.log(JSON.stringify(results));
  } finally {await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
