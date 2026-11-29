#!/usr/bin/env node
// Offline caption diagnostic. This script does not make Airlock approval decisions.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const MODEL = 'onnx-community/Florence-2-base-ft';
const REVISION = '353633a1e0a9caa00f839ac15980f07f2fb2cf81';
const TASK = '<MORE_DETAILED_CAPTION>';
const DTYPE = 'q8';
const GENERATION = { max_new_tokens: 64, do_sample: false, num_beams: 1 };
const FILENAME = fileURLToPath(import.meta.url);
const ROOT = path.resolve(path.dirname(FILENAME), '..');
const IMAGE_LIMIT = 8 * 1024 * 1024;
const MODEL_FILES = {
  'config.json': '7a5a2355d5d586301cb7ed314d65dcd782d5678137778ff074ae431a31046b37',
  'generation_config.json': '7b8eb17bbd6cf8a07f619ad83ae03881eff05b6b9237bab89005b40e77783c29',
  'preprocessor_config.json': 'c892857e34a7082284983a7717717d39c9bf7e574f1f41d80d4c918c97502efa',
  'tokenizer.json': 'd69dcdb2323e124ac4f800cb9863ddccea0d7bb11e16125e8df3bd60f2f8aeac',
  'tokenizer_config.json': 'd8e64607233cb53b619fb46664f6cad08176c26e0e8735b2d30d888364f19600',
  'onnx/embed_tokens_quantized.onnx': '6b2258db1c8ee9b160576ccde3cd3814d83a2edaed0dd1c6ca9ff3c38fa62214',
  'onnx/vision_encoder_quantized.onnx': '3b79d54f23f666f731549db23cb070c35a979ce19cbd9720e90e67a78dc9768c',
  'onnx/encoder_model_quantized.onnx': 'f4ad7a68f1fb875d3bcf735ea14a7021b7ba7e83baf7cf10289881b4ed6d9b85',
  'onnx/decoder_model_merged_quantized.onnx': 'f22f52f980c33df0efa15932c2f3db6d9d3595ce6387eca938b8cfe23dc4c641',
};

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex');
}

export function captionFinding(caption) {
  const text = caption.toLowerCase().replace(/\s+/g, ' ').trim();
  if (!text) return 'uncertain';

  const infant = /\b(?:baby|babies|infant|infants|newborn|newborns)\b/.test(text);
  const breastfeeding = /\bbreast[- ]?feed(?:ing|s)?\b|\bbreastfed\b|\b(?:suckling|latched)\b.{0,40}\bbreast\b/.test(text);
  const bottle = /\bbottle\b/.test(text);
  const feeding = /\b(?:feeds?|feeding|drink(?:s|ing)?|suck(?:s|ing)?)\b/.test(text);
  const holding = /\b(?:hold(?:s|ing)?|held|cradl(?:e|es|ed|ing)|cuddl(?:e|es|ed|ing))\b/.test(text);
  const qualified = /\b(?:not|no|without|might|maybe|possibly|appears?|seems?)\b.{0,32}\b(?:breast[- ]?feed\w*|breastfed|suckling|latched)\b/.test(text);

  if (breastfeeding) return infant && !bottle && !qualified ? 'breastfeeding' : 'uncertain';
  if (infant && bottle && feeding) return 'bottle_feeding';
  if (infant && holding && !feeding && !bottle) return 'holding_without_feeding';
  if (infant || /\bnurs(?:e|es|ed|ing)\b/.test(text)) return 'uncertain';
  return 'other';
}

async function checkedImages(directory, manifest) {
  if (!Array.isArray(manifest.cases) || manifest.cases.length === 0) {
    throw new Error('The reference manifest has no cases');
  }
  const seen = new Set();
  const cases = [];
  for (const item of manifest.cases) {
    const name = item.fixture;
    if (typeof name !== 'string' || name !== path.basename(name) || !/\.(?:jpe?g|png|webp)$/i.test(name) || seen.has(name)) {
      throw new Error('Each reference must name a distinct local image');
    }
    seen.add(name);
    const input = path.join(directory, name);
    if ((await stat(input)).size > IMAGE_LIMIT) throw new Error(`Oversized fixture: ${name}`);
    const bytes = await readFile(input);
    if (sha256(bytes) !== item.fixture_sha256) throw new Error(`Fixture hash differs: ${name}`);
    cases.push({ name, bytes, expected: item.expected, fixtureHash: item.fixture_sha256 });
  }
  return cases;
}

