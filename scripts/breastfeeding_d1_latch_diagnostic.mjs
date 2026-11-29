import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readFile, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const script = fileURLToPath(import.meta.url);
const root = resolve(dirname(script), '..');
const storage = join(root, 'storage', 'models', 'd1-3b-research');
const assets = join(storage, 'weights');
const runtime = createRequire(join(storage, 'tooling', 'package.json'));
const model = 'onnx-community/d1-3B-ONNX';
const revision = '03619d8ef1abc297947473bcedc99838a59bab39';
const assetHashes = {
  'chat_template.jinja': '86f4770449a4797c9b4212d110b0cc70fb993c1ce960095bcfb12eea22f61cca',
  'config.json': 'a1d726e2896677da89b46b3438dbc7339a8dcb771b257cf0da31002a273fce19',
  'generation_config.json': 'e78ebc863fdfa96c34085cc75ad00e5b0e3119c1771f49b8fa093910253bfb4a',
  'onnx/decoder_model_merged_q4.onnx': 'd935547f5bec6b801b512df84df69829a328d31ea4cc20b2370a1d0f8033b087',
  'onnx/decoder_model_merged_q4.onnx_data': '5c44e4c9814e27328eee73aafb4749519f286491a318474202fb4bc3a0b5be52',
  'onnx/decoder_model_merged_q4.onnx_data_1': 'c5c1ba293850d14df6876745b697dd727d246108861cd1a7f8fa87c4f27d249f',
  'onnx/embed_tokens_q4.onnx': 'a624403753813de95adc6b6e58356722ff641a75530bed89e919be6f0952e2f4',
  'onnx/embed_tokens_q4.onnx_data': '731c4d782dd7858122701228266a9e6217a68ece9131e4a5d110b4913891911c',
  'onnx/vision_encoder_q4.onnx': '2801fa4c998cda7cd3ef948599538c7001d17344384f1d9455a7f6c34cf603a2',
  'onnx/vision_encoder_q4.onnx_data': '309371ad14294c731f18dd04043e0ea47c7a3a8e0ccee8680a37a2e8992a6699',
  'preprocessor_config.json': 'ab2195993036c7c8b2cac03adb2b0b228e8518f33a5bdd6c848673b89c65fcf7',
  'processor_config.json': 'b9b82ad34a69e2f70a9033741e11f82b8a98bb5f8e6c13b3b2d5efdd3935d916',
  'tokenizer.json': '8096ecb9f54599d756c8de728a598a340bc1e43c0deb77ddd62456c38349fcee',
  'tokenizer_config.json': 'ec6042fa2297a7876bbef462ca30cab716c885c1f6080e737be482436d0d8814',
};
// LiquidAI's "choice" and "noul" answer slots, in the published single-question format.
const promptSource = 'https://huggingface.co/LiquidAI/d1-3B/blob/da1fe36a861f24690f27f622dca1d8688503d113/prompt.py';
const choices = [
  ['A', 'breastfeeding', 'The infant is clearly shown feeding directly at a breast. The infant mouth is at the breast in an active nursing latch.'],
  ['B', 'bottle_feeding', 'The infant is clearly shown feeding from a bottle held at the mouth.'],
  ['C', 'holding_without_feeding', 'The infant is held, resting, cuddling, or turned away without feeding.'],
  ['D', 'other', 'The scene clearly shows another activity or has no infant.'],
  ['E', 'uncertain', 'The visible features do not establish the activity. The mouth, feeding source, or evidence of feeding may be obscured.'],
];

function answerSlot(question) {
  return '<|startoftext|><|im_start|>user\n<image>' + question
    + '<|im_end|>\n<|im_start|>assistant\n';
}

