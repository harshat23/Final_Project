import json

import anthropic
import httpx2
import pytest

from app.config import settings
from app.pipeline import knowledge, ranking, sandbox
from app.pipeline.browser import BlockedAddress, check_url
from app.pipeline.context import Mask
from app.pipeline.llm import ClaudeProvider, LLMError

CTX = {"html": '<input type="email" name="email" value="priya@example.com">', "shallow": False, "tag": "input", "parent": "form", "nearby_text": "Call 555-010-4477", "ids": []}
VIOLATION = {"rule": "label", "impact": "critical", "help": "Form elements must have labels", "wcag": ["4.1.2"], "selector": "input", "html": CTX["html"], "context": CTX}


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://169.254.169.254/latest", "http://localhost:5432/", "http://[::1]/", "http://10.0.0.8/", "http://0.0.0.0/", "file:///etc/passwd", "ftp://example.com/"])
def test_private_addresses_are_blocked(url):
    with pytest.raises(BlockedAddress):
        check_url(url)


def test_mask_is_reversible():
    m = Mask()
    hidden = m.hide({"html": CTX["html"], "list": ["Call 555-010-4477", "/reset?t=8f3a99c2d18f3a99c2d1aa"]})
    text = json.dumps(hidden)
    assert "priya" not in text and "4477" not in text and "8f3a99" not in text
    assert m.show(hidden["html"]) == CTX["html"]


@pytest.mark.parametrize("code,css", [
    ("", ""), ("just text", ""), ('<input name="email"><script>x()</script>', ""), ('<input name="email" onfocus="x()">', ""), ('<img src="https://evil.test/x.png">', ""),
    ('<a href="javascript:x()">a</a>', ""), ("<input>", "@import 'https://evil.test'"), ("<input>", "a{background:url(//evil.test)}"), ("<input>", "</style><script>"),
    ('<input style="background:url(//evil.test)">', "")])
def test_unsafe_candidates_are_refused(code, css):
    assert sandbox.unsafe(CTX["html"], code, css)


def test_safe_candidate_is_allowed():
    assert sandbox.unsafe('<a href="/x" onclick="go()"></a>', '<a href="/x" onclick="go()" aria-label="Basket"></a>', "a{color:#111}") == ""


def test_ranking_puts_verdict_before_score():
    c = lambda v, s: {"verdict": v, "score": s, "risk": "low", "code": "x"}
    assert [x["verdict"] for x in ranking.order([c("reject", 95), c("review", 80), c("accept", 86)])] == ["accept", "review", "reject"]


def test_retrieval_finds_the_right_guidance():
    assert knowledge.retrieve({"rule": "color-contrast", "help": "Elements must meet contrast ratio", "wcag": ["1.4.3"]})[0]["id"] == "1.4.3"


def fake_claude(stop="end_turn", text=None, status=200):
    seen = []

    def answer(request):
        seen.append(json.loads(request.content))
        if status != 200:
            return httpx2.Response(status, json={"type": "error", "error": {"type": "authentication_error", "message": "bad key"}})
        code = '<label>Email <input type="email" name="email" value="PRIVATE_VALUE_1"></label>'
        body = text or json.dumps({"candidates": [{"code": code, "css": "", "reason": "Visible label.", "risk": "low", "confidence": 1.7}]})
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": settings.llm_model, "stop_reason": stop, "stop_sequence": None,
                                          "content": [{"type": "text", "text": body}], "usage": {"input_tokens": 1000, "output_tokens": 500}})

    client = anthropic.Anthropic(api_key="test", max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(answer)))
    return ClaudeProvider(client), seen


def test_claude_request_hides_private_data_and_answer_restores_it():
    provider, seen = fake_claude()
    g = provider.generate(VIOLATION, 3)
    sent = json.dumps(seen[0])
    assert "priya" not in sent and "4477" not in sent
    assert seen[0]["output_config"]["format"]["type"] == "json_schema"
    assert 'value="priya@example.com"' in g.candidates[0].code
    assert g.candidates[0].confidence == 1.0
    assert g.cost_usd == pytest.approx(0.014)


@pytest.mark.parametrize("args", [{"stop": "refusal"}, {"stop": "max_tokens"}, {"text": "sorry"}, {"status": 401}])
def test_claude_failures_become_clear_errors(args):
    with pytest.raises(LLMError):
        fake_claude(**args)[0].generate(VIOLATION, 1)
