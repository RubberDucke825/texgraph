// Shared typesetting logic for prerender.mjs (dev: loads mathjax-full from node_modules) and
// prerender.bundle.mjs (esbuild bundle with MathJax inlined, built by frontend/scripts/build-prerender.mjs).
// job: {items: [{tex, display}], macros: {name: body | [body, n] | [body, n, default]},
//       output: "svg" | "chtml"}
// CHTML font URLs are always the relative `fonts/...`: CSS URLs resolve against the stylesheet, and
// mathjax.css is always served next to fonts/ (/data/mathjax.css and /book/<name>/data/mathjax.css).
// A `fontURL` in the job is ignored.
// returns: {results: [{html} | {error}], css, output}
// `req(p)` returns the mathjax-full module at path p (e.g. 'js/mathjax.js').

export const TEX_CONFIGS = ['base/BaseConfiguration', 'ams/AmsConfiguration',
  'newcommand/NewcommandConfiguration', 'boldsymbol/BoldsymbolConfiguration',
  'mathtools/MathtoolsConfiguration', 'textmacros/TextMacrosConfiguration', 'html/HtmlConfiguration',
  'noundefined/NoUndefinedConfiguration', 'color/ColorConfiguration', 'colorv2/ColorV2Configuration',
  'cases/CasesConfiguration', 'configmacros/ConfigMacrosConfiguration'];

const PACKAGES = ['base', 'ams', 'newcommand', 'boldsymbol', 'mathtools', 'textmacros', 'html',
  'noundefined', 'color', 'cases', 'configmacros'];

export function run(job, req) {
  const { mathjax } = req('js/mathjax.js');
  const { TeX } = req('js/input/tex.js');
  const { liteAdaptor } = req('js/adaptors/liteAdaptor.js');
  const { RegisterHTMLHandler } = req('js/handlers/html.js');
  for (const p of TEX_CONFIGS) req(`js/input/tex/${p}.js`);

  const adaptor = liteAdaptor();
  RegisterHTMLHandler(adaptor);
  const makeTex = (macros) => new TeX({
    packages: PACKAGES, tags: 'none', macros,
    formatError: (jax, err) => { throw err; },
  });

  let output;
  if (job.output === 'chtml') {
    const { CHTML } = req('js/output/chtml.js');
    output = new CHTML({ fontURL: 'fonts', adaptiveCSS: true });
  } else {
    const { SVG } = req('js/output/svg.js');
    output = new SVG({ fontCache: 'local' });
  }

  // A bad macro definition must not take down every expression: fall back to no macros.
  let tex = makeTex(job.macros || {});
  let doc = mathjax.document('', { InputJax: tex, OutputJax: output });
  try { doc.convert('x', { display: false }); } catch (e) {
    tex = makeTex({});
    doc = mathjax.document('', { InputJax: tex, OutputJax: output });
  }

  const results = [];
  for (const item of job.items) {
    try {
      const node = doc.convert(item.tex, { display: item.display, em: 16, ex: 8, containerWidth: 1280 });
      results.push({ html: adaptor.outerHTML(node) });
    } catch (e) {
      results.push({ error: String(e && e.message || e) });
    }
  }
  const css = adaptor.textContent(output.styleSheet(doc));
  return { results, css, output: job.output || 'svg' };
}
