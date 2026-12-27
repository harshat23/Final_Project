"""FastAPI backend for SafeWebGPT."""
import html as h
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from . import service
from .auth import current_user, hasher, make_token, verify
from .config import ROOT, settings
from .models import Base, Candidate, Decision, Page, Project, RepairRun, Scan, Session, User, Violation, engine
from .pipeline.browser import chromium
from .pipeline.engine import export


@asynccontextmanager
async def lifespan(_):
    Base.metadata.create_all(engine)
    with Session() as db:  # jobs cannot survive a restart
        for t in (Scan, RepairRun):
            db.execute(update(t).where(t.status.in_(["queued", "running"])).values(status="failed", error="The server restarted. Please try again."))
        db.commit()
    yield


app = FastAPI(title="SafeWebGPT", lifespan=lifespan)


def db():
    with Session() as s:
        yield s


class Login(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(max_length=2000, pattern=r"^https?://\S+$")


class NewScan(BaseModel):
    max_pages: int = Field(1, ge=1, le=20)


class Choice(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    comment: str = Field("", max_length=1000)


def owned(s, model, id: int, user: User):
    """Load a row only if it belongs to this user. Others get the same answer as a missing row."""
    q = select(model).where(model.id == id)
    chain = [Project, Scan, Page, Violation, RepairRun, Candidate]
    links = {Scan: Scan.project_id == Project.id, Page: Page.scan_id == Scan.id, Violation: Violation.page_id == Page.id,
             RepairRun: RepairRun.violation_id == Violation.id, Candidate: Candidate.run_id == RepairRun.id}
    for m in reversed(chain[: chain.index(model) + 1]):
        if m in links:
            q = q.join(chain[chain.index(m) - 1], links[m])
    row = s.scalar(q.where(Project.user_id == user.id))
    if not row:
        raise HTTPException(404, "Not found.")
    return row


# ---- Module 1: users and projects ----
@app.post("/api/auth/register", status_code=201)
def register(body: Login, s=Depends(db)):
    user = User(email=body.email.lower(), password_hash=hasher.hash(body.password))
    s.add(user)
    try:
        s.commit()
    except IntegrityError:
        raise HTTPException(409, "This email already has an account.")
    return {"token": make_token(user), "email": user.email}


@app.post("/api/auth/login")
def login(body: Login, s=Depends(db)):
    user = s.scalar(select(User).where(User.email == body.email.lower()))
    if not verify(body.password, user.password_hash if user else None):
        raise HTTPException(401, "The email or password is wrong.")
    return {"token": make_token(user), "email": user.email}


@app.get("/api/config")
def config(_=Depends(current_user)):
    return {"demo": settings.llm_provider == "demo", "model": settings.llm_model, "candidates": settings.candidates_per_violation,
            "rag": settings.rag_enabled, "max_pages": settings.max_pages}


def scan_row(x: Scan):
    v = [v for p in x.pages for v in p.violations]
    return {"id": x.id, "url": x.url, "status": x.status, "error": x.error, "created_at": x.created_at, "pages": len(x.pages), "violations": len(v),
            "approved": sum(any(c.approval == "approved" for r in i.runs for c in r.candidates) for i in v)}


@app.get("/api/projects")
def projects(user=Depends(current_user), s=Depends(db)):
    rows = s.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.id.desc()))
    return [{"id": p.id, "name": p.name, "url": p.url, "last_scan": scan_row(p.scans[0]) if p.scans else None} for p in rows]


@app.post("/api/projects", status_code=201)
def add_project(body: NewProject, user=Depends(current_user), s=Depends(db)):
    p = Project(user_id=user.id, **body.model_dump())
    s.add(p)
    s.commit()
    return {"id": p.id}


@app.get("/api/projects/{id}")
def project(id: int, user=Depends(current_user), s=Depends(db)):
    p = owned(s, Project, id, user)
    return {"id": p.id, "name": p.name, "url": p.url, "scans": [scan_row(x) for x in p.scans]}


@app.delete("/api/projects/{id}", status_code=204)
def delete_project(id: int, user=Depends(current_user), s=Depends(db)):
    s.delete(owned(s, Project, id, user))
    s.commit()


# ---- Modules 2 and 3: crawl and detect ----
@app.post("/api/projects/{id}/scans", status_code=202)
def add_scan(id: int, body: NewScan, user=Depends(current_user), s=Depends(db)):
    p = owned(s, Project, id, user)
    x = Scan(project_id=p.id, url=p.url, max_pages=min(body.max_pages, settings.max_pages))
    s.add(x)
    s.commit()
    service.pool.submit(service.run_scan, x.id)
    return {"id": x.id}


