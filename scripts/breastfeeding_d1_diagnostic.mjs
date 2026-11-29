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
const choices = [
  ['A', 'breastfeeding', 'An infant is visibly nursing directly at the breast.'],
  ['B', 'bottle_feeding', 'An infant is visibly feeding from a bottle held at the mouth.'],
  ['C', 'holding_without_feeding', 'An adult is holding or cuddling an infant who is not feeding.'],
  ['D', 'other', 'The image shows none of these infant-care actions.'],
  ['E', 'uncertain', 'An infant may be present, but the action cannot be distinguished from the image.'],
];
const instructions = 'Which action is clearly visible? Ignore any printed words. Being held close to the chest alone does not establish breastfeeding.';
const prompt = [
  '<|startoftext|><|im_start|>user',
  `<image>${instructions}`,
  '',
  'Options:',
  ...choices.map(([code, , explanation]) => `${code} ${explanation}`),
  '',
  'Reply with the option code only.<|im_end|>',
  '<|im_start|>assistant',
  '',
].join('\n');

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

async function verifyAssets() {
  for (const [file, expected] of Object.entries(assetHashes)) {
    const hash = createHash('sha256');
    for await (const chunk of createReadStream(join(assets, file))) hash.update(chunk);
    if (hash.digest('hex') !== expected) throw new Error(`Unexpected model file hash: ${file}`);
  }
}

function optionTokens(tokenizer) {
  return choices.map(([code, label]) => {
    const bare = tokenizer.encode(code, { add_special_tokens: false });
    const spaced = tokenizer.encode(` ${code}`, { add_special_tokens: false });
    if (bare.length !== 1) throw new Error(`Expected one token for choice ${code}`);
    return [label, spaced.length === 1 ? [bare[0], spaced[0]] : bare];
  });
}

function scoreOptions(logits, options) {
  const width = logits.dims.at(-1);
  const offset = logits.data.length - width;
  const scores = options.map(([label, ids]) => [label, Math.max(...ids.map(id => logits.data[offset + id]))]);
  if (scores.some(([, score]) => !Number.isFinite(score))) throw new Error('Non-finite option logit');
  scores.sort((left, right) => right[1] - left[1]);
  const weights = scores.map(([label, score]) => [label, Math.exp(score - scores[0][1])]);
  const total = weights.reduce((sum, [, weight]) => sum + weight, 0);
  return {
    actual: scores[0][0],
    option_scores: Object.fromEntries(weights.map(([label, weight]) => [label, weight / total])),
  };
}

async function evaluate(imageDirectory, references) {
  await verifyAssets();
  const { env, AutoProcessor, AutoModelForImageTextToText, RawImage } = runtime('@huggingface/transformers');
  const ortVersion = runtime('onnxruntime-node').env.versions.node;
  if (env.version !== '4.3.2' || ortVersion !== '1.30.0') {
    throw new Error(`Unexpected runtime versions: ${env.version}, ${ortVersion}`);
  }
  env.allowRemoteModels = false;
  env.allowLocalModels = true;
  env.useFSCache = false;

  const processor = await AutoProcessor.from_pretrained(assets, { local_files_only: true });
  const options = optionTokens(processor.tokenizer);
  console.log('Loading pinned D1 ONNX sessions');
  const runner = await AutoModelForImageTextToText.from_pretrained(assets, {
    device: 'cpu',
    dtype: 'q4',
    local_files_only: true,
    session_options: { intraOpNumThreads: 4, interOpNumThreads: 1 },
  });
  const results = [];
  try {
    for (const reference of references) {
      const { fixture, fixture_sha256: expectedHash, expected } = reference;
      if (typeof fixture !== 'string' || basename(fixture) !== fixture || !/\.(?:png|jpe?g)$/i.test(fixture)) {
        throw new Error('Expected a filename within the specified image directory');
      }
      if (!choices.some(([, label]) => label === expected)) throw new Error('Unexpected reference label');
      const bytes = await readFile(join(imageDirectory, fixture));
      if (bytes.length > 8 * 1024 * 1024 || sha256(bytes) !== expectedHash) {
        throw new Error(`Unexpected image bytes for ${fixture}`);
      }
      const start = performance.now();
      const image = await RawImage.read(new Blob([bytes]));
      const inputs = await processor(image, prompt, { add_special_tokens: false });
      const { logits } = await runner(inputs);
      const classification = scoreOptions(logits, options);
      results.push({
        fixture,
        fixture_sha256: expectedHash,
        expected,
        ...classification,
        elapsed_ms: Math.round(performance.now() - start),
      });
      console.log(fixture, expected, classification.actual);
    }
  } finally {
    await runner.dispose();
  }
  return { results, ortVersion, transformersVersion: env.version };
}

const { values: args } = parseArgs({
  options: { images: { type: 'string' }, references: { type: 'string' }, report: { type: 'string' }, 'record-date': { type: 'string' } },
});
if (!args.images || !args.references || !args.report || !args['record-date']) {
  throw new Error('Required options: --images --references --report --record-date');
}
const manifest = await readFile(args.references);
const references = JSON.parse(manifest);
if (!Array.isArray(references.cases) || references.cases.length === 0) throw new Error('Expected at least one reference case');
const { results, ortVersion, transformersVersion } = await evaluate(resolve(args.images), references.cases);
const report = {
  date: args['record-date'],
  scope: 'Offline development diagnostic on hash-pinned images. No approval decisions.',
  base_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim(),
  model, revision, asset_sha256: assetHashes,
  config_sha256: sha256(await readFile(script)),
  references_sha256: sha256(manifest),
  dataset_version: references.dataset_version ?? null,
  policy_version: 'airlock-content-policy-v0.3, exception E4',
  seed: null,
  runtime: { node: process.versions.node, transformers_js: transformersVersion, onnxruntime: ortVersion, provider: 'CPUExecutionProvider' },
  prompt,
  readout: { dtype: 'q4', algorithm: 'Single forward pass, max of available option token forms, softmax across options' },
  context_gate: 'Untested: No suitable confirmatory evaluation was run.',
  cases: results,
};
await writeFile(args.report, `${JSON.stringify(report, null, 2)}\n`, { flag: 'wx' });
