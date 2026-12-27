"""Version V2 (optional): retrieval over short WCAG / ARIA notes, ranked by TF-IDF."""
import json
import math
import re
from collections import Counter
from pathlib import Path

NOTES = json.loads(Path(__file__).with_name("knowledge.json").read_text(encoding="utf-8"))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{2,}", text.lower())


_docs = [Counter(_words(n["title"] + " " + n["text"])) for n in NOTES]
_seen = Counter(w for d in _docs for w in d)


def retrieve(violation: dict, k: int = 3) -> list[dict]:
    query = set(_words(f"{violation['rule']} {violation['help']}"))
    points = []
    for note, doc in zip(NOTES, _docs):
        s = sum((1 + math.log(doc[w])) * math.log(1 + len(_docs) / _seen[w]) for w in query if doc[w])
        points.append((s + (5 if note["id"] in violation["wcag"] else 0), note))
    return [n for s, n in sorted(points, key=lambda p: -p[0])[:k] if s > 0]
