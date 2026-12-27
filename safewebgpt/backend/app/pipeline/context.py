"""Module 4: collect the HTML, CSS and DOM around one violation.
Private values are swapped for placeholders before anything goes to the LLM."""
import re

COLLECT = """selector => {
  const el = document.querySelector(selector);
  if (!el) return null;
  const tag = e => { const c = e.cloneNode(false).outerHTML; return c.replace(/<\\/[^>]+>$/, ''); };
  const text = e => (e?.innerText || '').replace(/\\s+/g, ' ').trim();
  const s = getComputedStyle(el), css = {};
  for (const p of ['color','background-color','font-size','font-weight','display','opacity','outline-style','width','height']) css[p] = s.getPropertyValue(p);
  const rules = [];
  for (const sheet of document.styleSheets) { try { for (const r of sheet.cssRules) if (r.selectorText && el.matches(r.selectorText)) rules.push(r.cssText.slice(0, 400)); } catch {} }
  const up = []; for (let p = el.parentElement; p && up.length < 4; p = p.parentElement) up.push(tag(p).slice(0, 300));
  let h = null; for (const x of document.querySelectorAll('h1,h2,h3,h4')) if (x.compareDocumentPosition(el) & 4) h = x;
  let bg = el; while (bg && /rgba\\(0, 0, 0, 0\\)|transparent/.test(getComputedStyle(bg).backgroundColor)) bg = bg.parentElement;
  const shallow = /^(html|body|main)$/i.test(el.tagName) || el.outerHTML.length > 6000;
  return {html: shallow ? tag(el) : el.outerHTML, shallow, tag: el.tagName.toLowerCase(), parent: el.parentElement?.tagName.toLowerCase() || '',
    computed_css: css, painted_background: bg ? getComputedStyle(bg).backgroundColor : 'rgb(255, 255, 255)', css_rules: rules.slice(-8),
    ancestors: up, previous: el.previousElementSibling?.outerHTML.slice(0, 300) || '', next: el.nextElementSibling?.outerHTML.slice(0, 300) || '',
    heading: text(h).slice(0, 150), nearby_text: text(el.parentElement).slice(0, 400), page_title: document.title, page_lang: document.documentElement.lang,
    ids: [...document.querySelectorAll('[id]')].map(e => e.id).slice(0, 100)};
}"""


def extract(page, violation: dict) -> dict | None:
    if not violation["selector"]:
        return None  # inside an iframe or shadow root
    found = page.evaluate(COLLECT, violation["selector"])
    return found and {**found, "why": violation["why"]}


PRIVATE = [
    ("email", re.compile(r"[^\s@<>\"'=:]+@[^\s@<>\"']+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"(?<![\w#.])\+?\d[\d ().-]{7,}\d(?![\w%])")),
    ("token", re.compile(r"(?<=[?&=/])(?=[\w-]*\d)[\w-]{20,}")),
]
VALUE = re.compile(r"(<input\b[^>]*?\bvalue=\")([^\"]+)(\")", re.I)


class Mask:
    """Reversible, so the repaired code still holds the page's own text."""

    def __init__(self):
        self.real: dict[str, str] = {}

    def _swap(self, kind, value):
        for k, v in self.real.items():
            if v == value:
                return k
        key = f"PRIVATE_{kind.upper()}_{len(self.real) + 1}"
        self.real[key] = value
        return key

    def hide(self, data):
        if isinstance(data, dict):
            return {k: self.hide(v) for k, v in data.items()}
        if isinstance(data, list):
            return [self.hide(v) for v in data]
        if not isinstance(data, str):
            return data
        keep = ("submit", "button", "reset", "checkbox", "radio")
        data = VALUE.sub(lambda m: m[0] if any(f'type="{k}"' in m[0].lower() for k in keep) else m[1] + self._swap("value", m[2]) + m[3], data)
        for kind, pattern in PRIVATE:
            data = pattern.sub(lambda m: self._swap(kind, m[0]), data)
        return data

    def show(self, text: str) -> str:
        for key in sorted(self.real, key=len, reverse=True):
            text = text.replace(key, self.real[key])
        return text
