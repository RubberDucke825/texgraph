// Typeset every math expression of a book in one Node process (dev variant).
// usage: node prerender.mjs <mathjax-full dir> <in.json> <out.json>
// The shipped variant is prerender.bundle.mjs (usage: node prerender.bundle.mjs <in.json> <out.json>);
// both use core.mjs. Job/result format: see core.mjs.
import { createRequire } from 'module';
import { readFileSync, writeFileSync } from 'fs';
import { join } from 'path';
import { run } from './core.mjs';

const [, , mjDir, inPath, outPath] = process.argv;
const require = createRequire(join(mjDir, 'package.json'));
const job = JSON.parse(readFileSync(inPath, 'utf8'));
writeFileSync(outPath, JSON.stringify(run(job, (p) => require(join(mjDir, p)))));
