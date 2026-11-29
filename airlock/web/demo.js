'use strict';

const $ = id => document.getElementById(id);
const experimental = document.documentElement?.dataset.mode === 'experimental_local';
const exposureMode = experimental && document.documentElement.dataset.detector === 'exposure';
const imagePilot = document.documentElement?.dataset.imagePilot === 'true';
const localAuthor = imagePilot && document.documentElement.dataset.localAuthor === 'true';
const autoExposure = imagePilot && document.documentElement.dataset.autoExposure === 'true';
const scanPending = new Set(['RECEIVED', 'QUARANTINED', 'SCANNING']);
const predictionLabels = new Map(exposureMode ? [
  ['possible_exposure', 'Possible intimate-area exposure'],
  ['no_exposure_detected', 'No intimate-area exposure detected'],
  ['uncertain', 'Intimate-area exposure uncertain']
] : [
  ['normal', 'Normal'],
  ['nsfw', 'Possible NSFW'],
  ['uncertain', 'Uncertain']
]);
const exposureDecisionReasons = new Map([
  ['EXPOSURE_NOT_DETECTED', 'The scan found no intimate-area exposure.'],
  ['EXPOSURE_BELOW_REVIEW_THRESHOLD', 'The exposure signal was below the review threshold.'],
  ['EXPOSURE_DETECTED', 'The scan flagged possible genital, anal, or buttock exposure.'],
  ['EXPOSURE_BREAST_ONLY_REVIEW', 'The scan found possible breast exposure. A reviewer will check the context, including whether the breastfeeding exception applies.'],
  ['EXPOSURE_UNCERTAIN', 'The scan was inconclusive. A reviewer will check the image.']
]);
const decisionReasons = new Map([
  ['BREASTFEEDING_EXCEPTION', 'A reviewer confirmed breastfeeding.'],
  ['LOCAL_DETECTOR_TIMEOUT', 'The scan took too long.'],
  ['SCAN_TIMEOUT', 'The scan took too long.'],
  ['LOCAL_DETECTOR_ERROR', 'The scan could not finish.'],
  ['DETECTOR_ERROR', 'The scan could not finish.'],
  ['LOCAL_DETECTOR_BUSY', 'The scan was busy processing another image.'],
  ['WORKER_INTERRUPTED', 'The scan was interrupted.'],
  ['CONFIG_ERROR', 'The scan could not run with the current settings.'],
  ['CONFIG_MISMATCH', 'The scan settings changed after the upload.'],
  ['STORAGE_INTEGRITY_ERROR', 'Airlock could not verify the stored upload.'],
  ['MEDIA_PREPROCESSING_ERROR', 'Airlock could not prepare the media for scanning.'],
  ['APPEAL_PENDING', 'An appeal is waiting for review.'],
  ['POST_PUBLICATION_REMOVAL', 'A follow-up scan removed the image after publication.'],
  ['UNDER_REVIEW', 'This image is waiting for review.'],
  ['MOCK_APPROVE', 'The selected demo scenario simulated approval.'],
  ['MOCK_REJECT', 'The selected demo scenario simulated rejection.'],
  ['MOCK_UNCERTAIN', 'The selected demo scenario sent the image to review.'],
  ['SCAN_PENDING', 'The scan is still pending.']
]);
const pollIntervalMs = 500;
const pollDeadlineMs = 30000;
const statusTimeoutMs = 5000;
const statusRequests = new Set();
let token = '', epoch = 0, pending = null;
const authorRequestOptions = () => ({
  cache: 'no-store',
  credentials: 'omit',
  ...(localAuthor ? {referrerPolicy: 'same-origin'} : {}),
  headers: localAuthor ? {'X-Airlock-Local-Author': '1'} : {Authorization: 'Bearer ' + token}
});

