'use strict';

const form = document.getElementById('preview');
const input = document.getElementById('image');
const button = document.getElementById('submit');
const result = document.getElementById('result');
const errors = {
  IMAGE_SIZE_EXCEEDED: 'Choose a JPG or PNG under 8 MiB.',
  IMAGE_UNREADABLE_OR_UNSUPPORTED: 'Choose a valid, static JPG or PNG.',
  IMAGE_DECODE_TIMEOUT: 'This image took too long to open. Try a smaller photo.',
  RESERVED_REVIEW_IMAGE: 'This image is reserved for the second pass.',
  SCENE_PREVIEW_BUSY: 'The preview is busy. Try again in a moment.',
  LOCAL_PREVIEW_ONLY: 'Open the preview directly on this PC and try again.'
};

input.addEventListener('change', () => { result.textContent = ''; });

function finding(title, message) {
  const line = document.createElement('p');
  const heading = document.createElement('strong');
  heading.textContent = title;
  line.append(heading, document.createTextNode(message));
  return line;
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const file = input.files[0];
  if (!file || button.disabled) return;
  if (file.size > 8 * 1024 * 1024) {
    result.textContent = errors.IMAGE_SIZE_EXCEEDED;
    return;
  }
  button.disabled = true;
  input.disabled = true;
  result.textContent = 'Checking image…';
  try {
    const response = await fetch('/v1/scene-preview', {
      method: 'POST',
      cache: 'no-store',
      referrerPolicy: 'same-origin',
      headers: {'Content-Type': 'application/octet-stream', 'X-Airlock-Scene-Preview': '1'},
      body: file
    });
    const data = await response.json();
    if (!response.ok) {
      result.textContent = errors[data.detail] ?? 'Airlock could not check this image. Try again.';
      return;
    }
    if (data.scene_message) {
      result.replaceChildren(
        finding('Scene estimate', data.scene_message),
        finding('Exposure check needs review', data.message)
      );
      return;
    }
    const title = data.exposure === 'possible_exposure'
      ? 'Possible intimate-area exposure'
      : (data.needs_review ? 'Needs review' : 'Scene estimate');
    result.replaceChildren(finding(title, data.message));
  } catch {
    result.textContent = 'The local preview could not be reached. Try again.';
  } finally {
    button.disabled = false;
    input.disabled = false;
  }
});
