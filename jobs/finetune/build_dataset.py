"""Build (idea, evidence, dimension) examples from the committed card snapshot. Deterministic, no network, no model.

Prompts and features come from the same code the live scorers use, so the model trains on what it will be asked.
Evidence amount and relevance are varied on purpose so that all score levels (including abstain) occur.
"""

import argparse
import gzip
import hashlib
import importlib.util
import math
import random
import re
from collections import Counter, defaultdict

from common import DIMENSIONS, Profile
from common.rubrics import load_rubric
from common.scoring import EvidenceLine, system_prompt, user_prompt
from common_io import DATA, RAW, REPO, write_jsonl


def _load_features():
    spec = importlib.util.spec_from_file_location("m9_features", REPO / "services/validators/src/features.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


F = _load_features()

KINDS = {  # same card kinds each live scorer searches (services/validators/src/scorers.py)
    "demand_pain": ("complaint", "discussion"),
    "competition": ("product",),
    "differentiation": ("complaint",),  # plus up to 4 products
    "feasibility": ("product",),
    "learning": ("product",),
    "risk": ("complaint", "discussion"),
}
MIXES = ("full", "some", "few", "mixed", "off_topic")
STOP = set("a an and the for of to in on with that from or is are it its their when which who how a's".split())
PROFILES = [
    Profile(skills=["python", "sql"], interests=["llm"], hours_per_week=10, weeks_available=12, team_size=2),
    Profile(skills=["javascript", "react", "node"], interests=["react"], hours_per_week=15, weeks_available=14,
            team_size=2),
    Profile(skills=["flutter"], interests=["computer vision"], hours_per_week=6, weeks_available=8, team_size=1),
    Profile(skills=["python", "react", "docker", "ml"], interests=["rag"], hours_per_week=20, weeks_available=16,
            team_size=3),
]


def tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 2]


class BM25:
    def __init__(self, cards: list[dict]):
        self.cards = cards
        self.tf = [Counter(tokens(c["text"])) for c in cards]
        self.length = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.length) / max(1, len(cards))
        df = Counter(w for t in self.tf for w in t)
        self.idf = {w: math.log(1 + (len(cards) - n + 0.5) / (n + 0.5)) for w, n in df.items()}

    def search(self, query: str, kinds: tuple[str, ...], k: int) -> list[dict]:
        q = set(tokens(query))
        scored = []
        for card, tf, length in zip(self.cards, self.tf, self.length, strict=True):
            if card["kind"] not in kinds:
                continue
            s = sum(
                self.idf[w] * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * length / self.avg)) for w in q if w in tf
            )
            if s > 0:
                scored.append((s, card["id"], card))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [item(c, round(s / (s + 10), 3)) for s, _, c in scored[:k]]


class Semantic:
    """Same embedding and reranking models as the live knowledge base (kbcore.embed). Needs fastembed."""

    def __init__(self, cards: list[dict], pool: int = 30):
        import numpy as np

        from kbcore import embed

        self.np, self.e, self.cards, self.pool = np, embed, cards, pool
        self.vectors = np.array(embed.embed_dense([c["text"][:900] for c in cards]))
        self.cache: dict[tuple, list[dict]] = {}

    def search(self, query: str, kinds: tuple[str, ...], k: int) -> list[dict]:
        if (query, kinds) not in self.cache:
            sims = self.vectors @ self.np.array(self.e.embed_query(query))
            near = [self.cards[i] for i in self.np.argsort(-sims) if self.cards[i]["kind"] in kinds][: self.pool]
            scores = self.e.rerank(query, [c["text"][:900] for c in near]) if near else []
            ranked = sorted(zip(scores, near, strict=True), key=lambda x: (-x[0], x[1]["id"]))
            self.cache[(query, kinds)] = [item(c, round(s, 5)) for s, c in ranked]
        return self.cache[(query, kinds)][:k]


def item(card: dict, score: float) -> dict:
    return {
        "evidence_id": f"{card['id']}#c0",
        "card_id": card["id"],
        "quote": card["text"][:600],
        "source": card["source"],
        "platforms": [s["platform"] for s in card.get("sources", [])] or [card["source"]],
        "kind": card["kind"],
        "published_at": card.get("published_at"),
        "score": score,
    }


