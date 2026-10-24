import { useEffect, useLayoutEffect, useState } from 'react'
import { LS_THEME, readLS, writeLS } from './storage'

export type Theme = 'light' | 'dark'

const query = '(prefers-color-scheme: dark)'
const systemTheme = (): Theme => (window.matchMedia?.(query).matches ? 'dark' : 'light')
const storedTheme = (): Theme | null => {
  const v = readLS(LS_THEME)
  return v === 'light' || v === 'dark' ? v : null
}

/** System theme unless the user toggled; the manual choice is persisted. Sets <html data-theme>. */
export function useTheme(): [Theme, () => void] {
  const [override, setOverride] = useState<Theme | null>(storedTheme)
  const [system, setSystem] = useState<Theme>(systemTheme)

  useEffect(() => {
    const mq = window.matchMedia?.(query)
    if (!mq) return
    const on = () => setSystem(mq.matches ? 'dark' : 'light')
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])

  const theme = override ?? system
  useLayoutEffect(() => { document.documentElement.dataset.theme = theme }, [theme])

  const toggle = () => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark'
    writeLS(LS_THEME, next)
    setOverride(next)
  }
  return [theme, toggle]
}
