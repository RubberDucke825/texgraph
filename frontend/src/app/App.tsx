import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { apiBase, bookName, dataBase, loadBookHtml, loadGraph, pageDir, siteRoot } from '../data/loadGraph'
import { useSession } from '../state/session'
import type { ParseReport } from '../types/graph'
import { DagPanel } from '../dag/DagPanel'
import { injectTypeColors } from '../dag/typeStyle'
import { Library } from '../library/Library'
import { BookMap } from '../map/BookMap'
import { Notes } from '../notes/Notes'
import { Reader, type ReaderApi } from '../reader/Reader'
import { Toc } from '../reader/Toc'
import { SplitPane } from './SplitPane'
import { LS_PROOFS_COLLAPSED, LS_TOC_OPEN, readLS, writeLS } from './storage'
import { useTheme, type Theme } from './useTheme'

type Load =
  | { state: 'loading'; step: string }
  | { state: 'error'; message: string }
  | { state: 'ready'; html: string }

const isLibraryPath = (pathname = location.pathname) => /\/library\/?$/.test(pathname)

// `texgraph export` adds this meta to its copies of the app: a static site has no server to ask about changes.
const isStatic = !!document.querySelector('meta[name="texgraph-static"]')

/**
 * GET <api>/status once: lets the server re-parse a stale book before we fetch its data. Failures are ignored (dev
 * has no backend, so 404 or a non-JSON body is normal). Skipped on a static export.
 */
async function checkStatus(): Promise<void> {
  const book = bookName()
  try {
    const url = book ? `${apiBase()}/status?book=${encodeURIComponent(book)}` : `${apiBase()}/status`
    const res = await fetch(url, { headers: { Accept: 'application/json' } })
    if (res.ok) await res.json()
  } catch { /* no backend, 404, or not JSON */ }
}

async function loadReport(): Promise<ParseReport | null> {
  try {
    const res = await fetch(`${dataBase()}/report.json`)
    return res.ok ? ((await res.json()) as ParseReport) : null
  } catch { return null }
}

/**
 * The prerendered MathJax CHTML stylesheet of this book (its @font-face URLs are relative to the CSS file, so a
 * <link> works under `/` and `/book/<name>/` alike). Prepended so reader.css can override it.
 */
function useMathJaxCss() {
  useEffect(() => {
    const link = ensureMathJaxCss()
    return () => { link.remove(); mathCss = null; mathFonts = null }
  }, [])
}

let mathCss: HTMLLinkElement | null = null
let mathFonts: Promise<void> | null = null

function ensureMathJaxCss(): HTMLLinkElement {
  if (mathCss) return mathCss
  const link = document.createElement('link')
  link.rel = 'stylesheet'
  link.href = `${dataBase()}/mathjax.css`
  document.head.prepend(link)
  mathCss = link
  return link
}

/**
 * Browsers hide text in a web font until that font arrives, and they only request a font once a glyph needs it.
 * Without this, the book's prose appears first and the math stays blank until the MathJax fonts download.
 * Start the core fonts as soon as the stylesheet is in, so they download alongside the book data, and let the
 * caller wait for them (capped, so a missing font can never block the reader).
 */
export function mathFontsReady(capMs = 4000): Promise<void> {
  if (mathFonts) return mathFonts
  const link = ensureMathJaxCss()
  const cssLoaded = new Promise<void>((resolve) => {
    if (link.sheet) return resolve()
    link.addEventListener('load', () => resolve(), { once: true })
    link.addEventListener('error', () => resolve(), { once: true })
  })
  const families = ['MJXZERO', 'MJXTEX', 'MJXTEX-I', 'MJXTEX-B', 'MJXTEX-S1', 'MJXTEX-A']
  const loaded = cssLoaded
    .then(() => Promise.allSettled(families.map((f) => document.fonts.load(`16px ${f}`))))
    .then(() => undefined)
  mathFonts = Promise.race([loaded, new Promise<void>((r) => setTimeout(r, capMs))])
  return mathFonts
}

export function App() {
  const [library, setLibrary] = useState(isLibraryPath)
  const [theme, toggleTheme] = useTheme()
  const showLibrary = useCallback(() => setLibrary(true), [])
  return library
    ? <LibraryPage theme={theme} toggleTheme={toggleTheme} />
    : <BookApp theme={theme} toggleTheme={toggleTheme} onNoBook={showLibrary} />
}

