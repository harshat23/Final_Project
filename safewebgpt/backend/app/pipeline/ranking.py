"""Module 8: turn validation evidence into a score, a verdict and an order."""
import difflib

# Points out of 100. A failed safety check also blocks the candidate, whatever its score.
WEIGHTS = {"Target problem fixed": 40, "Overall improvement": 15, "No new violations": 15, "No new runtime errors": 10,
           "Functions still work": 10, "Valid DOM": 5, "Small change": 5}
RISK = {"low": 0, "medium": 5, "high": 12}
# A tool can see that a name exists, but only a person can say it is the right name.
NEEDS_A_PERSON = {"image-alt", "input-image-alt", "role-img-alt", "svg-img-alt", "area-alt", "object-alt", "label", "select-name", "link-name",
                  "button-name", "input-button-name", "document-title", "frame-title", "aria-command-name", "aria-input-field-name", "html-has-lang", "html-lang-valid"}


def score(evidence: dict, original: str, code: str, css: str, risk: str) -> dict:
    drop = evidence["weight_before"] - evidence["weight_after"]
    similar = difflib.SequenceMatcher(None, original[:6000], code[:6000], autojunk=False).ratio() * (0.8 if css else 1)
    checks = {
        "Target problem fixed": evidence["fixed"], "Overall improvement": drop > 0, "No new violations": not evidence["new_violations"],
        "No new runtime errors": not evidence["new_errors"], "Functions still work": not evidence["functional_failures"],
        "Valid DOM": not evidence["invalid_dom"], "Small change": similar,
    }
    parts = {k: round(WEIGHTS[k] * float(v), 1) for k, v in checks.items()}
    return {"parts": parts, "risk_penalty": RISK[risk], "total": round(max(0, sum(parts.values()) - RISK[risk]), 1)}


def verdict(rule: str, evidence: dict, total: float, risk: str) -> tuple[str, list[str]]:
    failed = []
    if not evidence["applied"]:
        failed.append("The change could not be applied.")
    elif not evidence["fixed"]:
        failed.append("The original problem is still there.")
    failed += [f"New accessibility problem: {x}" for x in evidence["new_violations"]]
    failed += [f"New runtime error: {x}" for x in evidence["new_errors"]]
    failed += [f"Function changed: {x}" for x in evidence["functional_failures"]]
    failed += evidence["invalid_dom"]
    if failed:
        return "reject", failed
    why = []
    if rule in NEEDS_A_PERSON:
        why.append("A person must confirm that the new wording is true.")
    if evidence["undecided"]:
        why.append("axe-core could not fully decide the result.")
    if risk == "high":
        why.append("The generator marked this change as high risk.")
    if evidence["layout_change"] > 0.1:
        why.append("The page height changed by more than 10%.")
    if total < 85:
        why.append("The score is below 85.")
    return ("review", why) if why else ("accept", ["All automatic checks passed."])


def order(candidates: list[dict]) -> list[dict]:
    place = {"accept": 0, "review": 1, "reject": 2}
    ranked = sorted(candidates, key=lambda c: (place[c["verdict"]], -c["score"], RISK[c["risk"]], len(c["code"])))
    for i, c in enumerate(ranked, 1):
        c["rank"] = i
    return ranked