if (experimental) {
  $('scenario-label').hidden = true;
  $('scenario').value = 'hold';
  $('demo-title').textContent = exposureMode ? 'Check an image for visible exposure' : 'Classify an image';
  $('mode-description').textContent = exposureMode
    ? 'The local demo approves when it detects no intimate-area exposure and rejects when it detects exposure outside the breast area. Breast exposure alone, uncertain scans and failed scans stay on HOLD. Approval keeps the image private in this demo.'
    : 'Upload an image to get an automatic prediction from the local model. Publication stays on HOLD pending review.';
  $('image-description').textContent = 'Choose a JPG or PNG you own or have permission to process. Maximum 8 MiB / 16 megapixels. Metadata is stripped and a resized PNG is retained for this temporary session. Leave the selection empty to classify the bundled blue image.';
  $('review-description').textContent = exposureMode
    ? 'A reviewer can check possible breast exposure for breastfeeding and review uncertain findings.'
    : 'Human review is available for publication decisions.';
  $('submissions-title').textContent = 'Image predictions';
  $('submissions-description').textContent = 'Use Check status to refresh a prediction or see a later review decision.';
}

if (imagePilot) {
  document.title = 'Airlock image moderation';
  $('demo-title').textContent = 'Check an image';
  $('mode-description').textContent = autoExposure
    ? 'Images stay private. Airlock scans for exposure and approves, rejects, or sends the image to review.'
    : 'Images stay private. A reviewer makes the moderation decision.';
  $('submissions-title').textContent = 'Submissions';
  $('review-link').href = '/review';
  $('author-header').append($('review-link'));
  $('review-access').hidden = true;
  $('author-session').hidden = localAuthor;
  $('submission-lookup').hidden = false;
  $('demo-operator').hidden = true;
  $('demo-notice').hidden = true;
}

const random = () => Array.from(
  crypto.getRandomValues(new Uint8Array(32)), byte => byte.toString(16).padStart(2, '0')
).join('');

async function checked(response) {
  if (response.ok) return response;
  const data = await response.json();
  const descriptions = {
    IMAGE_UNREADABLE_OR_UNSUPPORTED: imagePilot ? 'Choose a valid, static JPG or PNG.'
      : 'Choose a valid, static JPG or PNG within the limits shown above.',
    IMAGE_SIZE_EXCEEDED: 'The image exceeds the upload size limit.',
    REQUEST_TOO_LARGE: 'The image exceeds the upload size limit.',
    DEMO_IMAGE_QUOTA_EXCEEDED: 'This temporary session has reached its image limit. Restart the demo for a fresh session.',
    IMAGE_PILOT_STORAGE_FULL: 'Airlock has reached its storage limit. Try again after the storage capacity is increased.',
    IMAGE_DECODER_BUSY: 'Another image is being processed. Retry this upload shortly.',
    IMAGE_DECODER_UNAVAILABLE: 'The image decoder is unavailable. Try again shortly.',
    IMAGE_DECODE_TIMEOUT: 'Processing took too long. Try a smaller image.'
  };
  const message = localAuthor && response.status === 401
    ? 'Local author access is unavailable. Reload Airlock and try again.'
    : descriptions[data.detail] || data.detail || 'Request failed';
  const error = new Error(message);
  error.status = response.status;
  error.code = data.detail;
  throw error;
}

async function readStatus(id, timeoutMs) {
  const options = authorRequestOptions();
  const url = '/v1/submissions/' + encodeURIComponent(id);
  if (!experimental) return (await checked(await fetch(url, options))).json();

  const controller = new AbortController();
  statusRequests.add(controller);
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await checked(await fetch(url, {...options, signal: controller.signal}));
    return await response.json();
  } finally {
    clearTimeout(timeout);
    statusRequests.delete(controller);
  }
}

function decisionReason(item, modelLabel) {
  const code = item.reason_codes?.[0];
  if (code === 'HUMAN_DECISION' || code === 'HUMAN_APPEAL_DECISION') {
    const appeal = code === 'HUMAN_APPEAL_DECISION' ? ' after an appeal' : '';
    if (item.state === 'REJECTED') return 'A reviewer rejected this image' + appeal + '.';
    if (item.state === 'APPROVED' || item.state === 'PUBLISHED') {
      return 'A reviewer approved this image' + appeal + '.';
    }
  }
  if (code === 'LOCAL_SCORES_UNVALIDATED') {
    if (exposureMode && modelLabel === 'possible_exposure') {
      return 'The scan flagged possible exposure. A reviewer will check the image.';
    }
    if (exposureMode && modelLabel === 'uncertain') return 'The scan could not make a clear finding.';
    return 'The scan result needs a reviewer’s decision.';
  }
  return exposureDecisionReasons.get(code) ?? decisionReasons.get(code) ?? 'No decision reason is available.';
}

