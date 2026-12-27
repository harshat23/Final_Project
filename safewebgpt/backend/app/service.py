"""Runs scans and repairs in the background and stores every result."""
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from .config import settings
from .models import Candidate, Page, RepairRun, Scan, Session, Violation
from .pipeline import engine
from .pipeline.browser import chromium
from .pipeline.crawler import crawl
from .pipeline.llm import get_provider

log = logging.getLogger("safewebgpt")
# Two browsers at a time keeps an 8 GB computer responsive.
pool = ThreadPoolExecutor(max_workers=2)


def save_picture(data: bytes) -> str:
    if not data:
        return ""
    folder = settings.data_dir / "screens"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.png"
    (folder / name).write_bytes(data)
    return name


def as_dict(v: Violation) -> dict:
    return {k: getattr(v, k) for k in ("rule", "impact", "help", "wcag", "selector", "html", "context")}


def _plain(e: Exception) -> str:
    if isinstance(e, (ValueError, RuntimeError)):
        return str(e)[:500]
    log.exception("Job failed")
    return f"Something went wrong: {type(e).__name__}. The server log has the details."


def run_scan(scan_id: int):
    with Session() as db:
        scan = db.get(Scan, scan_id)
        if not scan:
            return
        scan.status = "running"
        db.commit()
        try:
            with chromium() as browser:
                for p in crawl(browser, scan.url, scan.max_pages):
                    page = Page(scan_id=scan.id, url=p["url"], title=p["title"], source_html=p["source"].replace("\x00", ""),
                                runtime_errors=p["errors"], screenshot=save_picture(p["screenshot"]))
                    for v in p["violations"]:
                        ctx = v["context"] or {}
                        page.violations.append(Violation(
                            rule=v["rule"], impact=v["impact"], help=v["help"], help_url=v["help_url"], wcag=v["wcag"], selector=v["selector"],
                            html=ctx.get("html", ""), context=ctx, priority=v["priority"]))
                    db.add(page)
                    db.commit()
            scan.status = "done"
        except Exception as e:
            db.rollback()
            scan.status, scan.error = "failed", _plain(e)
        db.commit()


def run_repair(run_id: int):
    with Session() as db:
        run = db.get(RepairRun, run_id)
        if not run:
            return

        def step(text):
            run.step = text
            db.commit()

        run.status = "running"
        step("Asking for repair candidates")
        started = time.monotonic()
        try:
            v = run.violation
            data = as_dict(v)
            g = get_provider().generate(data, settings.candidates_per_violation)
            run.model, run.input_tokens, run.output_tokens, run.cost_usd = g.model, g.input_tokens, g.output_tokens, g.cost_usd
            with chromium() as browser:
                ranked, picture = engine.verify(browser, v.page.url, v.page.source_html, data, g.candidates, step)
            before = save_picture(picture)
            for c in ranked:
                shot = c.pop("screenshot")
                c["evidence"].update(before_picture=before, after_picture=save_picture(shot), notes=[{k: n[k] for k in ("title", "url")} for n in g.notes])
                run.candidates.append(Candidate(**c))
            run.status, run.step = "done", ""
        except Exception as e:
            db.rollback()
            run.status, run.error = "failed", _plain(e)
        run.seconds = round(time.monotonic() - started, 1)
        db.commit()
