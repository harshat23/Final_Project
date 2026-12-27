import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { picture, type Verdict } from './api'

/** Load data, and load it again every 1.5 seconds while `busy` says work is still going on. */
export function useLoad<T>(load: () => Promise<T>, key: unknown, busy: (data: T) => boolean = () => false) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    let live = true
    let timer = 0
    const go = () =>
      load().then(
        d => { if (!live) return; setData(d); setError(''); if (busy(d)) timer = window.setTimeout(go, 1500) },
        e => { if (live) setError(e.message) },
      )
    go()
    return () => { live = false; clearTimeout(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, turn])
  return { data, error, reload: useCallback(() => setTurn(t => t + 1), []) }
}

/** Run an action once at a time and show its error. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = (work: () => Promise<unknown>) => async (e?: FormEvent) => {
    e?.preventDefault()
    if (busy) return
    setBusy(true); setError('')
    try { await work() } catch (x) { setError((x as Error).message) } finally { setBusy(false) }
  }
  return { busy, error, run }
}

export const Problem = ({ text }: { text: string }) => (text ? <p role="alert" className="my-3 font-bold text-bad">{text}</p> : null)
export const Title = ({ children }: { children: string }) => {
  useEffect(() => { document.title = `${children} | SafeWebGPT` }, [children])
  return <h1>{children}</h1>
}
export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
export const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

const WORDS: Record<Verdict, [string, string]> = {
  accept: ['Passed', 'border-good text-good'], review: ['Needs your review', 'border-warn text-warn'], reject: ['Blocked', 'border-bad text-bad'],
}
export const Badge = ({ verdict }: { verdict: Verdict }) => <Tag look={WORDS[verdict][1]}>{WORDS[verdict][0]}</Tag>
export const Tag = ({ children, look = 'border-line text-soft' }: { children: ReactNode; look?: string }) => (
  <span className={`inline-block whitespace-nowrap rounded border-2 bg-white px-2 text-sm font-bold ${look}`}>{children}</span>
)

export function Picture({ name, alt }: { name: string; alt: string }) {
  const [src, setSrc] = useState('')
  useEffect(() => {
    let url = ''
    let live = true
    picture(name).then(u => { url = u; if (live) setSrc(u); else URL.revokeObjectURL(u) }, () => {})
    return () => { live = false; URL.revokeObjectURL(url) }
  }, [name])
  return src ? <img src={src} alt={alt} className="w-full rounded border-2 border-line" /> : <div className="aspect-[8/5] rounded border-2 border-line bg-panel" />
}

export function Diff({ text }: { text: string }) {
  return (
    <pre tabIndex={0} aria-label="Code change">
      {text.split('\n').slice(2).map((l, i) => (
        <div key={i} className={l[0] === '+' ? 'bg-[#dff3e6]' : l[0] === '-' ? 'bg-[#fbe3e1]' : l[0] === '@' ? 'text-soft' : ''}>{l || ' '}</div>
      ))}
    </pre>
  )
}
