"""Compare the four approaches from the evaluation plan.

    python -m evaluation.run [--pages evaluation/pages.txt] [--limit 10]

The backend must be running, because it serves the demo pages. Results go to data/evaluation:
latest.json (shown on the Evaluation page) and candidates.csv (one row per repair, for checking by hand).

Limits to state in the project report: the same validator that filters repairs also judges them, so
"regressions" for the validated approaches is zero by design. Check a sample of candidates.csv by hand
to measure what the validator misses."""
import argparse
import csv
import json
import time
from pathlib import Path

from app.config import settings
from app.models import now
from app.pipeline.browser import chromium
from app.pipeline.crawler import crawl
from app.pipeline.engine import verify
from app.pipeline.llm import LLMError, get_provider


def harmed(c: dict) -> bool:
    e = c["evidence"]
    return not e["applied"] or bool(e["new_violations"] or e["new_errors"] or e["functional_failures"] or e["invalid_dom"])


def good(c: dict) -> bool:
    return c["evidence"].get("fixed", False) and not harmed(c)


def calibration(cands: list[dict]) -> float | None:
    """Expected calibration error over five equal confidence bins."""
    if not cands:
        return None
    bins: dict[int, list] = {}
    for c in cands:
        bins.setdefault(min(4, int(c["confidence"] * 5)), []).append(c)
    gap = lambda b: abs(sum(c["confidence"] for c in b) / len(b) - sum(map(good, b)) / len(b))
    return sum(len(b) / len(cands) * gap(b) for b in bins.values())


def summarise(name: str, problems: int, chosen: list[dict], judged: list[dict], seconds: float, cost: float) -> dict:
    """`chosen` holds the repairs this approach would hand over; `judged` holds every repair it generated."""
    fixed = sum(c["evidence"].get("fixed", False) for c in chosen)
    added = sum(len(c["evidence"].get("new_violations", [])) for c in chosen)
    n = len(chosen)
    works = lambda c: c["evidence"]["applied"] and not c["evidence"]["functional_failures"] and not c["evidence"]["new_errors"]
    return {"name": name, "violation_reduction": (fixed - added) / problems, "fix_success_rate": sum(map(good, chosen)) / problems if judged else None,
            "regression_rate": sum(map(harmed, chosen)) / n if n else None, "functional_success": sum(map(works, chosen)) / n if n else None,
            "seconds_per_problem": seconds / problems, "cost_usd": cost, "approval_rate": sum(c["verdict"] != "reject" for c in chosen) / problems if judged else None,
            "calibration_error": calibration(judged)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", default=str(Path(__file__).with_name("pages.txt")))
    ap.add_argument("--limit", type=int, default=0, help="stop after this many problems")
    args = ap.parse_args()
    urls = [u.strip() for u in Path(args.pages).read_text(encoding="utf-8").splitlines() if u.strip() and not u.startswith("#")]
    llm, single, many, rows, skipped = get_provider(), [], [], [], 0
    t = {"scan": 0.0, "one": 0.0, "one_check": 0.0, "many": 0.0, "many_check": 0.0}
    cost = {"one": 0.0, "many": 0.0}
    pages, model = 0, ""

    def timed(key, work):
        start = time.monotonic()
        out = work()
        t[key] += time.monotonic() - start
        return out

    with chromium() as browser:
        for url in urls:
            page = timed("scan", lambda: next(crawl(browser, url, 1)))
            pages += 1
            for v in page["violations"]:
                if not v["context"] or (args.limit and len(single) >= args.limit):
                    continue
                try:
                    one = timed("one", lambda: llm.generate(v, 1))
                    more = timed("many", lambda: llm.generate(v, settings.candidates_per_violation))
                except LLMError as e:
                    print(f"skipped {v['rule']}: {e}")
                    skipped += 1
                    continue
                if not one.candidates or not more.candidates:
                    skipped += 1
                    continue
                model = more.model
                cost["one"] += one.cost_usd
                cost["many"] += more.cost_usd
                a = timed("one_check", lambda: verify(browser, page["url"], page["source"], v, one.candidates)[0])
                b = timed("many_check", lambda: verify(browser, page["url"], page["source"], v, more.candidates)[0])
                single.append(a[0])
                many.append(b)
                for kind, group in (("single", a), ("multiple", b)):
                    rows += [{"page": page["url"], "rule": v["rule"], "selector": v["selector"], "set": kind, "rank": c["rank"], "verdict": c["verdict"], "score": c["score"],
                              "confidence": c["confidence"], "risk": c["risk"], "original": v["context"]["html"], "code": c["code"], "css": c["css"],
                              "reasons": " ".join(c["evidence"]["reasons"]), "correct_by_hand": ""} for c in group]
                print(f"{len(single):3} {v['rule']:20} single: {a[0]['verdict']:7} best of {len(b)}: {b[0]['verdict']}")
    n = len(single)
    if not n:
        raise SystemExit("No problem could be evaluated.")
    passed = lambda cs: [c for c in cs if c["verdict"] != "reject"]
    result = {
        "created_at": now().isoformat(), "model": model, "demo": llm.name == "demo", "pages": pages, "problems": n, "skipped": skipped,
        "approval_note": "Approval rate is the share of problems with a repair that the tests would let a person approve. Repairs that were blocked by the tests are not handed over by the last two approaches, so their regressions are zero by design.",
        "rows": [
            summarise("Rule-based scanner only", n, [], [], t["scan"], 0),
            summarise("Single LLM repair without validation", n, single, single, t["one"], cost["one"]),
            summarise("LLM repair with independent validation", n, passed(single), single, t["one"] + t["one_check"], cost["one"]),
            summarise("Multiple candidates with validation and ranking", n, passed([b[0] for b in many]), [c for b in many for c in b], t["many"] + t["many_check"], cost["many"]),
        ],
    }
    out = settings.data_dir / "evaluation"
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    with open(out / "candidates.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    print(f"\n{n} problems on {pages} pages, {skipped} skipped. Saved to {out}")
    for r in result["rows"]:
        print(f"{r['name']:50} reduction {r['violation_reduction']:.0%}  success {r['fix_success_rate'] if r['fix_success_rate'] is None else round(r['fix_success_rate'], 2)}")


if __name__ == "__main__":
    main()
