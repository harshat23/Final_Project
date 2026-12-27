import { api } from '../api'
import { Problem, Title, useLoad } from '../ui'

interface Live { candidates: number; blocked: number; approval_rate: number | null; runs: number; average_seconds: number; cost_usd: number }
interface Row { name: string; violation_reduction: number; fix_success_rate: number | null; regression_rate: number | null; functional_success: number | null; seconds_per_problem: number; cost_usd: number; approval_rate: number | null; calibration_error: number | null }
interface Result { created_at: string; model: string; demo: boolean; pages: number; problems: number; approval_note: string; rows: Row[] }

const pct = (v: number | null) => (v === null ? 'n/a' : `${Math.round(v * 100)}%`)

export function Evaluation() {
  const live = useLoad(() => api<Live>('/metrics'), 0)
  const { data, error } = useLoad(() => api<Result | null>('/evaluation'), 0)
  const m = live.data
  return (
    <div className="space-y-10">
      <Title>Evaluation</Title>
      <Problem text={error || live.error} />
      {m && (
        <section>
          <h2>Your own work so far</h2>
          <dl className="mt-3 grid grid-cols-2 gap-5 md:grid-cols-5">
            {[['Repairs tested', m.candidates], ['Blocked by tests', m.blocked], ['Approval rate', pct(m.approval_rate)], ['Seconds per problem', m.average_seconds.toFixed(1)], ['API cost', `$${m.cost_usd.toFixed(2)}`]].map(([k, v]) => (
              <div key={k} className="flex flex-col-reverse justify-end"><dt>{k}</dt><dd className="text-3xl font-bold">{v}</dd></div>
            ))}
          </dl>
        </section>
      )}
      <section>
        <h2>Comparison of the four approaches</h2>
        {data ? <>
          {data.demo && <p className="mt-2 font-bold text-bad">These numbers come from the demo rules, not from an LLM. Do not use them as research results.</p>}
          <p className="mt-2">{data.problems} problems on {data.pages} pages, {data.model}, {new Date(data.created_at).toLocaleDateString()}</p>
          <div className="mt-4 overflow-x-auto" tabIndex={0} role="region" aria-label="Comparison table">
            <table className="w-full min-w-[900px]">
              <thead><tr className="border-b-2 border-ink text-left align-bottom">{['Approach', 'Violation reduction', 'Fix success', 'Regressions', 'Functions work', 'Seconds per problem', 'API cost', 'Approval rate', 'Calibration error'].map(h => <th key={h} scope="col" className="p-2">{h}</th>)}</tr></thead>
              <tbody>
                {data.rows.map(r => (
                  <tr key={r.name} className="border-b-2 border-panel">
                    <th scope="row" className="p-2 text-left">{r.name}</th>
                    <td className="p-2">{pct(r.violation_reduction)}</td><td className="p-2">{pct(r.fix_success_rate)}</td><td className="p-2">{pct(r.regression_rate)}</td><td className="p-2">{pct(r.functional_success)}</td>
                    <td className="p-2">{r.seconds_per_problem.toFixed(1)}</td><td className="p-2">${r.cost_usd.toFixed(3)}</td><td className="p-2">{pct(r.approval_rate)}</td><td className="p-2">{r.calibration_error === null ? 'n/a' : r.calibration_error.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-soft">{data.approval_note} Calibration error is the average gap between the confidence the LLM states and how often it is right. Lower is better.</p>
        </> : <p className="mt-2">No evaluation has been run yet. The README explains how to run it.</p>}
      </section>
    </div>
  )
}
