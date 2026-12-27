import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, download, type PageRow, type ScanDetail } from '../api'
import { Badge, Diff, Picture, plural, Problem, Tag, Title, useAction, useLoad } from '../ui'

const working = (s: string) => /queued|running/.test(s)

export function ScanPage() {
  const { id } = useParams()
  const { data, error, reload } = useLoad(() => api<ScanDetail>(`/scans/${id}`), id, d => working(d.status) || d.page_list.some(p => p.violations.some(v => working(v.run_status))))
  const act = useAction()
  if (!data) return <Problem text={error} />
  const all = data.page_list.flatMap(p => p.violations)
  return (
    <div className="space-y-10">
      <div>
        <p><Link to={`/projects/${data.project.id}`}>{data.project.name}</Link></p>
        <Title>{data.status === 'done' ? `${plural(all.length, 'problem')} found` : data.status === 'failed' ? 'The scan failed' : 'Scanning the website'}</Title>
        <p role="status" className="mt-1">{working(data.status) ? `${plural(data.pages, 'page')} finished.` : data.error}</p>
        {data.status === 'done' && (
          <div className="mt-4 flex flex-wrap gap-3">
            <button className="btn btn-main" disabled={act.busy || !all.some(v => v.repairable && !v.run_status)} onClick={() => act.run(async () => { await api(`/scans/${id}/repair-top`, 'POST'); reload() })()}>Repair the 5 most serious</button>
            <button className="btn" disabled={act.busy} onClick={() => act.run(async () => download('safewebgpt-report.html', (await api<{ html: string }>(`/scans/${id}/report`)).html))()}>Download report</button>
          </div>
        )}
        <Problem text={act.error} />
      </div>
      {data.page_list.map(p => <PageBlock key={p.id} page={p} />)}
    </div>
  )
}

interface Exported { html: string; diff: string; problems: string[]; not_applied: string[]; violations_before?: number; violations_after?: number; original_formatting?: boolean; manual: { rule: string; selector: string; code: string; css: string }[] }

function PageBlock({ page }: { page: PageRow }) {
  const act = useAction()
  const [out, setOut] = useState<Exported | null>(null)
  const approved = page.violations.filter(v => v.approved).length
  return (
    <section className="border-t-4 border-ink pt-5">
      <h2>{page.title || page.url}</h2>
      <p className="break-all text-soft">{page.url}</p>
      <div className="mt-4 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <ol className="divide-y-2 divide-panel">
          {page.violations.map(v => (
            <li key={v.id} className="py-4 first:pt-0">
              <Link to={`/violations/${v.id}`} className="text-lg font-bold">{v.help}</Link>
              <p className="my-1 flex flex-wrap items-center gap-2">
                <Tag look={/critical|serious/.test(v.impact) ? 'border-bad text-bad' : undefined}>{v.impact}</Tag>
                {v.approved ? <Tag look="border-good bg-good text-white">Approved</Tag> : v.best ? <><span>Best repair:</span><Badge verdict={v.best.verdict} /><span>score {v.best.score}</span></> : working(v.run_status) ? <span>Testing repairs…</span> : v.run_status === 'failed' ? <span className="text-bad">Repair failed</span> : null}
              </p>
              <code className="block truncate text-sm text-soft">{v.html || 'Inside a frame or component'}</code>
            </li>
          ))}
          {!page.violations.length && <li>axe-core found no problems. Please still test with a keyboard and a screen reader.</li>}
        </ol>
        <div className="space-y-3">
          {page.screenshot && <Picture name={page.screenshot} alt={`Screenshot of ${page.title || page.url}`} />}
          {page.runtime_errors.length > 0 && <details><summary className="min-h-11 cursor-pointer font-bold">{plural(page.runtime_errors.length, 'runtime error')} before any repair</summary><pre>{page.runtime_errors.join('\n')}</pre></details>}
          <button className="btn" disabled={!approved || act.busy} onClick={() => act.run(async () => setOut(await api<Exported>(`/pages/${page.id}/export`, 'POST')))()}>{act.busy ? 'Testing all fixes together…' : `Build fixed page (${approved} approved)`}</button>
          <Problem text={act.error} />
        </div>
      </div>
      {out && (
        <div className="mt-5 space-y-3 rounded-lg bg-panel p-5" role="status">
          {out.html && <>
            <h3>Problems on this page: {out.violations_before} before, {out.violations_after} after</h3>
            {out.problems.length ? <Problem text={`Together, these fixes cause a problem: ${out.problems.join('; ')}`} /> : <p className="font-bold text-good">The approved fixes were tested together and caused no new problem.</p>}
            {out.not_applied.length > 0 && <p>Not applied, because another fix replaced the same element: {out.not_applied.join(', ')}.</p>}
            <div className="flex flex-wrap gap-3">
              <button className="btn btn-main" onClick={() => download('fixed-page.html', out.html)}>Download HTML</button>
              <button className="btn" onClick={() => download('fixes.patch', out.diff + '\n')}>Download code changes</button>
            </div>
            {!out.original_formatting && <p>The file was rewritten by the browser, so spacing and quotes can differ from your original.</p>}
            <Diff text={out.diff} />
          </>}
          {out.manual.length > 0 && <>
            <h3>Change these in your scripts</h3>
            <p>These elements are created by JavaScript, so they are not in the page's HTML file.</p>
            {out.manual.map((m, i) => <div key={i}><p>{m.rule}: <code>{m.selector}</code></p><pre tabIndex={0}>{m.code}{m.css && `\n${m.css}`}</pre></div>)}
          </>}
        </div>
      )}
    </section>
  )
}
