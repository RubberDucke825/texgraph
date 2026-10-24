import { useEffect, useState } from 'react'
import { apiBase, pageDir } from '../data/loadGraph'

/** One row of GET /api/books (CONTRACT §10). */
export interface BookEntry {
  name: string
  path: string
  title: string
  /** ISO 8601 string (CONTRACT); an epoch number in seconds or ms is tolerated. */
  parsed_at: string | number
  counts: { nodes: number; edges: number; unresolved: number }
  /** relative to the library page (`book/<name>/`, static sites) or absolute (`/book/<name>/`, older servers) */
  url: string
}

/** GET <api>/site: optional site metadata written by `texgraph export` (and mirrored by the server). */
export interface SiteInfo {
  title?: string
  /** trusted HTML from the site owner, shown under the list */
  notice_html?: string
  generated_at?: string
  generator?: string
}

const json = { headers: { Accept: 'application/json' } }

/** <api>/site, or null when absent (404, network error, non-JSON). */
async function loadSite(): Promise<SiteInfo | null> {
  try {
    const r = await fetch(`${apiBase()}/site`, json)
    if (!r.ok) return null
    const v: unknown = await r.json()
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as SiteInfo) : null
  } catch { return null }
}

/**
 * A row's url resolved against the library page's directory (the site root). Kept verbatim when the browser would
 * resolve it the same way (always for absolute urls); otherwise (e.g. a page at `…/library/`) the resolved path.
 */
function bookHref(url: string): string {
  const resolved = new URL(url, new URL(pageDir(), location.href))
  return resolved.href === new URL(url, location.href).href ? url : resolved.pathname + resolved.search + resolved.hash
}

type State = { state: 'loading' } | { state: 'error'; message: string } | { state: 'ready'; books: BookEntry[] }

/** Landing page listing the cached books (library mode, or `/library` in single-book mode). */
export function Library() {
  const [s, setS] = useState<State>({ state: 'loading' })
  const [site, setSite] = useState<SiteInfo | null>(null)

  useEffect(() => {
    let cancelled = false
    fetch(`${apiBase()}/books`, json)
      .then(async (r) => {
        if (!r.ok) throw new Error(`api/books: ${r.status}`)
        const books = (await r.json()) as BookEntry[]
        if (!Array.isArray(books)) throw new Error('api/books: not a list')
        if (!cancelled) setS({ state: 'ready', books })
      })
      .catch((e) => { if (!cancelled) setS({ state: 'error', message: e instanceof Error ? e.message : String(e) }) })
    loadSite().then((v) => { if (!cancelled) setSite(v) })
    return () => { cancelled = true }
  }, [])

  const heading = site?.title?.trim() || 'Library'
  useEffect(() => { if (site?.title?.trim()) document.title = `${site.title.trim()} · texgraph` }, [site])

  return (
    <main className="library" data-testid="library">
      <div className="library-inner">
        {s.state === 'loading' && <p className="app-message">Loading library…</p>}
        {s.state === 'error' && (
          <div className="library-empty" role="alert">
            <h2>Library unavailable</h2>
            <p>The list of cached books could not be loaded ({s.message}). The library needs the texgraph server:</p>
            <ServeSnippet />
          </div>
        )}
        {s.state === 'ready' && (s.books.length ? <BookList books={s.books} heading={heading} /> : <Empty />)}
        {site?.notice_html && (
          <footer className="library-notice" data-testid="library-notice" dangerouslySetInnerHTML={{ __html: site.notice_html }} />
        )}
      </div>
    </main>
  )
}

function BookList({ books, heading }: { books: BookEntry[]; heading: string }) {
  const sorted = [...books].sort((a, b) => toTime(b.parsed_at) - toTime(a.parsed_at))
  return (
    <>
      <div className="library-head">
        <h2>{heading}</h2>
        <span className="library-count">{books.length} cached {books.length === 1 ? 'book' : 'books'}</span>
      </div>
      <ul className="book-list">
        {sorted.map((b) => (
          <li className="book-row" key={b.name} data-testid="book-row" data-book={b.name}>
            <div className="book-main">
              <h3 className="book-title">{b.title || b.name}</h3>
              <span className="book-path" title={b.path}>{tildePath(b.path)}</span>
            </div>
            <div className="book-meta">
              <span className="book-stats">
                {b.counts.nodes} results · {b.counts.edges} edges
                {b.counts.unresolved > 0 && <> · <span className="bad">{b.counts.unresolved} unresolved</span></>}
              </span>
              {toTime(b.parsed_at) > 0 && (
                <time dateTime={new Date(toTime(b.parsed_at)).toISOString()}>Parsed {formatParsed(b.parsed_at)}</time>
              )}
            </div>
            <a className="book-open" href={bookHref(b.url)}>Open</a>
          </li>
        ))}
      </ul>
    </>
  )
}

function Empty() {
  return (
    <div className="library-empty">
      <h2>No books yet</h2>
      <p>
        texgraph reads a LaTeX book, records every numbered result and the references between them, and caches the
        result here. Start the server with the book's main file:
      </p>
      <ServeSnippet />
      <p className="hint">
        For example <code>texgraph serve ~/books/my-book/main.tex</code>, or <code>texgraph demo</code> for the sample
        book. The book opens in the reader and appears in this list next time.
      </p>
    </div>
  )
}

function ServeSnippet() {
  return <pre><span className="prompt">$ </span>texgraph serve &lt;book&gt;</pre>
}

/** "today, 14:02" / "yesterday, 09:47" / "21 Oct 2026, 09:47" in local time. */
export function formatParsed(parsed: string | number, now = new Date()): string {
  const d = new Date(toTime(parsed))
  const time = d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const diff = Math.round((day(now) - day(d)) / 86_400_000)
  if (diff === 0) return `today, ${time}`
  if (diff === 1) return `yesterday, ${time}`
  return `${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}, ${time}`
}

/** parsed_at → epoch ms; 0 when missing or unparseable. */
function toTime(v: string | number | null | undefined): number {
  if (typeof v === 'number') return v < 1e12 ? v * 1000 : v
  const t = v ? Date.parse(v) : NaN
  return Number.isNaN(t) ? 0 : t
}

/** the home directory prefix becomes "~" (macOS / Linux), as the design shows paths. */
function tildePath(p: string): string {
  return p.replace(/^\/(?:Users|home)\/[^/]+(?=\/|$)/, '~')
}