function showPrediction(item, prediction, output) {
  const result = item.simulation === false ? item.detector_prediction : null;
  const label = predictionLabels.get(result?.label);
  const confirmedByReviewer = item.reason_codes?.includes('BREASTFEEDING_EXCEPTION');
  if (imagePilot) {
    if (scanPending.has(item.state)) {
      prediction.textContent = 'Scanning…';
      output.textContent = '';
      return;
    }
    const breastfeeding = item.state === 'APPROVED' && confirmedByReviewer;
    const states = {HELD: 'Held', APPROVED: 'Approved', REJECTED: 'Rejected'};
    prediction.textContent = breastfeeding ? 'Approved: breastfeeding' : (states[item.state] ?? item.state);
    const code = item.reason_codes?.[0];
    const reason = code === 'LOCAL_SCORES_UNVALIDATED' ? 'Waiting for a reviewer.' : decisionReason(item);
    const showScan = label && !breastfeeding && !exposureDecisionReasons.has(code);
    output.textContent = [reason, showScan ? 'Scan: ' + label : null]
      .filter(Boolean).join('\n');
    return;
  }
  const referenceMatch = item.approval_context === 'breastfeeding_reference';
  const status = 'Workflow status ' + item.state;
  const reason = 'Reason: ' + decisionReason(item, label ? result.label : undefined);
  if (exposureMode && item.state === 'APPROVED' && (referenceMatch || confirmedByReviewer)) {
    prediction.textContent = 'Approved: breastfeeding';
    output.textContent = status + ' | ' + (referenceMatch
      ? 'Reason: Matches the confirmed breastfeeding reference.'
      : reason);
    return;
  }
  if (label) {
    const score = result.score;
    prediction.textContent = 'Model prediction: ' + label;
    output.textContent = [
      Number.isFinite(score) && score >= 0 && score <= 1
        ? 'Uncalibrated model score ' + score.toFixed(3)
        : null,
      status,
      reason,
      result.label === 'no_exposure_detected'
        ? 'The scan can miss exposure and covers only this part of the content policy.'
        : null,
      result.label === 'nsfw'
        ? 'Airlock’s exposure rule looks for exposed female breasts, genitals, anus, or bare buttocks. Clothing that conceals them, including swimwear, does not count as exposure.'
        : null
    ].filter(Boolean).join(' | ');
  } else if (scanPending.has(item.state)) {
    prediction.textContent = 'Classifying image…';
    output.textContent = '';
  } else {
    prediction.textContent = 'Model prediction unavailable';
    output.textContent = status + ' | ' + reason;
  }
}

async function refreshStatus(id, version, output, prediction) {
  const item = await readStatus(id, statusTimeoutMs);
  if (version !== epoch) return item;
  if (experimental) {
    showPrediction(item, prediction, output);
  } else {
    const media = await fetch('/v1/published/' + encodeURIComponent(id) + '/media', {
      cache: 'no-store', credentials: 'omit'
    });
    if (version === epoch) {
      output.textContent = item.state + ' | Reason: ' + decisionReason(item) + ' | public media HTTP ' + media.status;
    }
  }
  return item;
}

async function pollPrediction(id, version, prediction, output, update) {
  const deadline = performance.now() + pollDeadlineMs;
  for (let attempt = 0; attempt < Math.ceil(pollDeadlineMs / pollIntervalMs); attempt++) {
    if (version !== epoch) return;
    const remaining = deadline - performance.now();
    if (remaining <= 0) break;
    try {
      const item = await readStatus(id, Math.min(statusTimeoutMs, remaining));
      if (version !== epoch) return;
      update(item);
      showPrediction(item, prediction, output);
      if (!scanPending.has(item.state)) return;
    } catch (error) {
      if (version !== epoch) return;
      if (error.status >= 400 && error.status < 500 && error.status !== 408) {
        prediction.textContent = 'Model prediction unavailable';
        output.textContent = localAuthor && error.status === 401 ? error.message : 'Check status to try again.';
        return;
      }
    }
    const delay = Math.min(pollIntervalMs, deadline - performance.now());
    if (delay <= 0) break;
    await new Promise(resolve => setTimeout(resolve, delay));
  }
  if (version === epoch) {
    prediction.textContent = 'Still waiting for a prediction';
    output.textContent = 'Check status to refresh the result.';
  }
}

