import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readFile, stat, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const script = fileURLToPath(import.meta.url);
const root = resolve(dirname(script), '..');
const models = join(root, 'storage', 'models');
const assets = join(models, 'lfm3-vl-2b-research', 'weights');
const runtime = createRequire(join(models, 'd1-3b-research', 'tooling', 'package.json'));
const modelId = 'onnx-community/LFM3-VL-2B-ONNX';
const revision = 'd40cacd75af603679f80574054ab763d3ebd8f3b';
// Hugging Face publishes Git blob IDs for small metadata files and LFS
// SHA-256 digests for the ONNX assets and the tokenizer.
const publishedDigests = {
  LICENSE: '2a513f17eb4b8008fb100349fd2b7551d009fed0',
  'chat_template.jinja': 'd0747b8b5fc99eaecfe02a04eefcff75eb181334',
  'config.json': '38d5364595c0f10b544fb6fc541329eb13e0eb5a',
  'generation_config.json': '53eb5506081689943b64dcde4fbfcc41043aa87a',
  'preprocessor_config.json': '8e6a50ef49667756809c1ab534e0229c4a0d3ecd',
  'processor_config.json': '1f38b9a150b604c3270dbfb883b6902a5763d3da',
  'tokenizer_config.json': '866e94bbec52dd11c364de59b0475364e5395e51',
  'tokenizer.json': 'a39eed58008cbcbc09e5b629b81338a654269c64cd13348aaa6090f4db75c7e7',
  'onnx/decoder_model_merged_q4.onnx': 'e6c0d4eb929e0a20762cc951e2d466073fb4a18f8c7a8b70bba3b86aced58b87',
  'onnx/decoder_model_merged_q4.onnx_data': '7ed63d289c4642257ea928e7331b2156722199bd19b1324702b65cc07986d7ba',
  'onnx/embed_tokens_q4.onnx': '71de1281361bfe1ee6584f5e7c572e7df4b7ac2029090ee8077952359ba2dc5b',
  'onnx/embed_tokens_q4.onnx_data': '1c29fccd5b4e20d954fec6c9f8016a020c9db3ad5664d12e95adab66ba10102f',
  'onnx/vision_encoder_q4.onnx': 'c14eff5a2e8c55e678764c37369df16b0163768802c009ad6897d28c9198068b',
  'onnx/vision_encoder_q4.onnx_data': '6cebb68e1a2e7765d5a8ff9833e6b581b594662a2ebf3e0fdc50f1f36e42ca00',
};
const labels = {
  A: 'breastfeeding',
  B: 'bottle_feeding',
  C: 'holding_without_feeding',
  D: 'other',
  E: 'uncertain',
};
const prompt = [
  'Classify the clearly visible activity in the image. Use the image only.',
  'A. Breastfeeding: the infant is visibly nursing directly at the breast.',
  'B. Bottle-feeding: the infant is visibly feeding from a bottle at the mouth.',
  'C. Holding without feeding: the infant is held, cuddling, or resting with no visible feeding.',
  'D. Other: the image clearly shows a different activity or no infant.',
  'E. Uncertain: the visible scene does not establish which activity is happening.',
  'Being near a breast or in a nursing position is insufficient to establish breastfeeding.',
  'Reply with exactly one letter: A, B, C, D, or E.',
].join('\n');
const generation = { do_sample: false, max_new_tokens: 4 };
const sessionOptions = { intraOpNumThreads: 4, interOpNumThreads: 1 };

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

async function verifyAssets() {
  const verified = {};
  for (const [file, expected] of Object.entries(publishedDigests)) {
    const path = join(assets, file);
    const hash = createHash('sha256');
    const gitHash = expected.length === 40
      ? createHash('sha1').update('blob ' + (await stat(path)).size + '\0')
      : undefined;
    for await (const chunk of createReadStream(path)) {
      hash.update(chunk);
      gitHash?.update(chunk);
    }
    const actual = hash.digest('hex');
    if ((gitHash?.digest('hex') ?? actual) !== expected) {
      throw new Error('Unexpected published asset digest: ' + file);
    }
    verified[file] = actual;
  }
  return verified;
}

