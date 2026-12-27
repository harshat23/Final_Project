import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, type Candidate, type ViolationDetail } from '../api'
import { Badge, Diff, Picture, plural, Problem, Tag, Title, useAction, useLoad, when } from '../ui'

const FULL: Record<string, number> = { 'Target problem fixed': 40, 'Overall improvement': 15, 'No new violations': 15, 'No new runtime errors': 10, 'Functions still work': 10, 'Valid DOM': 5, 'Small change': 5 }

export function ViolationPage() {
  const { id } = useParams()
  const { data, error, reload } = useLoad(() => api<ViolationDetail>(`/violations/${id}`), id, d => /queued|running/.test(d.run_status))
  const act = useAction()
  if (!data) return <Problem text={error} />
  const run = data.runs[0]
  const busy = /queued|running/.test(data.run_status)
  return (
    <div className="space-y-8">
      <div>
        <p><Link to={`/scans/${data.scan_id}`}>Back to the scan</Link></p>
        <Title>{data.help}</Title>
        <p className="mt-2 flex flex-wrap items-center gap-2"><Tag>{data.impact}</Tag>{data.wcag.length > 0 && <span>WCAG {data.wcag.join(', ')}</span>}<a href={data.help_url}>About the rule {data.rule}</a></p>
        <pre tabIndex={0} aria-label="Current code" className="mt-4">{data.html}</pre>
        {data.context.why && <p className="mt-2 whitespace-pre-line text-soft">{data.context.why}</p>}
        {data.context.css_rules && data.context.css_rules.length > 0 && <details className="mt-2"><summary className="min-h-11 cursor-pointer font-bold">CSS that applies here</summary><pre tabIndex={0}>{data.context.css_rules.join('\n')}</pre></details>}
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button className="btn btn-main" disabled={busy || act.busy || !data.repairable} onClick={() => act.run(async () => { await api(`/violations/${id}/repair`, 'POST'); reload() })()}>{run ? 'Generate new repairs' : 'Generate repairs'}</button>
          <p role="status">{busy ? `${run?.step || 'Waiting to start'}…` : !data.repairable ? 'This element is inside a frame or component that cannot be edited here.' : ''}</p>
        </div>
        <Problem text={act.error || (run?.status === 'failed' ? run.error : '')} />
      </div>
      {run?.status === 'done' && (
        <section>
          <h2>{plural(run.candidates.length, 'repair')} tested, safest first</h2>
          <p className="text-soft">{run.model}, {run.seconds} seconds{run.cost_usd > 0 && `, about $${run.cost_usd.toFixed(4)}`}</p>
          <ol className="mt-4 space-y-6">{run.candidates.map(c => <Card key={c.id} c={c} done={reload} />)}</ol>
        </section>
      )}
      {data.runs.length > 1 && <p className="text-soft">Earlier attempts: {data.runs.slice(1).map(r => when(r.created_at)).join('; ')}</p>}
    </div>
  )
}

function Card({ c, done }: { c: Candidate; done: () => void }) {
  const [comment, setComment] = useState('')
  const act = useAction()
  const e = c.evidence
  const decide = (decision: string) => act.run(async () => { await api(`/candidates/${c.id}/decision`, 'POST', { decision, comment }); setComment(''); done() })()
  const facts: [string, string[] | undefined, string][] = [
    ['New accessibility problems', e.new_violations, 'None'], ['New runtime errors', e.new_errors, 'None'],
    ['Changed functions', e.functional_failures, `None in ${plural(e.controls_tested ?? 0, 'control')}`], ['DOM problems', e.invalid_dom, 'None'],
  ]
  return (
    <li className={`rounded-lg border-2 p-5 ${c.approval === 'approved' ? 'border-good' : 'border-line'}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-xl">Repair {c.rank}</h3><Badge verdict={c.verdict} />
        {c.approval !== 'pending' && <Tag look={c.approval === 'approved' ? 'border-good bg-good text-white' : undefined}>{c.approval === 'approved' ? 'Approved by you' : 'Rejected by you'}</Tag>}
        <span className="ml-auto text-3xl font-bold">{c.score}<span className="text-base font-normal"> of 100</span></span>
      </div>
      <p className="mt-2">{c.reason}</p>
      <ul className={`mt-2 list-disc pl-5 ${c.verdict === 'reject' ? 'text-bad' : ''}`}>{e.reasons.map((r, i) => <li key={i} className="break-words">{r}</li>)}</ul>
      <div className="mt-4">{e.diff ? <Diff text={e.diff} /> : <pre tabIndex={0}>{c.code}</pre>}{c.css && <pre tabIndex={0} aria-label="Added CSS" className="mt-2">{c.css}</pre>}</div>
      <p className="mt-2 text-soft">Generator's own view: {c.risk} risk, {Math.round(c.confidence * 100)}% confident.{c.mode === 'dom' && ' This element is created by JavaScript.'}</p>
      {e.violations_before !== undefined && (
        <details className="mt-2" open={c.rank === 1}>
          <summary className="min-h-11 cursor-pointer font-bold">Test evidence</summary>
          <div className="grid gap-6 md:grid-cols-2">
            <dl className="space-y-2">
              <div><dt className="font-bold">Problems on the page</dt><dd>{e.violations_before} before, {e.violations_after} after</dd></div>
              {facts.map(([name, list, none]) => <div key={name}><dt className="font-bold">{name}</dt><dd className={list?.length ? 'break-words text-bad' : ''}>{list?.length ? list.join('; ') : none}</dd></div>)}
              {!!e.controls_unstable && <div><dt className="font-bold">Not judged</dt><dd>{plural(e.controls_unstable, 'control')} behaved differently even without a repair</dd></div>}
              {!!e.notes?.length && <div><dt className="font-bold">Guidance used</dt><dd>{e.notes.map(n => <a key={n.url} href={n.url} className="mr-3">{n.title}</a>)}</dd></div>}
            </dl>
            <table className="h-fit w-full">
              <caption className="text-left font-bold">Score</caption>
              <tbody>
                {Object.entries(e.score.parts).map(([k, v]) => <tr key={k}><th scope="row" className="py-0.5 text-left font-normal">{k}</th><td className="text-right">{v} of {FULL[k]}</td></tr>)}
                <tr><th scope="row" className="py-0.5 text-left font-normal">Risk penalty</th><td className="text-right">{e.score.risk_penalty ? `−${e.score.risk_penalty}` : 0}</td></tr>
              </tbody>
            </table>
          </div>
          {e.before_picture && e.after_picture && (
            <div className="mt-4 grid gap-4 md:grid-cols-2">
              <figure><figcaption className="font-bold">Before</figcaption><Picture name={e.before_picture} alt="The page before the repair" /></figure>
              <figure><figcaption className="font-bold">After, in the sandbox</figcaption><Picture name={e.after_picture} alt="The page after the repair" /></figure>
            </div>
          )}
        </details>
      )}
      {c.verdict !== 'reject' && (
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <label className="min-w-60 flex-1 font-bold">Comment (optional)<input className="field font-normal" maxLength={1000} value={comment} onChange={x => setComment(x.target.value)} /></label>
          <button className="btn btn-main" disabled={act.busy || c.approval === 'approved'} onClick={() => decide('approved')}>Approve</button>
          <button className="btn" disabled={act.busy || c.approval === 'rejected'} onClick={() => decide('rejected')}>Reject</button>
        </div>
      )}
      <Problem text={act.error} />
      {c.decisions.map((d, i) => <p key={i} className="mt-2 text-soft">{when(d.at)}: {d.decision}. {d.comment}</p>)}
    </li>
  )
}