interface ThemeProps { theme: Theme; toggleTheme(): void }

function ThemeButton({ theme, toggleTheme }: ThemeProps) {
  const label = `Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`
  return (
    <button data-testid="theme-toggle" onClick={toggleTheme} aria-label={label} title={label}>
      {theme === 'dark' ? 'Light theme' : 'Dark theme'}
    </button>
  )
}

function DisplayMenu({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onPress = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      setOpen(false)
    }
    window.addEventListener('pointerdown', onPress)
    window.addEventListener('keydown', onKey, true)
    return () => { window.removeEventListener('pointerdown', onPress); window.removeEventListener('keydown', onKey, true) }
  }, [open])
  return (
    <div className="menu" ref={ref}>
      <button data-testid="display-menu" aria-expanded={open} onClick={() => setOpen(!open)}>Display</button>
      {open ? <div className="menu-items">{children}</div> : null}
    </div>
  )
}

function LibraryPage(props: ThemeProps) {
  useEffect(() => { document.title = 'Library · texgraph' }, [])
  return (
    <div className="app">
      <header className="app-header">
        <h1 className="app-title">texgraph</h1>
        <div className="app-actions"><ThemeButton {...props} /></div>
      </header>
      <Library />
    </div>
  )
}

// Below this width the contents open as a drawer over the reader; below WIDE they start closed.
const NARROW = '(max-width: 899px)'
const WIDE = 1100

function useMedia(query: string): boolean {
  const [match, setMatch] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setMatch(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [query])
  return match
}

function initialTocOpen(): boolean {
  if (window.matchMedia(NARROW).matches) return false
  const stored = readLS(LS_TOC_OPEN)
  return stored == null ? window.innerWidth >= WIDE : stored === 'true'
}

function TocButton({ open, onClick }: { open: boolean; onClick(): void }) {
  return (
    <button className="toc-toggle" data-testid="toc-toggle" aria-label="Table of contents" title="Table of contents"
      aria-pressed={open} onClick={onClick}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.3">
        <rect x="1.5" y="2.5" width="13" height="11" rx="1.5" />
        <path d="M6 2.5v11M3.2 5.5h1.3M3.2 7.5h1.3M3.2 9.5h1.3" />
      </svg>
    </button>
  )
}

