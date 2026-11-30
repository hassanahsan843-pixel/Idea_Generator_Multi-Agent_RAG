"""M7 Niche & Trend Analyst.

1. Niches: KMeans over *product* card vectors (k chosen by silhouette), named by c-TF-IDF keywords.
   Complaints and discussions join their nearest niche centroid.
2. Trends: monthly series per niche (launches = product cards, mentions = complaint/discussion cards).
   Scouts sample sources over different time windows, so raw counts would show fake growth. The trend is
   computed per source on the niche's *share* of that source's monthly cards, then combined weighted by count.
3. Gaps: complaints that no product card in the KB answers well (best product cosine in the bottom
   UNMET_PERCENTILE of all complaints), grouped per niche and ranked. Every gap carries evidence ids
   (the complaints) and the closest existing products.
"""

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics import silhouette_score

K_CANDIDATES = (25, 30, 35, 40)
MIN_MONTH_TOTAL = 10  # per-source months with fewer cards are too noisy for a share
TREND_MONTHS = 12
UNMET_PERCENTILE = 40
RISING, SATURATED_GROWTH = 0.50, 0.10

EXTRA_STOP = {"show", "hn", "ask", "launch", "ai", "app", "tool", "tools", "built", "build", "using", "use", "new",
              "open", "source", "free", "make", "like", "just", "way", "need", "want", "would", "pay", "wish", "don",
              "people", "thing", "things", "really", "think", "good", "better", "lot", "yc", "platform", "github",
              "com", "https", "www", "http", "time", "work", "simple", "help", "helps", "first", "one", "get",
              "add", "support", "feature", "request", "proposal", "based", "written", "native", "ai-native",
              "powered", "company", "companies", "team", "teams", "business", "businesses", "agent", "agents",
              "faster", "easy", "fast", "best", "world", "modern", "small", "built-in", "self-hosted", "rust"}
STOP = list(ENGLISH_STOP_WORDS | EXTRA_STOP)


@dataclass
class Card:
    id: str
    name: str
    summary: str
    kind: str
    source: str
    niche_tags: list[str]
    published: datetime | None
    vec: np.ndarray


@dataclass
class Niche:
    id: str
    name: str
    keywords: list[str]
    card_ids: list[str]
    size: int = 0
    n_products: int = 0
    n_complaints: int = 0
    series: dict[str, dict[str, int]] = field(default_factory=dict)  # YYYY-MM -> launches/mentions
    trend_slope: float = 0.0
    growth: float = 0.0
    trend: str = "flat"


@dataclass
class Gap:
    id: str
    niche_id: str
    title: str
    description: str
    score: float
    evidence_ids: list[str]
    closest_products: list[dict]


