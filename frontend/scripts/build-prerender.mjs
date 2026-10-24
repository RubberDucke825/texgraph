// Bundle the MathJax prerenderer into texgraph/prerender/prerender.bundle.mjs (MathJax inlined) and
// copy the CHTML woff fonts to texgraph/prerender/fonts/, so an installed texgraph needs only `node`.
// Output is deterministic (no timestamps), so the committed bundle diffs sanely.
import { build } from 'esbuild';
import { cpSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';

const here = dirname(fileURLToPath(import.meta.url));
const frontend = join(here, '..');
const pkgDir = join(frontend, '..', 'texgraph', 'prerender');
const outfile = join(pkgDir, 'prerender.bundle.mjs');
const mjDir = join(frontend, 'node_modules', 'mathjax-full');
const mjVersion = JSON.parse(readFileSync(join(mjDir, 'package.json'), 'utf8')).version;

await build({
  entryPoints: [join(here, 'prerender-entry.mjs')],
  outfile,
  bundle: true,
  platform: 'node',
  format: 'esm',
  target: 'node18',
  minify: true,
  legalComments: 'eof',
  logLevel: 'warning',
  // mathjax-full/js/components/version.js otherwise reads ../../package.json at runtime
  define: { PACKAGE_VERSION: JSON.stringify(mjVersion) },
  // mathjax-full is CommonJS and evaluates require/__dirname at runtime; give the ESM bundle them
  banner: {
    js: "import{createRequire as __cr}from'module';import{fileURLToPath as __fu}from'url';"
      + "import{dirname as __dn}from'path';const require=__cr(import.meta.url);"
      + "const __filename=__fu(import.meta.url);const __dirname=__dn(__filename);",
  },
});

const fontsSrc = join(mjDir, 'es5', 'output', 'chtml', 'fonts', 'woff-v2');
const fontsDst = join(pkgDir, 'fonts');
rmSync(fontsDst, { recursive: true, force: true });
mkdirSync(fontsDst, { recursive: true });
for (const f of readdirSync(fontsSrc).filter((n) => n.endsWith('.woff')).sort()) {
  cpSync(join(fontsSrc, f), join(fontsDst, f));
}
const mb = (statSync(outfile).size / 2 ** 20).toFixed(2);
console.log(`prerender bundle: ${outfile} (${mb} MB), fonts: ${readdirSync(fontsDst).length} files`);
