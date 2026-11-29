// Offline spatial diagnostic. This file does not participate in approval routing.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const script = fileURLToPath(import.meta.url);
const root = path.resolve(path.dirname(script), '..');
const task = '<CAPTION_TO_PHRASE_GROUNDING>';
const query = 'the infant mouth';
const generation = { max_new_tokens: 32, do_sample: false, num_beams: 1 };
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const { values: args } = parseArgs({ options: {
  assets: { type: 'string' }, tooling: { type: 'string' }, images: { type: 'string' },
  references: { type: 'string' }, report: { type: 'string' },
} });
if (Object.values(args).length !== 5) throw new Error('All five diagnostic paths are required');

const pins = JSON.parse(await readFile(path.join(root, 'results', 'breastfeeding_florence_fresh_check_2026-11-24.json')));
const assets = path.resolve(args.assets);
for (const [name, expected] of Object.entries(pins.model_files_sha256)) {
  if (sha(await readFile(path.join(assets, name))) !== expected) throw new Error(`Asset hash mismatch: ${name}`);
}
const runtime = path.resolve(args.tooling, 'node_modules', '@huggingface', 'transformers');
const modules = path.resolve(args.tooling, 'node_modules');
const jsVersion = JSON.parse(await readFile(path.join(runtime, 'package.json'))).version;
const ortVersion = JSON.parse(await readFile(path.join(modules, 'onnxruntime-node', 'package.json'))).version;
if (jsVersion !== '3.8.1' || ortVersion !== '1.21.0') throw new Error('Unexpected runtime version');
const { env, AutoProcessor, AutoTokenizer, Florence2ForConditionalGeneration, RawImage } =
  await import(pathToFileURL(path.join(runtime, 'dist', 'transformers.node.mjs')).href);
env.allowRemoteModels = false;
env.localModelPath = path.dirname(assets) + path.sep;
env.useFSCache = false;
const model = await Florence2ForConditionalGeneration.from_pretrained(path.basename(assets), {
  dtype: 'q8', device: 'cpu', local_files_only: true,
});
const processor = await AutoProcessor.from_pretrained(path.basename(assets), { local_files_only: true });
const tokenizer = await AutoTokenizer.from_pretrained(path.basename(assets), { local_files_only: true });
const textInputs = tokenizer(processor.construct_prompts(task + query));
const rawReferences = await readFile(args.references);
const references = JSON.parse(rawReferences);
const cases = [];
const hashes = new Set();
try {
  for (const example of references.cases) {
    if (example.fixture !== path.basename(example.fixture)) throw new Error('Invalid fixture');
    const filename = path.join(args.images, example.fixture);
    if ((await stat(filename)).size > 4 * 1024 * 1024) throw new Error('Oversized canonical image');
    const bytes = await readFile(filename);
    const digest = sha(bytes);
    if (digest !== example.fixture_sha256 || hashes.has(digest)) throw new Error('Fixture identity mismatch');
    hashes.add(digest);
    const image = await RawImage.fromBlob(new Blob([bytes]));
    const inputs = await processor(image);
    const sequences = await model.generate({ ...textInputs, ...inputs, ...generation });
    const output = tokenizer.batch_decode(sequences, { skip_special_tokens: false })[0];
    const prediction = processor.post_process_generation(output, task, image.size)[task] ?? {};
    const [width, height] = image.size;
    const boxes = Array.isArray(prediction.bboxes) ? prediction.bboxes.flatMap(box => {
      if (!Array.isArray(box) || box.length !== 4 || !box.every(Number.isFinite)) return [];
      const [x1, y1, x2, y2] = box;
      if (x1 < 0 || y1 < 0 || x2 > width || y2 > height || x2 <= x1 || y2 <= y1) return [];
      return [[x1/width, y1/height, x2/width, y2/height]];
    }) : [];
    cases.push({ fixture: example.fixture, fixture_sha256: digest, boxes });
    console.log(`${example.fixture} ${boxes.length} spatial boxes`);
  }
} finally {
  await model.dispose();
}
await writeFile(args.report, `${JSON.stringify({
  date: references.date, scope: 'Local infant-mouth localization diagnostic only',
  base_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim(),
  model: pins.model, model_revision: pins.model_revision, model_files_sha256: pins.model_files_sha256,
  policy_version: 'airlock-content-policy-v0.3, exception E4', dataset_version: references.dataset_version,
  config_sha256: sha(await readFile(script)), references_sha256: sha(rawReferences), seed: null,
  runtime: { transformers_js: jsVersion, onnxruntime_node: ortVersion, provider: 'cpu' },
  task, query, generation, cases, context_gate: 'Untested: No suitable confirmatory evaluation was run.',
}, null, 2)}\n`, { flag: 'wx' });