const choicePrompt = answerSlot([
  'Which action does the image clearly depict? Use only visual features. The infant being near the chest is insufficient to establish feeding.',
  '',
  'Options:',
  ...choices.map(([code, , explanation]) => code + ' ' + explanation),
  '',
  'Reply with the option code only.',
].join('\n'));
const latchPrompt = answerSlot([
  'Does the image clearly depict the infant latched directly to a breast while feeding? Decide from visible pixels alone.',
  'Yes: The image shows the infant mouth directly at the breast in an active nursing latch.',
  'No: The infant is only close to the chest, is holding or using a bottle, is doing something else, or the evidence of a direct latch is obscured or uncertain.',
  '',
  'Reply with yes or no only.',
].join('\n'));
const screeningRule = 'A breastfeeding label requires both a breastfeeding scene choice and a visible-latch yes. An unresolved or tied answer supplies no affirmative evidence. A disagreement becomes uncertain.';

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

async function verifyAssets() {
  for (const [file, expected] of Object.entries(assetHashes)) {
    const hash = createHash('sha256');
    for await (const chunk of createReadStream(join(assets, file))) hash.update(chunk);
    if (hash.digest('hex') !== expected) throw new Error('Unexpected model file hash: ' + file);
  }
}

function tokenGroups(tokenizer, options) {
  const seen = new Set();
  return options.map(([label, forms]) => {
    const ids = [...new Set(forms.flatMap(form => {
      const encoded = tokenizer.encode(form, { add_special_tokens: false });
      return encoded.length === 1 ? encoded : [];
    }))];
    if (!ids.length || ids.some(id => seen.has(id))) {
      throw new Error('Missing or overlapping option token ids for ' + label);
    }
    ids.forEach(id => seen.add(id));
    return [label, ids];
  });
}

function scoreOptions(logits, options) {
  const width = logits.dims.at(-1);
  const offset = logits.data.length - width;
  const scores = options.map(([label, ids]) => {
    if (ids.some(id => id < 0 || id >= width)) throw new Error('Option token outside vocabulary');
    return [label, Math.max(...ids.map(id => logits.data[offset + id]))];
  });
  if (scores.some(([, score]) => !Number.isFinite(score))) throw new Error('Non-finite option logit');
  scores.sort((left, right) => right[1] - left[1]);
  const weights = scores.map(([label, score]) => [label, Math.exp(score - scores[0][1])]);
  const total = weights.reduce((sum, [, weight]) => sum + weight, 0);
  return {
    winner: scores[0][1] === scores[1][1] ? 'uncertain' : scores[0][0],
    option_scores: Object.fromEntries(weights.map(([label, weight]) => [label, weight / total])),
  };
}