def violation_row(v: Violation):
    run = v.runs[0] if v.runs else None
    best = run.candidates[0] if run and run.candidates else None
    approved = any(c.approval == "approved" for r in v.runs for c in r.candidates)
    return {"id": v.id, "rule": v.rule, "impact": v.impact, "help": v.help, "wcag": v.wcag, "selector": v.selector, "html": v.html[:300],
            "repairable": bool(v.context), "run_status": run.status if run else "", "best": {"verdict": best.verdict, "score": best.score} if best else None, "approved": approved}


@app.get("/api/scans/{id}")
def scan(id: int, user=Depends(current_user), s=Depends(db)):
    x = owned(s, Scan, id, user)
    return {**scan_row(x), "project": {"id": x.project.id, "name": x.project.name},
            "page_list": [{"id": p.id, "url": p.url, "title": p.title, "runtime_errors": p.runtime_errors, "screenshot": p.screenshot,
                           "violations": [violation_row(v) for v in p.violations]} for p in x.pages]}


# ---- Modules 4 to 8: context, repair, sandbox, validation and ranking ----
def start_repair(s, v: Violation) -> int | None:
    if not v.context or any(r.status in ("queued", "running") for r in v.runs):
        return None
    r = RepairRun(violation_id=v.id)
    s.add(r)
    s.commit()
    service.pool.submit(service.run_repair, r.id)
    return r.id


@app.post("/api/violations/{id}/repair", status_code=202)
def repair(id: int, user=Depends(current_user), s=Depends(db)):
    v = owned(s, Violation, id, user)
    if not v.context:
        raise HTTPException(409, "This element is inside a frame or component that cannot be edited here.")
    return {"id": start_repair(s, v)}


@app.post("/api/scans/{id}/repair-top", status_code=202)
def repair_top(id: int, user=Depends(current_user), s=Depends(db)):
    x = owned(s, Scan, id, user)
    todo = sorted((v for p in x.pages for v in p.violations if v.context and not v.runs), key=lambda v: -v.priority)[:5]
    return {"started": len([start_repair(s, v) for v in todo])}


@app.get("/api/violations/{id}")
def violation(id: int, user=Depends(current_user), s=Depends(db)):
    v = owned(s, Violation, id, user)
    return {**violation_row(v), "help_url": v.help_url, "html": v.html, "context": v.context, "page_url": v.page.url, "scan_id": v.page.scan_id,
            "runs": [{"id": r.id, "status": r.status, "step": r.step, "error": r.error, "model": r.model, "cost_usd": r.cost_usd, "seconds": r.seconds, "created_at": r.created_at,
                      "candidates": [{k: getattr(c, k) for k in ("id", "code", "css", "reason", "risk", "confidence", "mode", "rank", "score", "verdict", "evidence", "approval")}
                                     | {"decisions": [{"decision": d.decision, "comment": d.comment, "at": d.created_at} for d in c.decisions]} for c in r.candidates]} for r in v.runs]}


# ---- Module 9: human approval ----
@app.post("/api/candidates/{id}/decision")
def decide(id: int, body: Choice, user=Depends(current_user), s=Depends(db)):
    c = owned(s, Candidate, id, user)
    if body.decision == "approved":
        if c.verdict == "reject":
            raise HTTPException(409, "This candidate failed validation, so it cannot be approved.")
        for r in c.run.violation.runs:  # one approved repair per problem
            for other in r.candidates:
                if other.approval == "approved" and other.id != c.id:
                    other.approval = "pending"
    c.approval = body.decision
    s.add(Decision(candidate_id=c.id, user_id=user.id, decision=body.decision, comment=body.comment))
    s.commit()
    return {"approval": c.approval}


# ---- Module 10: reports and history ----
@app.get("/api/projects/{id}/history")
def history(id: int, user=Depends(current_user), s=Depends(db)):
    p = owned(s, Project, id, user)
    rows = [{"at": d.created_at, "decision": d.decision, "comment": d.comment, "rule": v.rule, "violation_id": v.id, "score": c.score, "verdict": c.verdict, "scan_id": x.id}
            for x in p.scans for g in x.pages for v in g.violations for r in v.runs for c in r.candidates for d in c.decisions]
    return sorted(rows, key=lambda r: r["at"], reverse=True)


@app.post("/api/pages/{id}/export")
def export_page(id: int, user=Depends(current_user), s=Depends(db)):
    page = owned(s, Page, id, user)
    chosen = [(v, c) for v in page.violations for r in v.runs for c in r.candidates if c.approval == "approved"]
    fixes = [{"rule": v.rule, "selector": v.selector, "context": v.context, "code": c.code, "css": c.css} for v, c in chosen if c.mode == "source"]
    manual = [{"rule": v.rule, "selector": v.selector, "code": c.code, "css": c.css} for v, c in chosen if c.mode == "dom"]
    if not chosen:
        raise HTTPException(409, "Approve at least one repair first.")
    if not fixes:
        return {"html": "", "diff": "", "manual": manual, "problems": [], "not_applied": []}
    with chromium() as browser:
        return {**export(browser, page.url, page.source_html, fixes), "manual": manual}


