import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Route, Routes } from 'react-router-dom'
import { api, session, type Config } from './api'
import './index.css'
import { Evaluation } from './pages/Evaluation'
import { ProjectPage, Projects } from './pages/Projects'
import { ScanPage } from './pages/Scan'
import { ViolationPage } from './pages/Violation'
import { Problem, useAction, useLoad } from './ui'

const DOTS = { backgroundImage: 'radial-gradient(circle at 12px 12px,#e9b800 5px,transparent 5.5px)', backgroundSize: '24px 24px' }

function SignIn({ done }: { done: () => void }) {
  const [isNew, setNew] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { busy, error, run } = useAction()
  const go = run(async () => {
    const r = await api<{ token: string }>(`/auth/${isNew ? 'register' : 'login'}`, 'POST', { email, password })
    session.start(r.token)
    done()
  })
  return (
    <main className="grid min-h-screen md:grid-cols-2">
      <div className="flex flex-col justify-end bg-paving p-6 pt-16 sm:p-12" style={{ ...DOTS, backgroundRepeat: 'repeat-x' }}>
        <h1 className="text-5xl sm:text-6xl">SafeWebGPT</h1>
        <p className="mt-4 max-w-md text-xl">Finds accessibility problems, asks an LLM for repairs, and tests every repair before you decide.</p>
      </div>
      <div className="flex items-center p-6 sm:p-12">
        <form onSubmit={go} className="w-full max-w-sm space-y-4">
          <h2>{isNew ? 'Create an account' : 'Sign in'}</h2>
          <label className="block font-bold">Email<input className="field font-normal" type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} /></label>
          <label className="block font-bold">Password (8 characters or more)<input className="field font-normal" type="password" minLength={8} autoComplete={isNew ? 'new-password' : 'current-password'} required value={password} onChange={e => setPassword(e.target.value)} /></label>
          <Problem text={error} />
          <button className="btn btn-main" disabled={busy}>{isNew ? 'Create account' : 'Sign in'}</button>
          <p><button type="button" className="min-h-11 cursor-pointer text-sign underline" onClick={() => setNew(!isNew)}>{isNew ? 'I already have an account' : 'Create an account instead'}</button></p>
        </form>
      </div>
    </main>
  )
}

function Shell() {
  const { data: config } = useLoad(() => api<Config>('/config'), 0)
  return (
    <>
      <header className="bg-paving">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 px-4 py-2">
          <Link to="/" className="mr-auto text-xl font-bold text-ink no-underline">SafeWebGPT</Link>
          <nav className="flex gap-5" aria-label="Main">
            {[['/', 'Projects'], ['/evaluation', 'Evaluation']].map(([to, name]) => (
              <NavLink key={to} to={to} className="inline-flex min-h-11 items-center font-bold text-ink no-underline aria-[current=page]:underline">{name}</NavLink>
            ))}
            <button className="min-h-11 cursor-pointer font-bold" onClick={() => session.end()}>Sign out</button>
          </nav>
        </div>
      </header>
      {config?.demo && (
        <aside aria-label="Notice" className="bg-ink px-4 py-2 text-center text-white">Demo mode: repairs come from fixed rules, not from an LLM. The tests are real.</aside>
      )}
      <main className="mx-auto max-w-6xl px-4 py-8">
        <Routes>
          <Route path="/" element={<Projects />} />
          <Route path="/projects/:id" element={<ProjectPage maxPages={config?.max_pages ?? 5} />} />
          <Route path="/scans/:id" element={<ScanPage />} />
          <Route path="/violations/:id" element={<ViolationPage />} />
          <Route path="/evaluation" element={<Evaluation />} />
          <Route path="*" element={<p>This page does not exist. <Link to="/">Go to projects</Link></p>} />
        </Routes>
      </main>
    </>
  )
}

function App() {
  const [signedIn, setSignedIn] = useState(!!session.token)
  return signedIn ? <Shell /> : <SignIn done={() => setSignedIn(true)} />
}

createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>)
