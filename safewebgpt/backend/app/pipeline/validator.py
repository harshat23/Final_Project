"""Module 7: measure a sandboxed page and compare it with the untouched page.
Nothing here asks the LLM: axe-core, Playwright and an HTML parser decide."""
import json
from collections import Counter

import html5lib

from .browser import GuardedPage
from .crawler import IMPACT
from .sandbox import IN_DOM

CONTROLS = "a[href],button,input:not([type=hidden]),select,textarea,summary,[onclick],[role=button],[role=link],[role=tab],[role=checkbox]"
ABOUT = """e => {
  const r = e.getBoundingClientRect(), t = (e.getAttribute('type') || 'text').toLowerCase(), n = e.localName;
  const click = n === 'button' || e.getAttribute('role') === 'button' || (n === 'input' && /^(submit|button|reset|image)$/.test(t)) || (e.hasAttribute('onclick') && n !== 'a' && n !== 'input');
  const visible = r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden';
  if (visible) e.focus({preventScroll: true});
  return {kind: click ? 'button' : n === 'a' ? 'link' : n === 'input' ? 'input ' + t : n, id: e.id, href: n === 'a' ? e.getAttribute('href') || '' : '', name: e.getAttribute('name') || '',
    visible, disabled: !!e.disabled, focusable: document.activeElement === e};
}"""
ACT = """async e => {
  const t = (e.getAttribute('type') || 'text').toLowerCase(), n = e.localName;
  if (n === 'textarea' || (n === 'input' && /^(text|email|search|tel|url|password|number)$/.test(t))) {
    const old = e.value, v = t === 'number' ? '1' : 'test'; e.value = v; e.dispatchEvent(new Event('input', {bubbles: true}));
    const ok = e.value === v; e.value = old; return ok ? ['typing works'] : ['typing changed'];
  }
  if (n === 'select') return ['options ' + e.options.length];
  if (n === 'input' && /^(checkbox|radio)$/.test(t)) { const was = e.checked; e.click(); const now = e.checked; if (was !== now && t === 'checkbox') e.click(); return [was !== now ? 'toggles' : 'no change']; }
  if (n === 'input' && !/^(submit|button|reset|image)$/.test(t)) return ['present'];
  const seen = new Set(), hash = location.hash;
  const o = new MutationObserver(l => l.forEach(m => { const b = m.target.nodeType === 1 ? m.target : m.target.parentElement; const a = b?.closest('[id]'); seen.add('changes ' + (a && a !== e ? '#' + a.id : 'page')); }));
  o.observe(document.documentElement, {subtree: true, childList: true, attributes: true, characterData: true});
  e.click();
  await new Promise(r => setTimeout(r, 80));
  o.disconnect();
  if (location.hash !== hash) seen.add('jumps ' + location.hash);
  return [...seen].sort();
}"""
FACTS = """() => {
  const ids = {}, broken = [];
  for (const e of document.querySelectorAll('[id]')) ids[e.id] = (ids[e.id] || 0) + 1;
  for (const a of ['for','aria-labelledby','aria-describedby','aria-controls','aria-owns']) for (const e of document.querySelectorAll('[' + a + ']'))
    for (const i of e.getAttribute(a).split(/\\s+/)) if (i && !ids[i]) broken.push(a + ' ' + i);
  const t = document.querySelector('[data-swg-target]'), r = t?.getBoundingClientRect();
  return {duplicate_ids: Object.keys(ids).filter(i => ids[i] > 1), broken_references: broken, words: document.body.innerText.split(/\\s+/).filter(Boolean),
    height: document.documentElement.scrollHeight, target_visible: r ? r.width > 0 && r.height > 0 : null};
}"""


def measure(browser, url: str, html: str, dom_patch: dict | None = None, shot_selector: str = "", limit: int = 30) -> dict:
    with GuardedPage(browser, url, override=html) as g:
        g.open()
        applied = True
        if dom_patch:
            applied = g.page.evaluate(IN_DOM, [dom_patch])
            g.page.wait_for_timeout(100)
        axe = g.run_axe()
        facts = g.page.evaluate(FACTS)
        shot = b""
        if shot_selector:
            el = g.page.query_selector(shot_selector)
            if el:
                el.evaluate("e => e.scrollIntoView({block: 'center'})")
            shot = g.page.screenshot()
        # From here on the page may not leave or send anything. Each attempt is recorded instead.
        g.locked = True
        probes = []
        for el in g.page.query_selector_all(CONTROLS)[:limit]:
            if not el.evaluate("e => e.isConnected"):
                continue
            about = el.evaluate(ABOUT)
            effect = []
            if about["visible"] and not about["disabled"]:
                g.events.clear()
                effect = el.evaluate(ACT)
                effect = sorted(effect + list(dict.fromkeys(g.events)))
            probes.append({**about, "effect": effect})
        return {"applied": applied, "axe": axe, "facts": facts, "errors": list(g.errors), "probes": probes, "screenshot": shot}