@app.get("/api/scans/{id}/report")
def report(id: int, user=Depends(current_user), s=Depends(db)):
    """A single printable HTML file with the evidence behind every decision."""
    x = owned(s, Scan, id, user)
    e = lambda t: h.escape(str(t))
    out = [f"<h1>SafeWebGPT report</h1><p>{e(x.project.name)}: {e(x.url)}<br>Scanned {x.created_at:%d %b %Y %H:%M} UTC</p>",
           "<p>Automatic tests find only part of all accessibility problems. This report is not proof of WCAG conformance.</p>"]
    if settings.llm_provider == "demo" or any("demo" in r.model for p in x.pages for v in p.violations for r in v.runs):
        out.append("<p><strong>Some or all repairs came from demo rules, not from an LLM.</strong></p>")
    for p in x.pages:
        out.append(f"<h2>{e(p.title or p.url)}</h2><p>{e(p.url)}: {len(p.violations)} problems, {len(p.runtime_errors)} runtime errors</p>")
        for v in p.violations:
            out.append(f"<h3>{e(v.help)}</h3><p>{e(v.rule)}, {e(v.impact)}, WCAG {e(', '.join(v.wcag) or 'n/a')}</p><pre>{e(v.html[:600])}</pre>")
            for c in (v.runs[0].candidates if v.runs else []):
                ev = c.evidence
                out.append(f"<p><strong>Candidate {c.rank}: {e(c.verdict)}, score {c.score:g}, decision {e(c.approval)}</strong><br>{e(c.reason)}<br>{e(' '.join(ev.get('reasons', [])))}"
                           + (f"<br>Problems {ev['violations_before']} to {ev['violations_after']}, {ev['controls_tested']} controls tested" if "violations_before" in ev else "")
                           + f"</p><pre>{e(c.code)}{e(chr(10) + c.css if c.css else '')}</pre>")
                out += [f"<p>{d.created_at:%d %b %Y %H:%M} UTC: {e(d.decision)}. {e(d.comment)}</p>" for d in c.decisions]
    css = "body{font:16px/1.5 Verdana,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#111}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f3f0;padding:10px}h2{border-top:2px solid;padding-top:16px}"
    return {"html": f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>SafeWebGPT report</title><style>{css}</style></head><body>{''.join(out)}</body></html>"}


@app.get("/api/metrics")
def metrics(user=Depends(current_user), s=Depends(db)):
    """Live figures from this user's own work. Controlled comparisons are in the evaluation."""
    mine = select(Candidate.id).join(RepairRun).join(Violation).join(Page).join(Scan).join(Project).where(Project.user_id == user.id)
    runs = select(RepairRun.id).join(Violation).join(Page).join(Scan).join(Project).where(Project.user_id == user.id, RepairRun.status == "done")
    count = lambda *w: s.scalar(select(func.count()).select_from(Candidate).where(Candidate.id.in_(mine), *w))
    yes, no = count(Candidate.approval == "approved"), count(Candidate.approval == "rejected")
    seconds, cost, n = s.execute(select(func.avg(RepairRun.seconds), func.sum(RepairRun.cost_usd), func.count()).where(RepairRun.id.in_(runs))).one()
    return {"candidates": count(), "passed": count(Candidate.verdict != "reject"), "blocked": count(Candidate.verdict == "reject"), "approved": yes, "rejected": no,
            "approval_rate": yes / (yes + no) if yes + no else None, "runs": n, "average_seconds": float(seconds or 0), "cost_usd": float(cost or 0)}


@app.get("/api/evaluation")
def evaluation(_=Depends(current_user)):
    f = settings.data_dir / "evaluation/latest.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


@app.get("/api/screens/{name}")
def picture(name: str, _=Depends(current_user)):
    # Names are random 128-bit values that are only given to the owner of the scan.
    f = settings.data_dir / "screens" / name
    if not re.fullmatch(r"[0-9a-f]{32}\.png", name) or not f.exists():
        raise HTTPException(404, "Not found.")
    return FileResponse(f)


app.mount("/demo", StaticFiles(directory=ROOT / "demo_site", html=True))
if (site := Path(ROOT / "static")).exists():
    app.mount("/assets", StaticFiles(directory=site / "assets"))

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        return FileResponse(site / "index.html")
