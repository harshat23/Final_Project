"""The whole workflow through the API, stored in PostgreSQL."""
import time

import httpx
import pytest

from .conftest import SITE


def client(email):
    c = httpx.Client(base_url="http://localhost:8000/api", timeout=60)
    r = c.post("/auth/register", json={"email": email, "password": "correct horse"})
    assert r.status_code == 201
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def wait(c, path, key):
    for _ in range(200):
        d = c.get(path).json()
        if d[key] in ("done", "failed"):
            return d
        time.sleep(0.3)
    pytest.fail("timed out")


def test_whole_workflow():
    c, other = client("a@example.com"), client("b@example.com")
    assert c.post("/auth/register", json={"email": "A@example.com", "password": "correct horse"}).status_code == 409
    assert c.post("/auth/login", json={"email": "a@example.com", "password": "wrong password"}).status_code == 401
    assert c.post("/auth/login", json={"email": "a@example.com", "password": "correct horse"}).status_code == 200
    assert httpx.get("http://localhost:8000/api/projects").status_code == 401

    pid = c.post("/projects", json={"name": "Bakery", "url": f"{SITE}/index.html"}).json()["id"]
    sid = c.post(f"/projects/{pid}/scans", json={"max_pages": 1}).json()["id"]
    scan = wait(c, f"/scans/{sid}", "status")
    assert scan["status"] == "done" and scan["violations"] == 6
    page = scan["page_list"][0]
    v = next(v for v in page["violations"] if v["rule"] == "button-name")
    assert c.post(f"/pages/{page['id']}/export").status_code == 409

    c.post(f"/violations/{v['id']}/repair")
    d = wait(c, f"/violations/{v['id']}", "run_status")
    cands = d["runs"][0]["candidates"]
    assert [x["rank"] for x in cands] == [1, 2, 3] and cands[2]["verdict"] == "reject"

    assert c.post(f"/candidates/{cands[2]['id']}/decision", json={"decision": "approved"}).status_code == 409
    assert c.post(f"/candidates/{cands[1]['id']}/decision", json={"decision": "approved"}).status_code == 200
    assert c.post(f"/candidates/{cands[0]['id']}/decision", json={"decision": "approved", "comment": "Checked <b>"}).status_code == 200
    d = c.get(f"/violations/{v['id']}").json()
    assert [x["approval"] for x in d["runs"][0]["candidates"]] == ["approved", "pending", "pending"]
    assert len(c.get(f"/projects/{pid}/history").json()) == 2

    out = c.post(f"/pages/{page['id']}/export").json()
    assert "aria-label" in out["diff"] and not out["problems"] and out["violations_after"] == 5
    report = c.get(f"/scans/{sid}/report").json()["html"]
    assert "Checked &lt;b&gt;" in report and "demo rules" in report
    assert c.get("/metrics").json()["approval_rate"] == 1
    pic = cands[0]["evidence"]["after_picture"]
    assert c.get(f"/screens/{pic}").headers["content-type"] == "image/png"
    assert c.get("/screens/..%2f..%2frequirements.txt").status_code == 404

    for method, path in [("GET", f"/projects/{pid}"), ("GET", f"/scans/{sid}"), ("GET", f"/scans/{sid}/report"), ("GET", f"/violations/{v['id']}"), ("POST", f"/violations/{v['id']}/repair"),
                         ("POST", f"/pages/{page['id']}/export"), ("GET", f"/projects/{pid}/history"), ("DELETE", f"/projects/{pid}")]:
        assert other.request(method, path).status_code == 404, path
    assert other.post(f"/candidates/{cands[0]['id']}/decision", json={"decision": "rejected"}).status_code == 404
    assert other.get("/projects").json() == []
    assert c.delete(f"/projects/{pid}").status_code == 204 and c.get(f"/scans/{sid}").status_code == 404


def test_blocked_address_fails_with_a_reason():
    c = client("c@example.com")
    pid = c.post("/projects", json={"name": "x", "url": "http://127.0.0.1:5432/"}).json()["id"]
    sid = c.post(f"/projects/{pid}/scans", json={}).json()["id"]
    scan = wait(c, f"/scans/{sid}", "status")
    assert scan["status"] == "failed" and "private address" in scan["error"]