async function uploadRequest() {
  const selected = $('image-file').files?.[0];
  if (selected) {
    return {
      url: imagePilot ? '/v1/images/submissions'
        : '/v1/images/submissions?scenario=' + encodeURIComponent($('scenario').value),
      body: selected, key: random(), headers: {'Content-Type': 'application/octet-stream'}
    };
  }
  if (imagePilot) throw new Error('Choose a JPG or PNG to upload.');
  const fixture = await checked(await fetch('/demo/fixture', {cache: 'no-store', credentials: 'omit'}));
  const file = await fixture.blob();
  const form = new FormData();
  form.append('scenario', $('scenario').value);
  form.append('file', file, 'color-blue.ppm');
  return {url: '/v1/submissions', body: form, key: random(), headers: {}};
}

function requireAuthorCredential() {
  if (token) return;
  const credential = $('author-credential');
  if (!credential.value) throw new Error('Enter your author credential.');
  token = credential.value;
  credential.value = '';
  credential.disabled = true;
  $('author-credential-label').hidden = true;
  $('author-logout').hidden = false;
}

function attachSubmission(item, version) {
  const li = document.createElement('li');
  const label = document.createElement('p');
  const prediction = document.createElement('strong');
  const output = document.createElement('p');
  const button = document.createElement('button');
  const appeal = document.createElement('button');
  const training = document.createElement('a');
  training.textContent = 'Label image';
  training.className = 'training-shortcut';
  training.href = '/review#label=' + encodeURIComponent(item.id);
  training.target = '_blank';
  training.rel = 'noopener noreferrer';

  label.textContent = 'Submission ' + item.id;
  button.textContent = 'Check status';
  let current = item, appealPending = null;
  const sync = () => {
    appeal.hidden = !(appealPending || current.appeal?.available);
    appeal.textContent = appealPending ? 'Retry appeal' : 'Appeal rejection';
    training.hidden = !(localAuthor && current.state === 'APPROVED' &&
      ['EXPOSURE_NOT_DETECTED', 'EXPOSURE_BELOW_REVIEW_THRESHOLD'].includes(current.reason_codes?.[0]));
  };
  const update = next => {
    current = next;
    sync();
  };
  sync();
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      const next = await refreshStatus(item.id, version, output, prediction);
      if (version === epoch) update(next);
    } catch (error) {
      if (version === epoch) output.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  appeal.addEventListener('click', async () => {
    appeal.disabled = true;
    button.disabled = true;
    try {
      if (!appealPending) {
        if (!current.appeal?.available) throw new Error('Check status before requesting an appeal.');
        appealPending = {
          key: random(),
          body: JSON.stringify({
            base_decision_id: current.appeal.base_decision_id,
            revision: current.appeal.revision
          })
        };
      }
      const options = authorRequestOptions();
      const response = await checked(await fetch('/v1/submissions/' + encodeURIComponent(item.id) + '/appeals', {
        ...options,
        method: 'POST',
        headers: {
          ...options.headers,
          'Idempotency-Key': appealPending.key,
          'Content-Type': 'application/json'
        },
        body: appealPending.body
      }));
      await response.json();
      if (version !== epoch) return;
      appealPending = null;
      const next = await refreshStatus(item.id, version, output, prediction);
      if (version === epoch) update(next);
    } catch (error) {
      if (version === epoch) {
        if (error.status >= 400 && error.status < 500 && error.status !== 408) appealPending = null;
        output.textContent = error.message + (appealPending ? ' Retry this same appeal to recover its result.' : '');
      }
    } finally {
      if (version === epoch) {
        sync();
        appeal.disabled = false;
        button.disabled = false;
      }
    }
  });

  li.append(label);
  if (experimental) {
    prediction.className = 'model-prediction';
    prediction.setAttribute('aria-live', 'polite');
    li.append(prediction);
  }
  li.append(output, button, appeal);
  if (localAuthor) li.append(training);
  $('uploads').append(li);
  if (experimental) {
    showPrediction(item, prediction, output);
    if (scanPending.has(item.state)) {
      button.disabled = true;
      return pollPrediction(item.id, version, prediction, output, update)
        .finally(() => { button.disabled = false; });
    }
  } else {
    output.textContent = item.state + ' | check status after processing/review.';
  }
}

