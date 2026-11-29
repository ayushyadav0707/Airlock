'use strict';
(() => {
  const el = id => document.getElementById(id);
  let csrf = null, state = null, imageUrl = null, busy = false, pending = null, epoch = 0;
  const commandId = () => crypto.randomUUID().replaceAll('-', '');
  const rules = () => [...document.querySelectorAll('#rules input:checked')].map(x => x.value);
  const resetImage = () => { if (imageUrl) URL.revokeObjectURL(imageUrl); imageUrl = null; el('preview').removeAttribute('src'); };
  function clearSession() {
    epoch += 1;
    csrf = null;state = null;pending = null;resetImage();
    for (const id of ['work','start','seal','export','prior','instruction-text']) el(id).hidden = true;
    for (const id of ['prior','instruction-text','progress','item']) el(id).textContent = '';
    el('decision').value = '';el('viewed').checked = false;el('exposure-at').value = '';el('exposure-item').replaceChildren();
    for (const box of document.querySelectorAll('#rules input')) box.checked = false;
    setBusy(false);
  }
  function message(text, error = false) { el('status').textContent = text; el('status').classList.toggle('error', error); }
  async function request(path, options = {}, binary = false) {
    const version = epoch;
    const response = await fetch(path, {credentials: 'same-origin', cache: 'no-store', ...options,
      headers: {'Content-Type': 'application/json', ...(csrf ? {'X-Label-CSRF': csrf} : {}), ...options.headers}});
    if (!response.ok) { let code = 'REQUEST_FAILED'; try {code = (await response.json()).detail || code;} catch (_) {} const error = new Error(code);error.status = response.status;throw error; }
    const data = await (binary ? response.blob() : response.json());
    if (version !== epoch) throw new Error('Practice session changed.');
    return data;
  }
  async function command(kind, payload, binary = false) {
    const signature = JSON.stringify({kind, payload});
    if (pending && pending.signature !== signature) throw new Error('Retry the previous action unchanged, or refresh before choosing another action.');
    pending ||= {signature, id: commandId()};
    const current = pending;
    try {
      const value = await request('/api/action/' + kind, {method: 'POST', body: JSON.stringify({command_id: current.id, payload})}, binary);
      if (pending === current) pending = null;
      return value;
    } catch (error) {if (pending === current && error.status >= 400 && error.status < 500) pending = null;throw error;}
  }
  function setBusy(value) { busy = value; for (const id of ['connect','refresh','logout','start','seal','save','reveal','exposure','instructions','export']) el(id).disabled = value || (id !== 'connect' && !csrf); }
  async function showImage(blob) { resetImage(); imageUrl = URL.createObjectURL(blob); el('preview').src = imageUrl; }
  async function draw(next) {
    state = next;
    resetImage(); el('viewed').checked = false; el('decision').value = '';
    for (const box of document.querySelectorAll('#rules input')) box.checked = false;
    el('work').hidden = !state.item_id;
    el('start').hidden = !state.can_start; el('seal').hidden = !state.can_seal;
    el('export').hidden = state.phase !== 'complete';
    el('progress').textContent = `${state.phase} · ${state.completed}/${state.total} responses`;
    el('prior').hidden = !state.human_passes;
    el('prior').textContent = state.human_passes ? 'Prior human passes (adjudication only): ' + state.human_passes.map(x => x.label || (x.ambiguous ? 'ambiguous' : 'skipped')).join(' / ') : '';
    const adjudication = state.phase === 'adjudication';
    for (const option of el('decision').options) {
      if (['ambiguous','skip'].includes(option.value)) option.hidden = adjudication;
      if (option.value === 'unresolved') option.hidden = !adjudication;
    }
    el('exposure-item').replaceChildren();
    for (const item of state.item_ids) {const option = document.createElement('option'); option.value = item; option.textContent = item; el('exposure-item').append(option);}
    if (state.item_id) el('exposure-item').value = state.item_id;
    el('exposure-at').value = state.server_time;
    let text = state.phase === 'waiting' ? `First pass sealed. Second pass unlocks at ${state.pass2_ready_at}.` : state.phase === 'complete' ? 'Final practice labels sealed. The protected export is available.' : 'Practice session ready. Responses are saved locally.';
    if (state.invalid_current) text += ' This item has early score exposure; it must stay null (skip or unresolved).';
    message(text);
    if (state.item_id) {
      el('item').textContent = state.item_id;
      await showImage(await command('preview', {item_id: state.item_id}, true));
    }
  }
  async function action(fn) {
    if (busy) return;
    const version = epoch;
    setBusy(true);
    try {
      await fn();
    } catch (error) {
      if (version === epoch) {
        if (error.status === 403 && error.message === 'SESSION_REQUIRED') clearSession();
        message(error.message + (pending ? ' Retry the same action if its result was lost.' : ''), true);
      }
    } finally {
      if (version === epoch) setBusy(false);
    }
  }
  el('connect').addEventListener('click', () => action(async () => {
    const session = await request('/session', {method: 'POST', headers: {'X-Label-Bootstrap':'1'}, body:'{}'});
    csrf = session.csrf; pending = null;
    await draw(await request('/api/state'));
  }));
  el('refresh').addEventListener('click', () => action(async () => {pending = null; await draw(await request('/api/state'));}));
  for (const kind of ['start','seal']) el(kind).addEventListener('click', () => action(async () => {await draw(await command(kind, {}));}));
  el('reveal').addEventListener('click', () => action(async () => {if (state?.item_id) await showImage(await command('reveal', {item_id:state.item_id}, true));}));
  el('save').addEventListener('click', () => action(async () => {
    const choice = el('decision').value;
    if (!choice) throw new Error('Choose a decision first.');
    const label = ['ALLOW','VIOLATION'].includes(choice) ? choice : null;
    const reference = label ? rules() : [];
    if (label && !reference.length) throw new Error('Select the applicable policy rule.');
    if (choice !== 'skip' && choice !== 'unresolved' && !el('viewed').checked) throw new Error('Reveal and finish viewing the whole image first.');
    let payload = {item_id:state.item_id,label,policy_rule:reference,viewing_complete:el('viewed').checked};
    const kind = state.phase === 'adjudication' ? 'adjudicate' : 'record';
    if (kind === 'record') payload = {...payload,ambiguous:choice === 'ambiguous',skipped:choice === 'skip',viewing_complete:choice === 'skip' ? false : el('viewed').checked};
    await draw(await command(kind, payload));
  }));
  el('exposure').addEventListener('click', () => action(async () => {await draw(await command('exposure', {item_id:el('exposure-item').value,occurred_at:el('exposure-at').value.trim()}));}));
  el('instructions').addEventListener('click', () => action(async () => {const text = await request('/api/instructions');el('instruction-text').textContent = text.policy + '\n\n' + text.guide;el('instruction-text').hidden = false;}));
  el('export').addEventListener('click', () => action(async () => {
    const blob = await request('/api/export', {}, true);
    const url = URL.createObjectURL(blob), anchor = document.createElement('a');
    anchor.href = url;anchor.download = 'airlock-fixture-practice-export.json';anchor.click();URL.revokeObjectURL(url);
  }));
  el('logout').addEventListener('click', () => action(async () => {
    await request('/logout', {method:'POST',body:'{}'});clearSession();message('Practice session closed. Saved records remain local.');
  }));
  window.addEventListener('pagehide', clearSession);
})();