def load_ideas() -> list[dict]:
    out = []
    for line in (DATA / "ideas.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        idea, skills, hours, flags = (p.strip() for p in line.split("|"))
        out.append({
            "idea_id": "idea_" + hashlib.sha1(idea.lower().encode()).hexdigest()[:8],
            "idea": idea,
            "skills": skills.split(","),
            "hours": float(hours),
            "flags": [] if flags == "-" else flags.split(","),
        })
    return out


def excluded_ideas() -> set[str]:
    """Ideas of the labelled verdict set must never be trained on (Guide 6.1)."""
    found = set()
    for path in (REPO / "eval/verdict").glob("*.y*ml"):
        found |= {m.strip(" \"'").lower() for m in re.findall(r"^\s*-?\s*idea:\s*(.+)$", path.read_text(), re.M)}
    return found


def split_ideas(ids: list[str], test_share: float, seed: int) -> dict[str, str]:
    """Split by idea, never by row."""
    ids = sorted(ids)
    random.Random(seed).shuffle(ids)
    n_test = round(len(ids) * test_share)
    return {i: ("test" if n < n_test else "train") for n, i in enumerate(ids)}


def pick(mix: str, relevant: list[dict], other: list[dict], rng: random.Random) -> list[dict]:
    if mix == "full":
        return relevant[:10]
    if mix == "some":
        return relevant[: rng.randint(3, 5)]
    if mix == "few":
        return relevant[: rng.randint(1, 2)]
    if mix == "mixed":
        got = relevant[: rng.randint(1, 3)] + rng.sample(other, 4)
        rng.shuffle(got)
        return got
    return rng.sample(other, rng.randint(2, 6))


def features_for(dim: str, items: list[dict], idea: dict, profile: Profile, now) -> dict:
    products = [i for i in items if i["kind"] == "product"]
    complaints = [i for i in items if i["kind"] != "product"]
    flags = idea["flags"]
    if dim == "demand_pain":
        return F.demand_features(items, now)
    if dim == "competition":
        return F.competition_features(products)
    if dim == "differentiation":
        return F.differentiation_features(complaints, products)
    if dim == "feasibility":
        return F.feasibility_features(profile, idea["hours"], idea["skills"], "gpu" in flags)
    if dim == "learning":
        return F.learning_features(profile, idea["skills"])
    return F.risk_features(flags, "personal" in flags, "regulated" in flags)


def build(cards: list[dict], ideas: list[dict], seed: int = 7, test_share: float = 0.2, index=None) -> list[dict]:
    index = index or BM25(cards)
    now = max(F._date(c.get("published_at")) for c in cards if c.get("published_at"))  # fixed by the snapshot
    split = split_ideas([i["idea_id"] for i in ideas], test_share, seed)
    pool = defaultdict(list)
    for c in cards:
        pool[c["kind"]].append(item(c, 0.05))
    rows = []
    for n, idea in enumerate(ideas):
        profile = PROFILES[n % len(PROFILES)]
        for d, dim in enumerate(DIMENSIONS):
            rng = random.Random(f"{seed}:{idea['idea_id']}:{dim}")
            mix = MIXES[(n + d) % len(MIXES)]
            relevant = index.search(idea["idea"], KINDS[dim], 10)
            other = [i for k in KINDS[dim] for i in pool[k]]
            items = pick(mix, relevant, other, rng) or rng.sample(other, 2)
            if dim == "differentiation":
                items = items[:6] + index.search(idea["idea"], ("product",), 4)
            items = items[:10]
            rubric = load_rubric(dim)
            feats = features_for(dim, items, idea, profile, now)
            student = {
                "skills": profile.skills, "hours_per_week": profile.hours_per_week,
                "weeks": profile.weeks_available, "team": profile.team_size, "compute": profile.compute,
                "goal": profile.goal, "interests": profile.interests,
            }
            lines = [EvidenceLine(evidence_id=i["evidence_id"], quote=i["quote"], source=i["source"]) for i in items]
            fence = hashlib.sha1(f"{idea['idea_id']}{dim}".encode()).hexdigest()[:12]
            rows.append({
                "id": f"{idea['idea_id']}:{dim}",
                "idea_id": idea["idea_id"],
                "split": split[idea["idea_id"]],
                "dimension": dim,
                "rubric_version": rubric["rubric_version"],
                "mix": mix,
                "idea": idea["idea"],
                "features": feats,
                "student": student,
                "evidence": [line.model_dump() for line in lines],
                "system": system_prompt(dim, rubric["rubric_version"]),
                "user": user_prompt(idea["idea"], lines, feats, student,
                                    wrap=lambda t, f=fence: f"<<DATA {f}>>\n{t}\n<<END DATA {f}>>"),
            })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", default=str(REPO / "data/snapshots/cards.jsonl.gz"))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--search", choices=["semantic", "bm25"], default="semantic")
    a = ap.parse_args()
    with gzip.open(a.snapshot, "rt", encoding="utf-8") as f:
        cards = [__import__("json").loads(line) for line in f]
    banned = excluded_ideas()
    ideas = [i for i in load_ideas() if i["idea"].lower() not in banned]
    index = Semantic(cards) if a.search == "semantic" else BM25(cards)
    rows = build(cards, ideas, a.seed, index=index)
    write_jsonl(RAW, rows)
    print(f"{len(rows)} examples from {len(ideas)} ideas -> {RAW}")
    print("split:", dict(Counter(r["split"] for r in rows)), "mix:", dict(Counter(r["mix"] for r in rows)))


if __name__ == "__main__":
    main()
