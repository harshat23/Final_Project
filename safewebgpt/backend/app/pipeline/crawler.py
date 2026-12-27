"""Modules 2 and 3: crawl pages with Playwright, detect violations with axe-core and prioritise them."""
from urllib.parse import urldefrag, urlsplit

from . import context
from .browser import GuardedPage, resolve

IMPACT = {"critical": 4, "serious": 3, "moderate": 2, "minor": 1}


def prioritise(violations: list[dict]) -> list[dict]:
    """Impact first, then rules that affect more elements."""
    counts: dict[str, int] = {}
    for v in violations:
        counts[v["rule"]] = counts.get(v["rule"], 0) + 1
    for v in violations:
        v["priority"] = IMPACT.get(v["impact"], 1) * 100 + min(counts[v["rule"]], 99)
    return sorted(violations, key=lambda v: -v["priority"])


def crawl(browser, url: str, max_pages: int):
    """Yield one result per page, following links on the same website."""
    start = resolve(url)
    site, queue, seen = urlsplit(start).netloc, [start], {urldefrag(start)[0]}
    done = 0
    while queue and done < max_pages:
        target = queue.pop(0)
        try:
            with GuardedPage(browser, target) as g:
                g.open()
                links = g.page.evaluate("() => [...document.querySelectorAll('a[href]')].map(a => a.href)")
                title = g.page.title()
                found = g.run_axe()["violations"]
                for v in found:
                    v["context"] = context.extract(g.page, v)
                shot = g.page.screenshot()  # last, because taking a picture can leave marks on form fields
                result = {"url": target, "title": title, "source": g.source, "errors": g.errors, "screenshot": shot,
                          "violations": prioritise(found)}
        except RuntimeError:
            if done == 0:
                raise
            continue  # one broken link should not stop the scan
        done += 1
        yield result
        for link in links:
            link = urldefrag(link)[0]
            if link not in seen and urlsplit(link).netloc == site and urlsplit(link).scheme in ("http", "https"):
                seen.add(link)
                queue.append(link)
