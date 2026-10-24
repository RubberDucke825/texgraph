import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { LS_PANEL_WIDTH, readLS, writeLS } from './storage'

const MIN = 280
const maxWidth = () => Math.floor(window.innerWidth * 0.8)
const clamp = (w: number) => Math.max(MIN, Math.min(maxWidth(), Math.round(w)))

function initialWidth(): number {
  const n = Number(readLS(LS_PANEL_WIDTH))
  // A dense DAG is unreadable at 440 px on a wide screen: default to 38 % of the window.
  return Number.isFinite(n) && n > 0 ? n : Math.max(440, Math.round(window.innerWidth * 0.38))
}

interface Props {
  left: ReactNode
  right: ReactNode
  open: boolean
  onClose(): void
}

/** Reader on the left; when open, a divider and the side panel on the right. */
export function SplitPane({ left, right, open, onClose }: Props) {
  const [width, setWidth] = useState(initialWidth)
  const [, setViewport] = useState(0)
  const dragging = useRef(false)

  // Re-clamp the rendered width when the window shrinks (the stored value is kept).
  useEffect(() => {
    const on = () => setViewport(window.innerWidth)
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [])

  const onPointerDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    dragging.current = true
    document.body.classList.add('is-resizing')
  }, [])

  const onPointerMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragging.current) return
    setWidth(clamp(window.innerWidth - e.clientX))
  }, [])

  const onPointerUp = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragging.current) return
    dragging.current = false
    document.body.classList.remove('is-resizing')
    const w = clamp(window.innerWidth - e.clientX)
    setWidth(w)
    writeLS(LS_PANEL_WIDTH, String(w))
  }, [])

  const shown = clamp(width)
  return (
    <div className="split">
      <div className="split-left">{left}</div>
      {open && (
        <>
          <div
            className="divider"
            data-testid="divider"
            role="separator"
            aria-orientation="vertical"
            aria-valuenow={shown}
            title="Drag to resize"
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
          />
          <aside className="side-panel" data-testid="dag-panel" style={{ width: shown }}>
            <button className="panel-close" data-testid="panel-close" aria-label="Close panel" title="Close (Esc)" onClick={onClose}>
              ×
            </button>
            {right}
          </aside>
        </>
      )}
    </div>
  )
}
