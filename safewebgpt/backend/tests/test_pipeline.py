"""The verification loop against real pages in a real browser."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import settings
from app.pipeline import engine
from app.pipeline.browser import GuardedPage
from app.pipeline.crawler import crawl
from app.pipeline.llm import RepairCandidate

from .conftest import SITE

make = lambda code, css="", risk="low": RepairCandidate(code=code, css=css, reason="test", risk=risk, confidence=0.9)


def problem(browser, page, rule, selector=""):
    p = next(crawl(browser, f"{SITE}/{page}", 1))
    return p, next(v for v in p["violations"] if v["rule"] == rule and selector in v["selector"])


def test_crawler_stays_on_site_and_orders_by_impact(browser):
    pages = list(crawl(browser, f"{SITE}/index.html", 5))
    assert len(pages) == 4
    for p in pages:
        scores = [v["priority"] for v in p["violations"]]
        assert scores == sorted(scores, reverse=True) and scores


def test_loop_blocks_harmful_repairs_and_ranks_the_good_one_first(browser):
    p, v = problem(browser, "index.html", "button-name")
    good = v["context"]["html"].replace("<button", '<button aria-label="Show opening hours"')
    ranked, picture = engine.verify(browser, p["url"], p["source"], v, [
        make('<button aria-label="Hours">x</button>'), make(good), make(good.replace("</button>", "<script>alert(1)</script></button>"))])
    assert picture and ranked[0]["code"] == good and ranked[0]["verdict"] == "review" and ranked[0]["mode"] == "source"
    assert [c["verdict"] for c in ranked[1:]] == ["reject", "reject"]
    assert any("#hours" in r for c in ranked[1:] for r in c["evidence"]["reasons"])


def test_runtime_error_and_form_damage_are_caught(browser):
    p, v = problem(browser, "index.html", "label")
    ranked, _ = engine.verify(browser, p["url"], p["source"], v, [make('<input type="email" aria-label="Email">')])
    e = ranked[0]["evidence"]
    assert e["fixed"] and e["functional_failures"] and ranked[0]["verdict"] == "reject"


def test_css_repair_passes(browser):
    p, v = problem(browser, "index.html", "color-contrast")
    ranked, _ = engine.verify(browser, p["url"], p["source"], v, [make(v["context"]["html"], ".soft{color:#5a4630 !important}")])
    assert ranked[0]["verdict"] == "accept", ranked[0]["evidence"]


def test_script_made_element_keeps_its_behaviour(browser):
    p, v = problem(browser, "classes.html", "color-contrast", "#book")
    ranked, _ = engine.verify(browser, p["url"], p["source"], v, [make(v["context"]["html"].replace("<button", '<button style="color:#1a1a1a"'))])
    assert ranked[0]["mode"] == "dom" and ranked[0]["verdict"] == "accept", ranked[0]["evidence"]


def test_deleting_the_element_is_not_a_repair(browser):
    p, v = problem(browser, "basket.html", "color-contrast")
    ranked, _ = engine.verify(browser, p["url"], p["source"], v, [make("<p></p>")])
    assert ranked[0]["verdict"] == "reject"


def test_export_keeps_formatting_and_combines_fixes(browser):
    p, a = problem(browser, "index.html", "button-name")
    b = next(v for v in p["violations"] if v["rule"] == "html-has-lang")
    c = next(v for v in p["violations"] if v["rule"] == "image-alt")
    fix = lambda v, old, new: {"rule": v["rule"], "selector": v["selector"], "context": v["context"], "code": v["context"]["html"].replace(old, new), "css": ""}
    out = engine.export(browser, p["url"], p["source"], [fix(a, "<button", '<button aria-label="Hours"'), fix(b, "<html", '<html lang="en"'), fix(c, "<img", '<img alt="Loaves"')])
    assert out["original_formatting"] and not out["problems"] and out["violations_after"] == out["violations_before"] - 3
    assert '<html lang="en">' in out["html"]


class Trap(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self):
        Trap.hits.append(self.path)
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/secret")
            return self.end_headers()
        body = b"""<html lang=en><title>t</title><img alt=x src=/away><form method=post action=/post><button>Pay</button></form>
          <script>fetch('/away').catch(()=>{});fetch('/post',{method:'POST'}).catch(()=>{});new WebSocket('ws://127.0.0.1:1/')</script></html>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        Trap.hits.append("POST " + self.path)

    def log_message(self, *a):
        pass


def test_pages_cannot_reach_private_addresses_or_send_data(browser, monkeypatch):
    s = ThreadingHTTPServer(("127.0.0.1", 0), Trap)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "allowed_private_hosts", f"localhost:{s.server_port}")
    with GuardedPage(browser, f"http://localhost:{s.server_port}/") as g:
        g.open()
        g.locked = True
        g.page.click("button")
        g.page.wait_for_timeout(200)
        assert any("/post" in e for e in g.events)
    s.shutdown()
    assert "/away" in Trap.hits and "/secret" not in Trap.hits and not any(h.startswith("POST") for h in Trap.hits)


def test_missing_page_has_a_clear_error(browser):
    with pytest.raises(RuntimeError, match="404"):
        next(crawl(browser, f"{SITE}/nothing.html", 1))
