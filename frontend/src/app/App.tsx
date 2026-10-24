import { useCallback, useEffect, useState } from 'react'
import { dataBase, loadBookHtml, loadGraph } from '../data/loadGraph'
import { useSession } from '../state/session'
import type { ParseReport } from '../types/graph'
import { DagPanel } from '../dag/DagPanel'
import { injectTypeColors } from '../dag/typeStyle'
import { Library } from '../library/Library'
import { Reader } from '../reader/Reader'
import { SplitPane } from './SplitPane'
import { LS_PROOFS_COLLAPSED, readLS, writeLS } from './storage'
import { useTheme, type Theme } from './useTheme'

type Load =
  | { state: 'loading'; step: string }
  | { state: 'error'; message: string }
  | { state: 'ready'; html: string }

/** `/book/<name>/…` → name (library mode); null for the single-book app at `/`. */
function bookPrefix(pathname = location.pathname): string | null {
  const m = pathname.match(/^\/book\/([^/]+)/)
  return m ? decodeURIComponent(m[1]) : null
}

const isLibraryPath = (pathname = location.pathname) => /^\/library\/?$/.test(pathname)

/** GET /api/status once: lets the server re-parse a stale book before we fetch its data. Failures are ignored (dev has no backend). */
async function checkStatus(): Promise<void> {
  const book = bookPrefix()
  try {
    const url = book ? `/api/status?book=${encodeURIComponent(book)}` : '/api/status'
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
    const link = document.createElement('link')
    link.rel = 'stylesheet'
    link.href = `${dataBase()}/mathjax.css`
    document.head.prepend(link)
    return () => link.remove()
  }, [])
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
      {theme === 'dark' ? 'Light' : 'Dark'}
    </button>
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

function BookApp({ theme, toggleTheme, onNoBook }: ThemeProps & { onNoBook(): void }) {
  const graph = useSession((s) => s.graph)
  const setGraph = useSession((s) => s.setGraph)
  const panelOpen = useSession((s) => s.panelOpen)
  const closePanel = useSession((s) => s.closePanel)

  const [load, setLoad] = useState<Load>({ state: 'loading', step: 'Checking for changes…' })
  const [report, setReport] = useState<ParseReport | null>(null)
  const [proofsCollapsed, setProofsCollapsed] = useState(() => readLS(LS_PROOFS_COLLAPSED) === 'true')

  useMathJaxCss()

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      await checkStatus()
      if (cancelled) return
      setLoad({ state: 'loading', step: 'Loading book…' })
      try {
        const [g, html] = await Promise.all([loadGraph(), loadBookHtml()])
        if (cancelled) return
        setGraph(g)
        injectTypeColors(g)
        setLoad({ state: 'ready', html })
      } catch (e) {
        if (cancelled) return
        const message = e instanceof Error ? e.message : String(e)
        // `/` with no book behind it (library server started without a book): show the library instead.
        // (graph.json and book.html are fetched together; whichever 404 rejects first decides.)
        if (!bookPrefix() && /(graph\.json|book\.html): 404/.test(message)) { onNoBook(); return }
        setLoad({ state: 'error', message })
      }
      const r = await loadReport()
      if (!cancelled) setReport(r)
    })()
    return () => { cancelled = true }
  }, [setGraph, onNoBook])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented || !useSession.getState().panelOpen) return
      closePanel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [closePanel])

  const toggleProofs = () => {
    const next = !proofsCollapsed
    writeLS(LS_PROOFS_COLLAPSED, String(next))
    setProofsCollapsed(next)
  }

  const book = graph?.raw.book
  const title = book?.title || book?.name || 'texgraph'
  useEffect(() => { document.title = book ? `${title} · texgraph` : 'texgraph' }, [book, title])
  const base = dataBase()

  return (
    <div className="app">
      <header className="app-header">
        <h1 className="app-title" title={book?.path}>{title}</h1>
        <a className="app-library-link" href={bookPrefix() ? '/' : '/library'} data-testid="library-link">Library</a>
        <ParseStatus report={report} />
        <div className="app-actions">
          <button
            data-testid="proofs-toggle"
            aria-pressed={proofsCollapsed}
            onClick={toggleProofs}
            title={proofsCollapsed ? 'Expand all proofs' : 'Collapse all proofs'}
          >
            {proofsCollapsed ? 'Expand proofs' : 'Collapse proofs'}
          </button>
          <ThemeButton theme={theme} toggleTheme={toggleTheme} />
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
        <SplitPane
          open={panelOpen}
          onClose={closePanel}
          left={<Reader html={load.html} proofsCollapsed={proofsCollapsed} />}
          right={<DagPanel />}
        />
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