$('upload').addEventListener('click', async () => {
  const version = epoch;
  $('upload').disabled = true;
  try {
    if (!localAuthor && !token) {
      if (imagePilot) {
        requireAuthorCredential();
      } else {
        const session = await checked(await fetch('/demo/session/author', {
          headers: {'X-Airlock-Demo': '1'}, cache: 'no-store', credentials: 'omit'
        }));
        const data = await session.json();
        if (version !== epoch) return;
        token = data.token;
      }
    }
    if (!pending) {
      const request = await uploadRequest();
      if (version !== epoch) return;
      pending = request;
    }
    const options = authorRequestOptions();
    const response = await checked(await fetch(pending.url, {
      ...options,
      method: 'POST',
      headers: {...options.headers, 'Idempotency-Key': pending.key, ...pending.headers},
      body: pending.body
    }));
    const item = await response.json();
    if (version !== epoch) return;
    pending = null;
    $('message').textContent = imagePilot ? '' : experimental ? 'Image uploaded.' : 'Uploaded. Open the reviewer for a held item.';
    await attachSubmission(item, version);
  } catch (error) {
    if (version === epoch && imagePilot && !localAuthor && error.status === 401) {
      clearSession();
      $('message').textContent = 'The author credential was rejected. Enter it again.';
    }
    if (version === epoch) {
      if ((error.status >= 400 && error.status < 500) ||
          ['IMAGE_DECODER_BUSY', 'IMAGE_DECODER_UNAVAILABLE', 'IMAGE_DECODE_TIMEOUT',
            'IMAGE_PILOT_STORAGE_FULL'].includes(error.code)) pending = null;
      $('message').textContent = error.message + (pending ? ' Click Retry upload to recover the same request.' : '');
    }
  } finally {
    if (version === epoch) {
      $('upload').disabled = false;
      $('upload').textContent = pending ? 'Retry upload' : 'Upload image';
      $('scenario').disabled = !!pending;
      $('image-file').disabled = !!pending;
    }
  }
});

function clearSession() {
  epoch++;
  token = '';
  pending = null;
  for (const controller of statusRequests) controller.abort();
  $('image-file').value = '';
  $('image-file').disabled = false;
  $('scenario').disabled = false;
  $('upload').disabled = false;
  $('upload').textContent = 'Upload image';
  $('message').textContent = '';
  $('uploads').replaceChildren();
  if (imagePilot) {
    if (!localAuthor) {
      $('author-credential').value = '';
      $('author-credential').disabled = false;
      $('author-credential-label').hidden = false;
      $('author-logout').hidden = true;
    }
    $('submission-id').value = '';
    $('find-submission').disabled = false;
    $('lookup-message').textContent = '';
  }
}

window.addEventListener('pagehide', clearSession);

if (imagePilot) {
  if (!localAuthor) {
    $('author-logout').addEventListener('click', () => {
      clearSession();
      $('message').textContent = 'Author session cleared.';
    });
  }
  $('find-submission').addEventListener('click', async () => {
    const version = epoch;
    $('find-submission').disabled = true;
    $('lookup-message').textContent = '';
    try {
      const id = $('submission-id').value.trim();
      if (!/^[a-f0-9]{32}$/.test(id)) throw new Error('Enter a valid submission ID.');
      if (!localAuthor) requireAuthorCredential();
      const item = await readStatus(id, statusTimeoutMs);
      if (version !== epoch) return;
      $('submission-id').value = '';
      await attachSubmission(item, version);
    } catch (error) {
      if (version !== epoch) return;
      if (!localAuthor && error.status === 401) {
        clearSession();
        $('lookup-message').textContent = 'The author credential was rejected. Enter it again.';
      } else {
        $('lookup-message').textContent = error.status === 404 ? 'Submission unavailable.' : error.message;
      }
    } finally {
      if (version === epoch) $('find-submission').disabled = false;
    }
  });
}
