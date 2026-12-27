"""The verification loop: apply each candidate in the sandbox, validate, score and rank."""
import difflib
import re

from bs4 import BeautifulSoup

from . import ranking, sandbox, validator
from .llm import RepairCandidate


def diff(old: str, new: str, name: str = "element") -> str:
    split = lambda s: s.replace("><", ">\n<").splitlines() if name == "element" else s.splitlines()
    return "\n".join(difflib.unified_diff(split(old), split(new), f"a/{name}", f"b/{name}", lineterm=""))


def blocked(c: RepairCandidate, why: str) -> dict:
    return {**c.model_dump(), "mode": "source", "score": 0.0, "verdict": "reject", "screenshot": b"",
            "evidence": {"applied": False, "reasons": [why], "score": {"parts": {}, "risk_penalty": 0, "total": 0}}}


def verify(browser, url: str, source: str, violation: dict, candidates: list[RepairCandidate], step=lambda text: None) -> tuple[list[dict], bytes]:
    """Return ranked candidates with evidence, and a picture of the page before any change."""
    ctx, patcher = violation["context"], sandbox.Patcher(browser)
    clean, _ = patcher.apply(source, [])
    mode = patcher.mode(source, violation["selector"], ctx)
    step("Measuring the original page")
    before = validator.baseline(browser, url, clean, violation["selector"])
    out = []
    for i, c in enumerate(candidates, 1):
        step(f"Testing candidate {i} of {len(candidates)}")
        if why := sandbox.unsafe(ctx["html"], c.code, c.css):
            out.append(blocked(c, why))
            continue
        p = sandbox.patch(violation["selector"], ctx, c.code, c.css)
        try:
            if mode == "source":
                html, ok = patcher.apply(source, [p])
                after = validator.measure(browser, url, html, shot_selector="[data-swg-target]", limit=45)
                after["applied"] = ok[0]
            else:
                after = validator.measure(browser, url, clean, dom_patch=p, shot_selector="[data-swg-target]", limit=45)
        except Exception as e:  # a candidate that breaks the page must not stop the others
            out.append(blocked(c, f"The page stopped working in the sandbox: {str(e).splitlines()[0][:200]}"))
            continue
        ev = validator.compare(violation["rule"], before, after, ctx["html"], c.code, ctx)
        points = ranking.score(ev, ctx["html"], c.code, c.css, c.risk)
        result, reasons = ranking.verdict(violation["rule"], ev, points["total"], c.risk)
        out.append({**c.model_dump(), "mode": mode, "score": points["total"], "verdict": result, "screenshot": after["screenshot"],
                    "evidence": {**ev, "score": points, "reasons": reasons, "diff": diff(ctx["html"], c.code)}})
    patcher.page.close()
    return ranking.order(out), before["screenshot"]


def _open_tag(original: str, code: str) -> str:
    old, new = (BeautifulSoup(x, "html.parser").find(True) for x in (original, code))
    old.attrs.update(new.attrs)
    old.clear()
    return str(old).removesuffix(f"</{old.name}>")


OPEN = re.compile(r"""\s*<[a-zA-Z][^\s>/]*(?:"[^"]*"|'[^']*'|[^>"'])*>""")


def _smallest(old: str, new: str) -> tuple[str, str]:
    """When only the opening tag changed, replace just that, so the element's content stays as the developer wrote it."""
    a, b = OPEN.match(old), OPEN.match(new)
    return (a[0], b[0]) if a and b and old[a.end():].strip() == new[b.end():].strip() else (old, new)


def export(browser, url: str, source: str, fixes: list[dict]) -> dict:
    """Combine all approved fixes for one page and test them together, since fixes can affect each other."""
    patcher = sandbox.Patcher(browser)
    clean, _ = patcher.apply(source, [])
    patches = [sandbox.patch(f["selector"], f["context"], f["code"], f["css"], mark=False) for f in fixes]
    html, ok = patcher.apply(source, patches)
    # Prefer editing the original text, so the developer's own formatting is kept.
    text, exact = source, all(ok)
    for f in fixes:
        old = f["context"]["html"]
        new = _open_tag(old, f["code"]) if f["context"]["shallow"] else f["code"]
        old, new = _smallest(old, new)
        exact = exact and text.count(old) == 1 and (not f["css"] or text.count("</head>") == 1)
        if exact:
            text = text.replace(old, new)
            if f["css"]:
                text = text.replace("</head>", f"<style>{f['css']}</style>\n</head>")
    final, base = (text, source) if exact else (html, clean)
    before, after = validator.baseline(browser, url, base), validator.measure(browser, url, final, limit=60)
    ctx = {"tag": "html", "shallow": True, "parent": ""}
    ev = validator.compare(fixes[0]["rule"], before, after, "", "", ctx)
    problems = ev["new_violations"] + ev["new_errors"] + ev["functional_failures"] + ev["invalid_dom"]
    return {"html": final, "diff": diff(base, final, "index.html"), "original_formatting": exact,
            "not_applied": [f["rule"] for f, done in zip(fixes, ok) if not done],
            "violations_before": ev["violations_before"], "violations_after": ev["violations_after"], "problems": problems}
