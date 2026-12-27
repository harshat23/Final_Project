export type Verdict = 'accept' | 'review' | 'reject'

export interface ScanRow { id: number; url: string; status: string; error: string; created_at: string; pages: number; violations: number; approved: number }
export interface Project { id: number; name: string; url: string; last_scan: ScanRow | null }
export interface ViolationRow {
  id: number; rule: string; impact: string; help: string; wcag: string[]; selector: string; html: string; repairable: boolean
  run_status: string; best: { verdict: Verdict; score: number } | null; approved: boolean
}
export interface PageRow { id: number; url: string; title: string; runtime_errors: string[]; screenshot: string; violations: ViolationRow[] }
export interface ScanDetail extends ScanRow { project: { id: number; name: string }; page_list: PageRow[] }
export interface Evidence {
  applied: boolean; reasons: string[]; score: { parts: Record<string, number>; risk_penalty: number; total: number }
  fixed?: boolean; violations_before?: number; violations_after?: number; new_violations?: string[]; new_errors?: string[]
  functional_failures?: string[]; invalid_dom?: string[]; controls_tested?: number; controls_unstable?: number
  diff?: string; before_picture?: string; after_picture?: string; notes?: { title: string; url: string }[]
}
export interface Candidate {
  id: number; code: string; css: string; reason: string; risk: string; confidence: number; mode: string; rank: number; score: number
  verdict: Verdict; evidence: Evidence; approval: string; decisions: { decision: string; comment: string; at: string }[]
}
export interface Run { id: number; status: string; step: string; error: string; model: string; cost_usd: number; seconds: number; created_at: string; candidates: Candidate[] }
export interface ViolationDetail extends ViolationRow { help_url: string; page_url: string; scan_id: number; context: { css_rules?: string[]; heading?: string; why?: string }; runs: Run[] }
export interface Config { demo: boolean; model: string; candidates: number; rag: boolean; max_pages: number }

const KEY = 'safewebgpt-token'
export const session = {
  get token() { return localStorage.getItem(KEY) },
  start(token: string) { localStorage.setItem(KEY, token) },
  end() { localStorage.removeItem(KEY); location.href = '/' },
}

async function send(path: string, method = 'GET', body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {}
  if (session.token) headers.Authorization = `Bearer ${session.token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }).catch(() => {
    throw new Error('The server cannot be reached.')
  })
  if (res.ok) return res
  if (res.status === 401 && session.token) session.end()
  const detail = (await res.json().catch(() => null))?.detail
  throw new Error(typeof detail === 'string' ? detail : res.status === 422 ? 'Please check what you typed.' : 'Something went wrong on the server.')
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await send(path, method, body)
  return res.status === 204 ? (undefined as T) : res.json()
}
export const picture = async (name: string) => URL.createObjectURL(await (await send(`/screens/${name}`)).blob())

export function download(name: string, text: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