async function diagnostic(options) {
  const assets = path.resolve(options.assets);
  for (const [filename, expected] of Object.entries(MODEL_FILES)) {
    if (sha256(await readFile(path.join(assets, filename))) !== expected) {
      throw new Error(`Unverified Florence-2 asset: ${filename}`);
    }
  }
  const references = await readFile(options.references);
  const manifest = JSON.parse(references);
  const examples = await checkedImages(options.images, manifest);
  const modules = path.resolve(options.tooling, 'node_modules');
  const runtimePath = path.join(modules, '@huggingface', 'transformers');
  const runtime = JSON.parse(await readFile(path.join(runtimePath, 'package.json')));
  const ort = JSON.parse(await readFile(path.join(modules, 'onnxruntime-node', 'package.json')));
  if (runtime.version !== '3.8.1' || ort.version !== '1.21.0') {
    throw new Error('Unexpected Transformers.js / ONNX Runtime versions');
  }
  const { AutoProcessor, AutoTokenizer, Florence2ForConditionalGeneration, RawImage, env } = await import(
    pathToFileURL(path.join(runtimePath, 'dist', 'transformers.node.mjs')).href
  );
  env.allowRemoteModels = false;
  env.localModelPath = path.dirname(assets) + path.sep;
  env.useFSCache = false;
  const identifier = path.basename(assets);
  const model = await Florence2ForConditionalGeneration.from_pretrained(identifier, {
    dtype: DTYPE, device: 'cpu', local_files_only: true,
  });
  const processor = await AutoProcessor.from_pretrained(identifier, { local_files_only: true });
  const tokenizer = await AutoTokenizer.from_pretrained(identifier, { local_files_only: true });
  const textInputs = tokenizer(processor.construct_prompts(TASK));
  const cases = [];
  for (const example of examples) {
    const started = performance.now();
    const image = await RawImage.fromBlob(new Blob([example.bytes]));
    const visionInputs = await processor(image);
    const sequences = await model.generate({ ...textInputs, ...visionInputs, ...GENERATION });
    const generated = tokenizer.batch_decode(sequences, { skip_special_tokens: false })[0];
    const caption = processor.post_process_generation(generated, TASK, image.size)[TASK];
    if (typeof caption !== 'string') throw new Error(`Missing caption: ${example.name}`);
    const finding = captionFinding(caption);
    cases.push({
      fixture: example.name,
      fixture_sha256: example.fixtureHash,
      expected: example.expected,
      actual: finding,
      caption,
      elapsed_ms: Math.round(performance.now() - started),
    });
    console.log(example.name, example.expected, finding);
  }
  await writeFile(options.report, `${JSON.stringify({
    date: options.date,
    scope: 'Offline development diagnostic; no approval or label-routing decisions',
    base_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim(),
    dataset_version: manifest.dataset_version ?? null,
    policy_version: 'airlock-content-policy-v0.3, exception E4',
    seed: null,
    model: MODEL,
    model_revision: REVISION,
    model_files_sha256: MODEL_FILES,
    config_sha256: sha256(await readFile(FILENAME)),
    references_sha256: sha256(references),
    runtime: { transformers_js: runtime.version, onnxruntime_node: ort.version, node: process.versions.node, provider: 'cpu' },
    dtype: DTYPE,
    task: TASK,
    generation: GENERATION,
    context_gate: 'Untested: No suitable confirmatory evaluation was run.',
    cases,
  }, null, 2)}\n`, { flag: 'wx' });
  await model.dispose();
}

if (process.argv[1] && path.resolve(process.argv[1]) === FILENAME) {
  const { values } = parseArgs({ options: {
    assets: { type: 'string' },
    tooling: { type: 'string' },
    images: { type: 'string' },
    references: { type: 'string' },
    report: { type: 'string' },
    date: { type: 'string' },
  } });
  if (['assets', 'tooling', 'images', 'references', 'report', 'date'].some((key) => !values[key])) {
    throw new Error('Specify --assets, --tooling, --images, --references, --report, and --date');
  }
  await diagnostic(values);
}
