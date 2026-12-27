"""One guarded Chromium page. Every request passes through `_handle`, so a scanned
page cannot reach private addresses, and tests never send data to the live site."""
import ipaddress
import socket
from contextlib import contextmanager
from urllib.parse import urljoin, urlsplit

import httpx
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from ..config import ROOT, settings

AXE = (ROOT / "app/vendor/axe.min.js").read_text(encoding="utf-8")
REDIRECTS = (301, 302, 303, 307, 308)


class BlockedAddress(ValueError):
    pass


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedAddress("Only http and https addresses can be scanned.")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if f"{parts.hostname}:{port}".lower() in settings.private_hosts:
        return
    try:
        found = {a[4][0] for a in socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)}
    except (socket.gaierror, UnicodeError):
        raise BlockedAddress(f"The address {parts.hostname} could not be found.")
    if not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
        raise BlockedAddress(f"{parts.hostname} is a private address. Add it to ALLOWED_PRIVATE_HOSTS to scan it.")


def resolve(url: str) -> str:
    """Follow redirects, checking every hop, and return the final address."""
    for _ in range(6):
        check_url(url)
        with httpx.stream("GET", url, timeout=20, headers={"User-Agent": "Mozilla/5.0 SafeWebGPT"}) as r:
            if r.status_code not in REDIRECTS or "location" not in r.headers:
                return url
            url = urljoin(url, r.headers["location"])
    raise BlockedAddress("The address redirects too many times.")


@contextmanager
def chromium():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=settings.chromium_path or None)
        try:
            yield browser
        finally:
            browser.close()


class GuardedPage:
    def __init__(self, browser, url: str, override: str | None = None):
        self.url, self.override = url, override
        self.source: str | None = None
        self.errors: list[str] = []
        self.events: list[str] = []  # what the page tried to do after it was locked
        self.locked = False
        self._ok: dict[str, bool] = {}
        self.context = browser.new_context(viewport={"width": 1280, "height": 800}, bypass_csp=True,
                                           service_workers="block", accept_downloads=False)
        self.context.route("**/*", self._handle)
        self.context.route_web_socket("**/*", lambda ws: ws.close())
        self.page = self.context.new_page()
        self.page.set_default_timeout(15000)
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:300]))
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text[:300]))
        self.page.on("dialog", self._dialog)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.context.close()

    def _dialog(self, dialog):
        self.events.append(f"dialog {dialog.message[:80]}")
        dialog.dismiss()

    def _allowed(self, url: str) -> bool:
        host = urlsplit(url).netloc
        if host not in self._ok:
            try:
                check_url(url)
                self._ok[host] = True
            except BlockedAddress:
                self._ok[host] = False
        return self._ok[host]

    def _handle(self, route):
        req = route.request
        path = req.url.split("?")[0]
        try:
            main = req.is_navigation_request() and req.frame.parent_frame is None
        except PlaywrightError:  # a pop-up window whose frame does not exist yet
            main = True
        try:
            if self.locked and main:
                self.events.append(f"open {path}")
                return route.fulfill(status=204)  # the browser stays on the page
            if req.method not in ("GET", "HEAD"):
                self.events.append(f"{req.method} {path}")
                return route.abort()
            if main and self.override is not None:
                return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=self.override)
            url = req.url
            for _ in range(6):
                if not self._allowed(url):
                    return route.abort("blockedbyclient")
                res = route.fetch(url=url, max_redirects=0, timeout=15000)
                if res.status not in REDIRECTS or "location" not in res.headers:
                    break
                url = urljoin(url, res.headers["location"])
            else:
                return route.abort()
            if main:
                if res.status >= 400:
                    raise ValueError(f"The website answered with error {res.status}.")
                if "html" not in res.headers.get("content-type", ""):
                    raise ValueError("This address is not an HTML page.")
                if len(res.body()) > settings.max_source_bytes:
                    raise ValueError("This page is too large to scan.")
                self.source = res.text()
            route.fulfill(response=res)
        except (PlaywrightError, ValueError) as e:
            if main and not self.locked:
                self.load_error = str(e).splitlines()[0]
            try:
                route.abort()
            except PlaywrightError:
                pass

    def open(self):
        self.load_error = ""
        try:
            self.page.goto(self.url, wait_until="load", timeout=30000)
        except PlaywrightError as e:
            raise RuntimeError(self.load_error or f"The page did not load: {str(e).splitlines()[0]}")
        self.settle()
        return self

    def settle(self):
        try:
            self.page.wait_for_load_state("networkidle", timeout=2500)
        except PlaywrightError:
            pass

    def run_axe(self) -> dict:
        self.page.evaluate(AXE)
        return self.page.evaluate("""async () => {
          const r = await axe.run(document, {runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa'], elementRef: true, resultTypes: ['violations','incomplete']});
          const flat = l => l.flatMap(v => v.nodes.map(n => {
            const t = n.element && (n.element.closest('[data-swg-target]') || null);
            return {rule: v.id, impact: n.impact || v.impact || 'minor', help: v.help, help_url: v.helpUrl,
              wcag: v.tags.filter(x => /^wcag\\d{3,}$/.test(x)).map(x => x[4] + '.' + x[5] + '.' + x.slice(6)),
              selector: n.target.length === 1 && typeof n.target[0] === 'string' ? n.target[0] : '',
              why: n.failureSummary || '',
              on_target: !!t && (t.dataset.swgTarget !== 'self' || t === n.element)};
          }));
          return {violations: flat(r.violations), incomplete: flat(r.incomplete)};
        }""")
