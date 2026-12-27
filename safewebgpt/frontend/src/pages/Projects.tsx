import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, type Project, type ScanRow } from '../api'
import { Badge, plural, Problem, Title, useAction, useLoad, when } from '../ui'
import type { Verdict } from '../api'

const state = (s: ScanRow) => (s.status === 'done' ? `${plural(s.violations, 'problem')} on ${plural(s.pages, 'page')}, ${s.approved} approved` : s.status === 'failed' ? `Failed. ${s.error}` : 'Scanning…')

export function Projects() {
  const { data, error, reload } = useLoad(() => api<Project[]>('/projects'), 0)
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const add = useAction()
  const nav = useNavigate()
  return (
    <div className="grid gap-10 lg:grid-cols-[2fr_1fr]">
      <section>
        <Title>Projects</Title>
        <Problem text={error} />
        {data?.length === 0 && <p className="mt-4">Add a website to start. To try the built-in example, use <code>http://localhost:8000/demo/index.html</code>.</p>}
        <ul className="mt-4 divide-y-2 divide-panel">
          {data?.map(p => (
            <li key={p.id} className="py-4">
              <Link to={`/projects/${p.id}`} className="text-xl font-bold">{p.name}</Link>
              <p className="break-all text-soft">{p.url}</p>
              <p>{p.last_scan ? state(p.last_scan) : 'Not scanned yet'}</p>
            </li>
          ))}
        </ul>
      </section>
      <form className="h-fit space-y-4 rounded-lg bg-panel p-5" onSubmit={add.run(async () => {
        const { id } = await api<{ id: number }>('/projects', 'POST', { name, url })
        reload(); nav(`/projects/${id}`)
      })}>
        <h2>New project</h2>
        <label className="block font-bold">Name<input className="field font-normal" required maxLength={120} value={name} onChange={e => setName(e.target.value)} /></label>
        <label className="block font-bold">Website address<input className="field font-normal" type="url" placeholder="https://" required value={url} onChange={e => setUrl(e.target.value)} /></label>
        <p className="text-base text-soft">Only scan websites that you own or have permission to test.</p>
        <Problem text={add.error} />
        <button className="btn btn-main" disabled={add.busy}>Add project</button>
      </form>
    </div>
  )
}

interface Past { at: string; decision: string; comment: string; rule: string; violation_id: number; score: number; verdict: Verdict }

export function ProjectPage({ maxPages }: { maxPages: number }) {
  const { id } = useParams()
  const nav = useNavigate()
  const { data, error } = useLoad(() => api<Project & { scans: ScanRow[] }>(`/projects/${id}`), id, d => d.scans.some(s => /queued|running/.test(s.status)))
  const history = useLoad(() => api<Past[]>(`/projects/${id}/history`), id)
  const [pages, setPages] = useState(1)
  const [sure, setSure] = useState(false)
  const act = useAction()
  if (!data) return <Problem text={error} />
  return (
    <div className="space-y-10">
      <div>
        <Title>{data.name}</Title>
        <p className="break-all text-soft">{data.url}</p>
        <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={act.run(async () => nav(`/scans/${(await api<{ id: number }>(`/projects/${id}/scans`, 'POST', { max_pages: pages })).id}`))}>
          <label className="font-bold">Pages to scan
            <select className="field font-normal" value={pages} onChange={e => setPages(+e.target.value)}>
              {Array.from({ length: maxPages }, (_, i) => <option key={i}>{i + 1}</option>)}
            </select>
          </label>
          <button className="btn btn-main" disabled={act.busy}>Scan website</button>
        </form>
        <Problem text={act.error} />
      </div>
      <section>
        <h2>Scans</h2>
        {!data.scans.length && <p className="mt-2">No scans yet.</p>}
        <ul className="mt-2 divide-y-2 divide-panel">
          {data.scans.map(s => <li key={s.id} className="py-3"><Link className="font-bold" to={`/scans/${s.id}`}>{when(s.created_at)}</Link><p>{state(s)}</p></li>)}
        </ul>
      </section>
      <section>
        <h2>Decision history</h2>
        {!history.data?.length && <p className="mt-2">Your approvals and rejections will be listed here.</p>}
        <ul className="mt-2 divide-y-2 divide-panel">
          {history.data?.map((h, i) => (
            <li key={i} className="py-3">
              <Link className="font-bold" to={`/violations/${h.violation_id}`}>{h.rule}</Link>: {h.decision}, {when(h.at)} <Badge verdict={h.verdict} /> <span className="text-soft">score {h.score}</span>
              {h.comment && <p>{h.comment}</p>}
            </li>
          ))}
        </ul>
      </section>
      <section>
        {sure ? (
          <div className="flex flex-wrap items-center gap-3">
            <p>Delete this project with all its scans and history?</p>
            <button className="btn" onClick={() => act.run(async () => { await api(`/projects/${id}`, 'DELETE'); nav('/') })()}>Delete</button>
            <button className="btn" onClick={() => setSure(false)}>Keep</button>
          </div>
        ) : <button className="btn" onClick={() => setSure(true)}>Delete project</button>}
      </section>
    </div>
  )
}