function BookApp({ theme, toggleTheme, onNoBook }: ThemeProps & { onNoBook(): void }) {
  const graph = useSession((s) => s.graph)
  const setGraph = useSession((s) => s.setGraph)
  const panelOpen = useSession((s) => s.panelOpen)
  const closePanel = useSession((s) => s.closePanel)

  const [load, setLoad] = useState<Load>({ state: 'loading', step: isStatic ? 'Loading book…' : 'Checking for changes…' })
  const [report, setReport] = useState<ParseReport | null>(null)
  const [proofsCollapsed, setProofsCollapsed] = useState(() => readLS(LS_PROOFS_COLLAPSED) === 'true')
  const [readerApi, setReaderApi] = useState<ReaderApi | null>(null)
  const [tocOpen, setTocOpen] = useState(initialTocOpen)
  const graphOpen = useSession((s) => s.graphOpen)
  const closeGraph = useSession((s) => s.closeGraph)
  const [map, setMap] = useState<{ learn: string | null } | null>(null)
  const closeMap = useCallback(() => setMap(null), [])
  const learn = useCallback((id: string) => setMap({ learn: id }), [])
  const narrow = useMedia(NARROW)

  useMathJaxCss()

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      if (!isStatic) {
        await checkStatus()
        if (cancelled) return
        setLoad({ state: 'loading', step: 'Loading book…' })
      }
      try {
        const [g, html] = await Promise.all([loadGraph(), loadBookHtml(), mathFontsReady()])
        if (cancelled) return
        setGraph(g)
        injectTypeColors(g)
        setLoad({ state: 'ready', html })
      } catch (e) {
        if (cancelled) return
        const message = e instanceof Error ? e.message : String(e)
        // `/` with no book behind it (library server started without a book): show the library instead.
        // (graph.json and book.html are fetched together; whichever 404 rejects first decides.)
        if (!bookName() && /(graph\.json|book\.html): 404/.test(message)) { onNoBook(); return }
        setLoad({ state: 'error', message })
      }
      const r = await loadReport()
      if (!cancelled) setReport(r)
    })()
    return () => { cancelled = true }
  }, [setGraph, onNoBook])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return
      if (map) closeMap()
      else if (useSession.getState().graphOpen) closeGraph()
      else if (useSession.getState().panelOpen) closePanel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [closePanel, closeGraph, closeMap, map])

  const toggleProofs = () => {
    const next = !proofsCollapsed
    writeLS(LS_PROOFS_COLLAPSED, String(next))
    setProofsCollapsed(next)
  }

  // (The reader keeps its text in place when the inline sidebar changes its width.)
  const toggleToc = () => {
    const next = !tocOpen
    if (!narrow) writeLS(LS_TOC_OPEN, String(next))
    setTocOpen(next)
  }
  const closeDrawer = useCallback(() => setTocOpen(false), [])

  const book = graph?.raw.book
  const title = book?.title || book?.name || 'texgraph'
  useEffect(() => { document.title = book ? `${title} · texgraph` : 'texgraph' }, [book, title])
  const base = dataBase()

  return (
    <div className="app">
      <header className="app-header">
        {load.state === 'ready' && !map && !graphOpen && <TocButton open={tocOpen} onClick={toggleToc} />}
        <h1 className="app-title" title={book?.path}>{title}</h1>
        <a className="app-library-link" href={bookName() ? siteRoot() : `${pageDir()}library`} data-testid="library-link">Library</a>
        <div className="app-actions">
          {load.state === 'ready' && (
            <button data-testid="map-toggle" aria-pressed={!!map} onClick={() => setMap(map ? null : { learn: null })}>
              {map ? 'Back to text' : 'Study map'}
            </button>
          )}
          <DisplayMenu>
          <button
            data-testid="proofs-toggle"
            aria-pressed={proofsCollapsed}
            onClick={toggleProofs}
            title={proofsCollapsed ? 'Expand all proofs' : 'Collapse all proofs'}
          >
            {proofsCollapsed ? 'Expand proofs' : 'Collapse proofs'}
          </button>
          <ThemeButton theme={theme} toggleTheme={toggleTheme} />
          <ParseStatus report={report} />
          </DisplayMenu>
        </div>
      </header>

      {load.state === 'loading' && <div className="app-message">{load.step}</div>}
      {load.state === 'error' && (
        <div className="app-message app-error" role="alert">
          <strong>Could not load the book.</strong>
          <p>{load.message}</p>
          <p>
            The files <code>{base}/graph.json</code> and <code>{base}/book.html</code> are missing or unreadable.
            Run <code>texgraph parse &lt;book-dir&gt;</code> and start the app with <code>texgraph serve &lt;book-dir&gt;</code>.
          </p>
        </div>
      )}
      {load.state === 'ready' && (
        <div className="app-view" {...(map || graphOpen ? { 'data-covered': '' } : {})}>
          <SplitPane
            open={panelOpen}
            onClose={closePanel}
            left={
              <>
                {tocOpen && narrow && <div className="toc-backdrop" onClick={closeDrawer} />}
                {tocOpen && <Toc api={readerApi} onNavigate={narrow ? closeDrawer : undefined} />}
                <Reader html={load.html} proofsCollapsed={proofsCollapsed} onReady={setReaderApi} />
              </>
            }
            right={<Notes onLearn={learn} />}
          />
          {graphOpen ? (
            <div className="graph-view" data-testid="dag-panel">
              <button className="panel-close" data-testid="panel-close" aria-label="Back to text" title="Back to text (Esc)" onClick={closeGraph}>×</button>
              <DagPanel />
            </div>
          ) : null}
          {map && graph ? <BookMap key={map.learn} graph={graph} learn={map.learn} onClose={closeMap} /> : null}
        </div>
      )}
    </div>
  )
}

function ParseStatus({ report }: { report: ParseReport | null }) {
  if (!report) return null
  const { nodes, edges, refs_resolved_pct } = report.counts
  const unresolved = report.unresolved_refs.length
  return (
    <span className="parse-status" data-testid="parse-status" title={`${refs_resolved_pct}% of references resolve to a result`}>
      {nodes} results · {edges} edges ·{' '}
      <span className={unresolved ? 'parse-status-bad' : undefined}>{unresolved} unresolved</span>
    </span>
  )
}
