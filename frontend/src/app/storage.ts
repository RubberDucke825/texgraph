// localStorage keys shared with tests (CONTRACT §8 / DECISIONS 27). Values are plain strings.
export const LS_THEME = 'texgraph.theme'                    // 'light' | 'dark' (absent = follow system)
export const LS_PROOFS_COLLAPSED = 'texgraph.proofsCollapsed' // 'true' | 'false'
export const LS_PANEL_WIDTH = 'texgraph.panelWidth'          // integer px
export const LS_TOC_OPEN = 'texgraph.tocOpen'                // 'true' | 'false' (absent = open on wide screens)

export function readLS(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}

export function writeLS(key: string, value: string): void {
  try { localStorage.setItem(key, value) } catch { /* storage unavailable: keep in-memory only */ }
}