def choose_k(x: np.ndarray, seed: int = 7) -> int:
    n = len(x)
    cands = [k for k in K_CANDIDATES if k < n // 5] or [max(2, n // 10)]
    if len(cands) == 1:
        return cands[0]
    rng = np.random.default_rng(seed)
    sample = x[rng.choice(n, size=min(n, 1500), replace=False)]
    best, best_s = cands[0], -1.0
    for k in cands:
        labels = KMeans(n_clusters=k, n_init=4, random_state=seed).fit_predict(sample)
        s = silhouette_score(sample, labels, metric="cosine")
        if s > best_s:
            best, best_s = k, s
    return best


def keywords(docs_by_cluster: list[str], top: int = 5) -> list[list[str]]:
    """c-TF-IDF: one document per cluster, so terms frequent in one niche and rare elsewhere rank highest."""
    few = len(docs_by_cluster) < 4  # gap titles compare only two documents
    vec = TfidfVectorizer(stop_words=STOP, ngram_range=(1, 2), min_df=1 if few else 2, max_df=1.0 if few else 0.5,
                          sublinear_tf=True,
                          token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z+#-]{2,}\b")
    m = vec.fit_transform(docs_by_cluster)
    terms = np.array(vec.get_feature_names_out())
    out = []
    for i in range(m.shape[0]):
        row = m[i].toarray().ravel()
        picked: list[str] = []
        for t in terms[np.argsort(-row)]:
            if row[vec.vocabulary_[t]] <= 0 or len(picked) >= top:
                break
            if any(t in p or p in t for p in picked):  # skip "patient" when "patients" is already there
                continue
            picked.append(str(t))
        out.append(picked)
    return out


def _niche_name(kw: list[str], tags: Counter) -> str:
    tag = next((t for t, _ in tags.most_common() if t != "other"), None)
    head = tag.replace("_", " ") if tag else "misc"
    return f"{head}: {' · '.join(kw[:3])}" if kw else head


def month(d: datetime | None) -> str | None:
    return d.strftime("%Y-%m") if d else None


def trend_stats(share: dict[str, float]) -> tuple[float, float]:
    """(slope of share per month relative to mean share, growth of last 6 vs previous 6 months)."""
    months = sorted(share)[-TREND_MONTHS:]
    if len(months) < 4:
        return 0.0, 0.0
    y = np.array([share[m] for m in months])
    slope = float(np.polyfit(np.arange(len(y)), y, 1)[0])
    rel_slope = slope / y.mean() if y.mean() > 0 else 0.0
    half = len(y) // 2
    prev, last = y[:half].mean(), y[half:].mean()
    growth = (last - prev) / prev if prev > 0 else (1.0 if last > 0 else 0.0)
    return round(rel_slope, 4), round(float(growth), 4)


def _unit(vs: list[np.ndarray]) -> np.ndarray:
    x = np.stack(vs)
    return x / np.linalg.norm(x, axis=1, keepdims=True)


def source_weighted_trend(members: list[Card], totals: dict[tuple[str, str], int]) -> tuple[float, float]:
    """Trend per source (niche share of that source's cards per month), combined weighted by card count.

    Sources cover different time windows (HN: recent weeks, YC: batches, GitHub: years), so mixing them in one
    series would turn a change in source mix into fake growth. Within one source the share is comparable.
    """
    by_src: dict[str, Counter] = defaultdict(Counter)
    for c in members:
        if c.published:
            by_src[c.source][month(c.published)] += 1
    slopes, growths, weights = [], [], []
    for src, counts in by_src.items():
        share = {m: counts.get(m, 0) / t for (s, m), t in totals.items() if s == src and t >= MIN_MONTH_TOTAL}
        if len(share) < 4:
            continue
        sl, gr = trend_stats(share)
        w = sum(counts.values())
        slopes.append(sl * w)
        growths.append(gr * w)
        weights.append(w)
    if not weights:
        return 0.0, 0.0
    return round(sum(slopes) / sum(weights), 4), round(sum(growths) / sum(weights), 4)


def build_niches(cards: list[Card], k: int | None = None, seed: int = 7) -> list[Niche]:
    """Niches are defined by what is being built (product cards). Complaints and discussions then join the
    nearest niche: clustering them together would split by writing style (chatty comments vs taglines)."""
    products = [c for c in cards if c.kind == "product"]
    others = [c for c in cards if c.kind != "product"]
    x = _unit([c.vec for c in products])
    k = k or choose_k(x, seed)
    km = KMeans(n_clusters=k, n_init=8, random_state=seed).fit(x)
    groups: dict[int, list[Card]] = defaultdict(list)
    for c, lab in zip(products, km.labels_, strict=True):
        groups[int(lab)].append(c)
    if others:
        cent = km.cluster_centers_ / np.linalg.norm(km.cluster_centers_, axis=1, keepdims=True)
        for c, lab in zip(others, np.argmax(_unit([c.vec for c in others]) @ cent.T, axis=1), strict=True):
            groups[int(lab)].append(c)
    order = sorted(groups)
    kws = keywords([" ".join(f"{c.name} {c.summary}" for c in groups[g] if c.kind == "product") for g in order])

    totals: dict[tuple[str, str], int] = Counter((c.source, month(c.published)) for c in cards if c.published)
    niches: list[Niche] = []
    for g, kw in zip(order, kws, strict=True):
        members = groups[g]
        nid = "niche_" + hashlib.sha1("|".join(sorted(c.id for c in members)).encode()).hexdigest()[:8]
        n = Niche(id=nid, name=_niche_name(kw, Counter(t for c in members for t in c.niche_tags)), keywords=kw,
                  card_ids=[c.id for c in members], size=len(members),
                  n_products=sum(c.kind == "product" for c in members),
                  n_complaints=sum(c.kind != "product" for c in members))
        series: dict[str, dict[str, int]] = defaultdict(lambda: {"launches": 0, "mentions": 0})
        for c in members:
            m = month(c.published)
            if m:
                series[m]["launches" if c.kind == "product" else "mentions"] += 1
        n.series = dict(sorted(series.items()))
        n.trend_slope, n.growth = source_weighted_trend(members, totals)
        niches.append(n)

    p75 = float(np.percentile([n.n_products for n in niches], 75))
    for n in niches:
        if n.growth >= RISING and n.trend_slope > 0:
            n.trend = "rising"
        elif n.n_products >= p75 and n.growth < SATURATED_GROWTH and n.n_products > 3 * max(1, n.n_complaints):
            n.trend = "saturated"
        else:
            n.trend = "flat"
    return niches


NEED = re.compile(
    r"\b(i wish (there (was|were)|someone would|i could|it)|wish someone would build|"
    r"i('d| would) (happily |gladly )?(pay|love|kill) (for|to have)|is there (a|an|any) (good )?(tool|app|service|way|"
    r"library|product|website|alternative)|why is there no (tool|app|service|good|way)|"
    r"would love (a|an|to have|to see)|"
    r"please add|feature request|it would be (great|nice|awesome) (if|to have)|looking for (a|an) (tool|app|service)|"
    r"there('s| is) no (good |easy |simple )?(tool|app|way|service))",
    re.IGNORECASE,
)


PRODUCT_NOUN = re.compile(
    r"\b(tool|app|apps|service|software|website|site|platform|api|extension|plugin|library|product|solution|"
    r"startup|bot|dashboard|marketplace|tracker|manager|editor|client|alternative)\b",
    re.IGNORECASE,
)


def is_need(c: Card) -> bool:
    """A complaint that asks for something buildable: a need phrase AND a product noun ("I'd pay for an app that...").

    GitHub feature requests are excluded here: they ask for features in one existing project, not for a new
    product. They stay in the KB as "missing feature" evidence for the scorers.
    """
    if c.kind != "complaint" or c.source == "github":
        return False
    text = f"{c.name} {c.summary}"
    return bool(NEED.search(text)) and bool(PRODUCT_NOUN.search(c.summary))


def find_gaps(cards: list[Card], niches: list[Niche], chunk_of: dict[str, str], top_per_niche: int = 5) -> list[Gap]:
    by_id = {c.id: c for c in cards}
    products = [c for c in cards if c.kind == "product"]
    needs = [c for c in cards if is_need(c)]
    if not products or not needs:
        return []
    pm = _unit([c.vec for c in products])
    # Embedding cosines are compressed (bge-small: ~0.6-0.75 for nearest neighbours), so "unmet" is relative:
    # a need whose best product match is in the bottom UNMET_PERCENTILE of all needs.
    threshold = float(np.percentile((_unit([c.vec for c in needs]) @ pm.T).max(axis=1), UNMET_PERCENTILE))
    gaps: list[Gap] = []
    for n in niches:
        complaints = [by_id[i] for i in n.card_ids if is_need(by_id[i])]
        if not complaints:
            continue
        sims = _unit([c.vec for c in complaints]) @ pm.T
        best = sims.max(axis=1)
        unmet = [(c, float(b), sims[i]) for i, (c, b) in enumerate(zip(complaints, best, strict=True)) if b < threshold]
        if len(unmet) < 2:
            continue
        unmet.sort(key=lambda t: t[1])  # least-served needs first
        picked = unmet[:top_per_niche]
        closest = []
        for _, _, row in picked[:3]:
            j = int(np.argmax(row))
            closest.append({"card_id": products[j].id, "name": products[j].name, "similarity": round(float(row[j]), 3)})
        growth_bonus = max(0.0, n.growth)
        score = len(unmet) * (1 + growth_bonus) / (1 + n.n_products / 50)
        kw = keywords([" ".join(c.summary for c, _, _ in unmet), " ".join(c.summary for c in products[:300])], top=4)[0]
        gaps.append(Gap(
            id="gap_" + n.id.removeprefix("niche_"), niche_id=n.id,
            title=f"Unmet need in {n.name.split(':')[0]}: {' · '.join(kw[:3]) or n.name}",
            description=" | ".join(f"{c.name[:80]}: {c.summary[:200]}" for c, _, _ in picked[:3]),
            score=round(score, 3),
            evidence_ids=[chunk_of[c.id] for c, _, _ in picked if c.id in chunk_of],
            closest_products=closest,
        ))
    return sorted(gaps, key=lambda g: -g.score)


def now() -> datetime:
    return datetime.now(UTC)