def baseline(browser, url: str, html: str, shot_selector: str = "") -> dict:
    """Measure the untouched page twice. What differs between the runs is unstable (clocks, sliders,
    adverts) and is not held against a candidate."""
    a, b = measure(browser, url, html, shot_selector=shot_selector), measure(browser, url, html)
    other = [json.dumps(p, sort_keys=True) for p in b["probes"]]
    stable = [p for p in a["probes"] if json.dumps(p, sort_keys=True) in other]
    words = Counter(a["facts"]["words"]) & Counter(b["facts"]["words"])
    return {**a, "probes": stable, "unstable": len(a["probes"]) - len(stable), "words": words, "errors": list((Counter(a["errors"]) | Counter(b["errors"])).elements())}


def _match(old: dict, new: dict) -> bool:
    return (all(old[k] == new[k] for k in ("kind", "href", "name", "disabled", "effect")) and old["id"] in ("", new["id"])
            and new["visible"] >= old["visible"] and new["focusable"] >= old["focusable"])


def _describe(p: dict) -> str:
    label = p["kind"] + (f" #{p['id']}" if p["id"] else f" {p['href'] or p['name']}".rstrip())
    return f"{label}: expected {', '.join(p['effect']) or ('focus' if p['focusable'] else 'no change')}"


def parse_errors(code: str, parent: str, shallow: bool) -> int:
    parser = html5lib.HTMLParser(strict=False)
    if shallow:
        return 0
    parser.parseFragment(code, container=parent or "div")
    return len(parser.errors)


def compare(rule: str, before: dict, after: dict, original: str, code: str, ctx: dict) -> dict:
    old, new = (Counter(v["rule"] for v in m["axe"]["violations"]) for m in (before, after))
    weight = lambda m: sum(IMPACT.get(v["impact"], 1) for v in m["axe"]["violations"])
    left = list(after["probes"])
    broken = []
    for p in before["probes"]:
        hit = next((q for q in left if _match(p, q)), None)
        if hit:
            left.remove(hit)
        else:
            broken.append(_describe(p))
    lost = before["words"] - Counter(after["facts"]["words"])
    if lost:
        broken.append("Visible text removed: " + " ".join(list(lost)[:12]))
    if after["facts"]["target_visible"] is False and ctx["tag"] not in ("html", "head", "title"):
        broken.append("The repaired element is no longer visible.")
    invalid = [f"Duplicate id {i}" for i in set(after["facts"]["duplicate_ids"]) - set(before["facts"]["duplicate_ids"])]
    invalid += [f"Broken reference {i}" for i in set(after["facts"]["broken_references"]) - set(before["facts"]["broken_references"])]
    if parse_errors(code, ctx["parent"], ctx["shallow"]) > parse_errors(original, ctx["parent"], ctx["shallow"]):
        invalid.append("The candidate is not well-formed HTML.")
    height = abs(after["facts"]["height"] - before["facts"]["height"]) / max(before["facts"]["height"], 1)
    return {
        "applied": after["applied"],
        "fixed": after["applied"] and new[rule] < old[rule] and not any(v["rule"] == rule and v["on_target"] for v in after["axe"]["violations"]),
        "undecided": any(v["rule"] == rule and v["on_target"] for v in after["axe"]["incomplete"]),
        "violations_before": sum(old.values()), "violations_after": sum(new.values()),
        "weight_before": weight(before), "weight_after": weight(after),
        "new_violations": [f"{r} ({n})" for r, n in (new - old).items()],
        "new_errors": list((Counter(after["errors"]) - Counter(before["errors"])).elements())[:10],
        "functional_failures": broken[:15], "controls_tested": len(before["probes"]), "controls_unstable": before["unstable"],
        "invalid_dom": invalid[:15], "layout_change": round(height, 3),
    }