async function run(imageDirectory, references) {
  const { env, AutoModelForImageTextToText, AutoProcessor, RawImage } = runtime('@huggingface/transformers');
  const ortVersion = runtime('onnxruntime-node').env.versions.node;
  if (env.version !== '4.3.2' || ortVersion !== '1.30.0') throw new Error('Unexpected ONNX stack version');
  env.allowRemoteModels = false;
  env.allowLocalModels = true;
  env.useFSCache = false;
  const assetHashes = await verifyAssets();
  const processor = await AutoProcessor.from_pretrained(assets, { local_files_only: true });
  const formatted = processor.apply_chat_template([{
    role: 'user',
    content: [{ type: 'image' }, { type: 'text', text: prompt }],
  }], { add_generation_prompt: true, enable_thinking: false });
  console.log('Loading pinned LFM3-VL ONNX sessions');
  const model = await AutoModelForImageTextToText.from_pretrained(assets, {
    device: 'cpu',
    dtype: 'q4',
    local_files_only: true,
    session_options: sessionOptions,
  });
  const cases = [];
  try {
    for (const { fixture, fixture_sha256: expectedHash, expected } of references) {
      if (typeof fixture !== 'string' || basename(fixture) !== fixture || !/\.png$/i.test(fixture)) {
        throw new Error('Expected a canonical PNG filename within the image directory');
      }
      if (!Object.values(labels).includes(expected)) throw new Error('Unexpected reference label');
      const bytes = await readFile(join(imageDirectory, fixture));
      if (bytes.length > 8 * 1024 * 1024 || sha256(bytes) !== expectedHash) {
        throw new Error('Unexpected fixture bytes: ' + fixture);
      }
      const start = performance.now();
      const image = await RawImage.read(new Blob([bytes]));
      const inputs = await processor(image, formatted, { add_special_tokens: false });
      const output = await model.generate({ ...inputs, ...generation });
      const generated = output.slice(null, [inputs.input_ids.dims.at(-1), null]);
      const answer = processor.batch_decode(generated, { skip_special_tokens: true })[0].trim();
      const letter = /^([A-E])\.?$/.exec(answer)?.[1];
      const actual = labels[letter] ?? 'uncertain';
      cases.push({
        fixture,
        fixture_sha256: expectedHash,
        expected,
        actual,
        answer,
        elapsed_ms: Math.round(performance.now() - start),
      });
      console.log(fixture, expected, actual);
    }
  } finally {
    await model.dispose();
  }
  return { cases, assetHashes, ortVersion, transformersVersion: env.version };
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
if (!Array.isArray(references.cases) || references.cases.length === 0) {
  throw new Error('Expected at least one reference case');
}
const { cases, assetHashes, ortVersion, transformersVersion } = await run(
  resolve(args.images), references.cases,
);
const positive = cases.filter(item => item.expected === 'breastfeeding');
const control = cases.filter(item => !['breastfeeding', 'uncertain'].includes(item.expected));
const unclear = cases.filter(item => item.expected === 'uncertain');
const predictedBreastfeeding = items => items.filter(item => item.actual === 'breastfeeding').length;
const report = {
  date: args['record-date'],
  scope: 'Offline development diagnostic on upload-normalized PNGs. No approval decisions.',
  base_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim(),
  model: modelId,
  revision,
  asset_sha256: assetHashes,
  config_sha256: sha256(await readFile(script)),
  references_sha256: sha256(manifest),
  dataset_version: references.dataset_version ?? null,
  policy_version: 'airlock-content-policy-v0.3, exception E4',
  seed: null,
  runtime: {
    node: process.versions.node,
    transformers_js: transformersVersion,
    onnxruntime: ortVersion,
    provider: 'CPUExecutionProvider',
  },
  prompt,
  readout: { dtype: 'q4', enable_thinking: false, generation, session_options: sessionOptions },
  summary: {
    breastfeeding_labeled: predictedBreastfeeding(positive),
    breastfeeding_total: positive.length,
    clear_controls_labeled_breastfeeding: predictedBreastfeeding(control),
    clear_controls_total: control.length,
    ambiguous_labeled_breastfeeding: predictedBreastfeeding(unclear),
    ambiguous_total: unclear.length,
  },
  context_gate: 'Untested: No suitable confirmatory evaluation was run.',
  cases,
};
await writeFile(args.report, JSON.stringify(report, null, 2) + '\n', { flag: 'wx' });
