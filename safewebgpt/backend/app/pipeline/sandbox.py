"""Module 6: put a candidate into a private copy of the page. The live website is never changed.

"source" mode edits the HTML the server sent. "dom" mode is used for elements that the page's own
scripts create, and edits them in the loaded copy so their event handlers stay attached."""
import re

from bs4 import BeautifulSoup

SHARED = """
  const attrs = (code, tag) => {
    const d = new DOMParser().parseFromString(tag === 'html' || tag === 'body' ? code : '<template>' + code + '</template>', 'text/html');
    return tag === 'html' ? d.documentElement : tag === 'body' ? d.body : d.querySelector('template').content.firstElementChild;
  };
  const mark = (p, e, self) => { if (p.mark) e.setAttribute('data-swg-target', self ? 'self' : ''); };
  const put = (doc, el, p, keep) => {
    if (p.css) { const s = doc.createElement('style'); s.textContent = p.css; doc.head.append(s); }
    if (p.shallow) {
      const n = attrs(p.code, p.tag);
      if (!n || n.localName !== p.tag) return false;
      for (const a of n.attributes) el.setAttribute(a.name, a.value);
      mark(p, el, true); return true;
    }
    const t = doc.createElement('template'); t.innerHTML = p.code;
    const roots = [...t.content.children];
    if (!roots.length) return false;
    roots.forEach(r => mark(p, r, false));
    if (keep && roots.length === 1 && roots[0].localName === el.localName) {
      const n = roots[0], same = n.innerHTML === el.innerHTML;
      for (const a of [...el.attributes]) if (!n.hasAttribute(a.name)) el.removeAttribute(a.name);
      for (const a of n.attributes) el.setAttribute(a.name, a.value);
      if (!same) el.innerHTML = n.innerHTML;
    } else el.replaceWith(t.content);
    return true;
  };
"""
IN_SOURCE = "([source, patches]) => {" + SHARED + """
  const doc = new DOMParser().parseFromString(source, 'text/html');
  const els = patches.map(p => { try { return doc.querySelector(p.selector); } catch { return null; } });
  const ok = patches.map((p, i) => !!els[i] && doc.contains(els[i]) && put(doc, els[i], p, false));
  const d = doc.doctype ? '<!DOCTYPE ' + doc.doctype.name + '>\\n' : '';
  return {html: d + doc.documentElement.outerHTML, ok};
}"""
IN_DOM = "([p]) => {" + SHARED + "const el = document.querySelector(p.selector); return !!el && put(document, el, p, true); }"
SAME = """([source, p]) => {
  const doc = new DOMParser().parseFromString(source, 'text/html');
  let el; try { el = doc.querySelector(p.selector); } catch { return false; }
  if (!el) return false;
  const norm = s => s.replace(/\\s+/g, ' ').trim();
  const html = p.shallow ? el.cloneNode(false).outerHTML.replace(/<\\/[^>]+>$/, '') : el.outerHTML;
  return norm(html) === norm(p.html);
}"""


class Patcher:
    """Works on text in an empty page, so nothing from the website runs here."""

    def __init__(self, browser):
        self.page = browser.new_page()

    def mode(self, source: str, selector: str, ctx: dict) -> str:
        same = self.page.evaluate(SAME, [source, {"selector": selector, "shallow": ctx["shallow"], "html": ctx["html"]}])
        return "source" if same else "dom"

    def apply(self, source: str, patches: list[dict]) -> tuple[str, list[bool]]:
        r = self.page.evaluate(IN_SOURCE, [source, patches])
        return r["html"], r["ok"]


def patch(selector: str, ctx: dict, code: str, css: str = "", mark: bool = True) -> dict:
    return {"selector": selector, "shallow": ctx["shallow"], "tag": ctx["tag"], "code": code, "css": css, "mark": mark}


ACTIVE = {"script", "iframe", "frame", "object", "embed", "base", "meta", "link", "style", "template"}
LINKS = {"href", "src", "action", "formaction", "srcset", "xlink:href", "poster", "data", "background", "ping"}


def _facts(html: str):
    tags, handlers, urls = set(), set(), set()
    for t in BeautifulSoup(html, "html.parser").find_all(True):
        tags.add(t.name)
        for k, v in t.attrs.items():
            v = " ".join(v) if isinstance(v, list) else v
            if k.startswith("on"):
                handlers.add((k, v))
            elif k in LINKS:
                urls.add(v.strip())
            elif k == "style" and re.search(r"url\(|expression|@import", v, re.I):
                urls.add(v)
    return tags, handlers, urls


def unsafe(original: str, code: str, css: str) -> str:
    """Refuse code that adds scripts, handlers or addresses the original did not have. Runs before the browser sees it."""
    if not code.strip():
        return "The candidate has no code."
    old, new = _facts(original), _facts(code)
    if not new[0]:
        return "The candidate is not HTML."
    if added := (new[0] & ACTIVE) - old[0]:
        return f"Adds active content: {', '.join(sorted(added))}."
    if new[1] - old[1]:
        return "Adds or changes an event handler."
    if [u for u in new[2] - old[2] if not re.fullmatch(r"#[\w-]*", u)]:
        return "Adds or changes a web address."
    if re.search(r"@import|url\(|expression|<|javascript:", css, re.I):
        return "The CSS loads outside content."
    return ""
