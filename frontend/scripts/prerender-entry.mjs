// esbuild entry for texgraph/prerender/prerender.bundle.mjs: same as prerender.mjs, but every
// mathjax-full module is imported statically so esbuild can inline it.
// usage: node prerender.bundle.mjs <in.json> <out.json>
import { readFileSync, writeFileSync } from 'fs';
import { run } from '../../texgraph/prerender/core.mjs';
import * as mathjax from 'mathjax-full/js/mathjax.js';
import * as tex from 'mathjax-full/js/input/tex.js';
import * as lite from 'mathjax-full/js/adaptors/liteAdaptor.js';
import * as html from 'mathjax-full/js/handlers/html.js';
import * as chtml from 'mathjax-full/js/output/chtml.js';
import * as svg from 'mathjax-full/js/output/svg.js';
import * as c0 from 'mathjax-full/js/input/tex/base/BaseConfiguration.js';
import * as c1 from 'mathjax-full/js/input/tex/ams/AmsConfiguration.js';
import * as c2 from 'mathjax-full/js/input/tex/newcommand/NewcommandConfiguration.js';
import * as c3 from 'mathjax-full/js/input/tex/boldsymbol/BoldsymbolConfiguration.js';
import * as c4 from 'mathjax-full/js/input/tex/mathtools/MathtoolsConfiguration.js';
import * as c5 from 'mathjax-full/js/input/tex/textmacros/TextMacrosConfiguration.js';
import * as c6 from 'mathjax-full/js/input/tex/html/HtmlConfiguration.js';
import * as c7 from 'mathjax-full/js/input/tex/noundefined/NoUndefinedConfiguration.js';
import * as c8 from 'mathjax-full/js/input/tex/color/ColorConfiguration.js';
import * as c9 from 'mathjax-full/js/input/tex/colorv2/ColorV2Configuration.js';
import * as c10 from 'mathjax-full/js/input/tex/cases/CasesConfiguration.js';
import * as c11 from 'mathjax-full/js/input/tex/configmacros/ConfigMacrosConfiguration.js';

const MODULES = {
  'js/mathjax.js': mathjax, 'js/input/tex.js': tex, 'js/adaptors/liteAdaptor.js': lite,
  'js/handlers/html.js': html, 'js/output/chtml.js': chtml, 'js/output/svg.js': svg,
  'js/input/tex/base/BaseConfiguration.js': c0, 'js/input/tex/ams/AmsConfiguration.js': c1,
  'js/input/tex/newcommand/NewcommandConfiguration.js': c2,
  'js/input/tex/boldsymbol/BoldsymbolConfiguration.js': c3,
  'js/input/tex/mathtools/MathtoolsConfiguration.js': c4,
  'js/input/tex/textmacros/TextMacrosConfiguration.js': c5, 'js/input/tex/html/HtmlConfiguration.js': c6,
  'js/input/tex/noundefined/NoUndefinedConfiguration.js': c7,
  'js/input/tex/color/ColorConfiguration.js': c8, 'js/input/tex/colorv2/ColorV2Configuration.js': c9,
  'js/input/tex/cases/CasesConfiguration.js': c10,
  'js/input/tex/configmacros/ConfigMacrosConfiguration.js': c11,
};

const req = (p) => {
  const m = MODULES[p];
  if (!m) throw new Error(`module not bundled: ${p}`);
  return m;
};

const [, , inPath, outPath] = process.argv;
const job = JSON.parse(readFileSync(inPath, 'utf8'));
writeFileSync(outPath, JSON.stringify(run(job, req)));
