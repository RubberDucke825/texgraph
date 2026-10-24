// MathJax 3 CHTML engine for --math client. Only ever loaded through a dynamic import from ./typeset.ts, so all of
// mathjax-full lands in its own chunk and the main bundle does not grow.
import { mathjax } from 'mathjax-full/js/mathjax.js'
import { TeX } from 'mathjax-full/js/input/tex.js'
import { CHTML } from 'mathjax-full/js/output/chtml.js'
import { browserAdaptor } from 'mathjax-full/js/adaptors/browserAdaptor.js'
import { RegisterHTMLHandler } from 'mathjax-full/js/handlers/html.js'
import 'mathjax-full/js/input/tex/base/BaseConfiguration.js'
import 'mathjax-full/js/input/tex/ams/AmsConfiguration.js'
import 'mathjax-full/js/input/tex/newcommand/NewcommandConfiguration.js'
import 'mathjax-full/js/input/tex/boldsymbol/BoldsymbolConfiguration.js'
import 'mathjax-full/js/input/tex/mathtools/MathtoolsConfiguration.js'
import 'mathjax-full/js/input/tex/textmacros/TextMacrosConfiguration.js'
import 'mathjax-full/js/input/tex/html/HtmlConfiguration.js'
import 'mathjax-full/js/input/tex/noundefined/NoUndefinedConfiguration.js'
import 'mathjax-full/js/input/tex/cases/CasesConfiguration.js'
import 'mathjax-full/js/input/tex/color/ColorConfiguration.js'
import 'mathjax-full/js/input/tex/configmacros/ConfigMacrosConfiguration.js'

export type Macros = Record<string, [string, number]>

export interface Engine {
  /** TeX source (no delimiters) → a detached <mjx-container>. Throws only on internal errors; TeX errors render as merror. */
  convert(tex: string, display: boolean): HTMLElement
  /** Add the CSS for glyphs/wrappers used since the last call (adaptive CHTML). */
  flushCss(): void
}

const PACKAGES = ['base', 'ams', 'newcommand', 'boldsymbol', 'mathtools', 'textmacros', 'html', 'noundefined', 'cases', 'color', 'configmacros'] // configmacros: the `macros` option

export function createEngine(macros: Macros, fontURL: string): Engine {
  const adaptor = browserAdaptor()
  RegisterHTMLHandler(adaptor)
  const output = new CHTML({ fontURL, adaptiveCSS: true })
  const make = (m: Macros) => {
    const doc = mathjax.document(document, { InputJax: new TeX({ packages: PACKAGES, tags: 'none', macros: m }), OutputJax: output })
    doc.convert('x', { display: false }) // a broken macro definition throws here
    return doc
  }
  let doc: ReturnType<typeof make>
  try { doc = make(macros) } catch (e) {
    console.warn('texgraph: book macros rejected by MathJax, typesetting without them', e)
    doc = make({})
  }
  let sheet: HTMLStyleElement | null = null
  return {
    convert: (tex, display) => doc.convert(tex, { display, em: 16, ex: 8, containerWidth: 1280 }) as HTMLElement,
    flushCss() {
      const s = output.styleSheet(doc) as HTMLStyleElement
      // First in <head>: the app's stylesheets (reader.css, dag.css) override MathJax's defaults at equal specificity,
      // and a prerendered book's mathjax.css (also prepended, earlier) keeps precedence, so the identical @font-face
      // families resolve to the fonts the book already loaded.
      if (s !== sheet || !s.isConnected) { sheet = s; document.head.prepend(s) }
    },
  }
}