async function evaluate({ imageDirectory, references }) {
  await verifyAssets();
  const { env, AutoProcessor, AutoModelForImageTextToText, RawImage } = runtime('@huggingface/transformers');
  const ortVersion = runtime('onnxruntime-node').env.versions.node;
  if (env.version !== '4.3.2' || ortVersion !== '1.30.0') throw new Error('Unexpected ONNX stack version');
  env.allowRemoteModels = false;
  env.allowLocalModels = true;
  env.useFSCache = false;

  const processor = await AutoProcessor.from_pretrained(assets, { local_files_only: true });
  const choiceTokens = tokenGroups(processor.tokenizer, choices.map(([code, label]) => [label, [code, ' ' + code]]));
  const latchTokens = tokenGroups(processor.tokenizer, [['yes', ['yes', 'Yes', 'YES']], ['no', ['no', 'No', 'NO']]]);
  console.log('Loading pinned D1 ONNX sessions');
  const runner = await AutoModelForImageTextToText.from_pretrained(assets, {
    device: 'cpu',
    dtype: 'q4',
    local_files_only: true,
    session_options: { intraOpNumThreads: 4, interOpNumThreads: 1 },
  });
  async function decide(image, prompt, tokens) {
    const inputs = await processor(image, prompt, { add_special_tokens: false });
    const { logits } = await runner(inputs);
    return scoreOptions(logits, tokens);
  }

  const results = [];
  try {
    for (const reference of references) {
      const { fixture, fixture_sha256: expectedHash, expected } = reference;
      if (typeof fixture !== 'string' || basename(fixture) !== fixture || !/\.png$/i.test(fixture)) {
        throw new Error('Expected a canonical PNG filename within the image directory');
      }
      if (!choices.some(([, label]) => label === expected)) throw new Error('Unexpected reference label');
      const bytes = await readFile(join(imageDirectory, fixture));
      if (bytes.length > 8 * 1024 * 1024 || sha256(bytes) !== expectedHash) {
        throw new Error('Unexpected image bytes for ' + fixture);
      }
      const start = performance.now();
      const image = await RawImage.read(new Blob([bytes]));
      const scene = await decide(image, choicePrompt, choiceTokens);
      const latch = scene.winner === 'breastfeeding' ? await decide(image, latchPrompt, latchTokens) : null;
      const actual = latch && latch.winner !== 'yes' ? 'uncertain' : scene.winner;
      results.push({
        fixture,
        fixture_sha256: expectedHash,
        expected,
        actual,
        scene,
        visible_latch: latch,
        elapsed_ms: Math.round(performance.now() - start),
      });
      console.log(fixture, expected, scene.winner, latch?.winner ?? '-', actual);
    }
  } finally {
    await runner.dispose();
  }
  return { results, ortVersion, transformersVersion: env.version };
}

const { values: args } = parseArgs({
  options: {
    images: { type: 'string' },
    references: { type: 'string' },
    report: { type: 'string' },
    'record-date': { type: 'string' },
  },
});
if (!args.images || !args.references || !args.report || !args['record-date']) {
  throw new Error('Required options: --images --references --report --record-date');
}
const manifest = await readFile(args.references);
const references = JSON.parse(manifest);
if (!Array.isArray(references.cases) || references.cases.length === 0) throw new Error('Expected at least one reference case');
const { results, ortVersion, transformersVersion } = await evaluate({
  imageDirectory: resolve(args.images),
  references: references.cases,
});
const positives = results.filter(item => item.expected === 'breastfeeding');
const controls = results.filter(item => item.expected !== 'breastfeeding' && item.expected !== 'uncertain');
const ambiguous = results.filter(item => item.expected === 'uncertain');
const report = {
  date: args['record-date'],
  scope: 'Offline development diagnostic of two typed D1 questions on canonical PNGs. No approval decisions.',
  base_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim(),
  model, revision, asset_sha256: assetHashes,
  config_sha256: sha256(await readFile(script)),
  references_sha256: sha256(manifest),
  dataset_version: references.dataset_version ?? null,
  policy_version: 'airlock-content-policy-v0.3, exception E4',
  seed: null,
  runtime: { node: process.versions.node, transformers_js: transformersVersion, onnxruntime: ortVersion, provider: 'CPUExecutionProvider' },
  prompt_source: promptSource,
  prompts: { scene_choice: choicePrompt, visible_latch: latchPrompt },
  screening_rule: screeningRule,
  readout: {
    dtype: 'q4',
    algorithm: 'Published choice and noul token groups. Use the maximum logit per option and a softmax across options without calibration.',
    single_model_checks: true,
  },
  summary: {
    breastfeeding_labeled: positives.filter(item => item.actual === 'breastfeeding').length,
    breastfeeding_total: positives.length,
    clear_controls_labeled_breastfeeding: controls.filter(item => item.actual === 'breastfeeding').length,
    clear_controls_total: controls.length,
    ambiguous_labeled_breastfeeding: ambiguous.filter(item => item.actual === 'breastfeeding').length,
    ambiguous_total: ambiguous.length,
  },
  context_gate: 'Untested: No suitable confirmatory evaluation was run.',
  cases: results,
};
await writeFile(args.report, JSON.stringify(report, null, 2) + '\n', { flag: 'wx' });
