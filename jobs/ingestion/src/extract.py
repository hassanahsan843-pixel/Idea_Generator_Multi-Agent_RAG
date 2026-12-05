"""Rule-based raw item -> idea card fields. Deterministic and free (no LLM), so ingestion is repeatable."""

import hashlib
import html
import re
from typing import Any

PROBLEM_CUES = re.compile(
    r"\b(tired of|hard to|difficult|pain|problem|struggl|frustrat|wish|waste|slow|expensive|manual(ly)?|"
    r"time[- ]consuming|annoying|no good|lack of|can't find|cannot find|hate|broken|tedious|error[- ]prone|"
    r"would pay|there is no|there's no|missing)\b",
    re.IGNORECASE,
)

CUSTOMER = re.compile(
    r"\bfor ((?:small |indie |busy |solo |remote |local |independent |non-technical |technical )?"
    r"(?:developers|devs|engineers|engineering teams|teams|students|teachers|educators|startups|founders|"
    r"freelancers|marketers|designers|businesses|small businesses|clinics|doctors|physicians|lawyers|"
    r"law firms|parents|kids|creators|researchers|recruiters|sales teams|restaurants|landlords|"
    r"property managers|nonprofits|smbs|enterprises|agencies|writers|musicians|gamers|investors|"
    r"accountants|nurses|retailers|e-commerce stores|online stores|shopify stores|hospitals|pharmacies|"
    r"manufacturers|contractors|truckers|farmers|athletes|coaches|therapists|patients|families|"
    r"job seekers|data teams|security teams|devops teams|product teams|support teams|finance teams|"
    r"hr teams|consultants|real estate agents|travelers|seniors|people|everyone|anyone))\b",
    re.IGNORECASE,
)

YC_INDUSTRY_CUSTOMER = {
    "B2B": "businesses", "Consumer": "consumers", "Education": "students and educators",
    "Healthcare": "healthcare providers and patients", "Fintech": "finance teams and consumers",
    "Industrials": "industrial companies", "Real Estate and Construction": "real estate and construction firms",
    "Government": "government agencies", "Unspecified": "unknown",
}

# niche taxonomy: tag -> keywords (matched on word boundaries, lower-case)
NICHE_KEYWORDS: dict[str, list[str]] = {
    "devtools": ["developer", "devtool", "api", "sdk", "cli", "github", "code", "coding", "debug", "deploy",
                 "kubernetes", "ci/cd", "compiler", "ide", "programming", "open source", "testing", "database"],
    "ai_ml": ["ai", "llm", "gpt", "machine learning", "ml", "agent", "agents", "model", "neural", "chatbot",
              "generative", "rag", "embedding", "inference", "computer vision", "nlp"],
    "education": ["education", "edtech", "student", "students", "teacher", "teachers", "learn", "learning",
                  "course", "courses", "school", "tutor", "quiz", "exam", "flashcard", "classroom", "university"],
    "health": ["health", "healthcare", "medical", "clinic", "clinics", "patient", "patients", "doctor",
               "doctors", "hospital", "fitness", "mental health", "therapy", "nutrition", "pharmacy", "biotech"],
    "fintech": ["fintech", "finance", "payment", "payments", "bank", "banking", "invoice", "invoicing",
                "accounting", "tax", "taxes", "budget", "lending", "insurance", "crypto", "payroll", "expense"],
    "productivity": ["productivity", "todo", "task", "tasks", "notes", "note-taking", "calendar", "email",
                     "workflow", "automation", "meeting", "meetings", "scheduling", "collaboration", "focus"],
    "ecommerce": ["ecommerce", "e-commerce", "shop", "shopify", "store", "retail", "marketplace", "checkout",
                  "inventory", "seller", "sellers", "dropshipping"],
    "marketing": ["marketing", "seo", "ads", "advertising", "growth", "newsletter", "social media", "crm",
                  "sales", "lead", "leads", "outreach", "analytics for marketers", "brand"],
    "security": ["security", "privacy", "encryption", "auth", "authentication", "password", "vulnerability",
                 "compliance", "soc 2", "identity", "fraud", "malware"],
    "data_analytics": ["analytics", "data", "dashboard", "dashboards", "bi", "etl", "warehouse", "metrics",
                       "visualization", "spreadsheet", "sql", "observability", "monitoring"],
    "hr_recruiting": ["hiring", "recruiting", "recruiter", "recruiters", "hr", "job", "jobs", "resume",
                      "interview", "employee", "employees", "onboarding", "talent", "workforce"],
    "legal": ["legal", "law", "lawyer", "lawyers", "contract", "contracts", "compliance", "regulatory"],
    "real_estate": ["real estate", "property", "properties", "rental", "landlord", "tenants", "construction",
                    "mortgage", "housing"],
    "travel_food": ["travel", "trip", "hotel", "booking", "restaurant", "restaurants", "food", "recipe",
                    "recipes", "grocery", "delivery", "flight"],
    "gaming_media": ["game", "games", "gaming", "music", "video", "videos", "podcast", "streaming", "creator",
                     "creators", "content", "youtube", "film", "art", "photo", "photos"],
    "social_community": ["social", "community", "communities", "dating", "chat", "forum", "network", "friends",
                         "events", "messaging"],
    "climate_energy": ["climate", "carbon", "energy", "solar", "battery", "ev", "sustainability", "emissions",
                       "recycling"],
    "logistics_industry": ["logistics", "supply chain", "shipping", "freight", "manufacturing", "warehouse",
                           "fleet", "trucking", "procurement", "hardware", "robotics", "iot", "drone"],
    "govtech_nonprofit": ["government", "civic", "nonprofit", "public sector", "voting", "defense"],
}
_NICHE_RE = {
    tag: re.compile(r"\b(" + "|".join(re.escape(k) for k in kws) + r")\b") for tag, kws in NICHE_KEYWORDS.items()
}

_NAME_SPLIT = re.compile(r"\s+[–—-]\s+|:\s+|,\s+(?:an?|the)\s+|\s+\|\s+")
_PREFIX = re.compile(r"^(show hn|launch hn|ask hn|tell hn)\s*:\s*", re.IGNORECASE)
_YC_TAG = re.compile(r"\s*\((?:yc|ycombinator)[^)]*\)", re.IGNORECASE)
_SENT = re.compile(r"(?<=[.!?])\s+")
_WS = re.compile(r"\s+")


def card_id(source: str, external_id: str) -> str:
    return "card_" + hashlib.sha1(f"{source}:{external_id}".encode()).hexdigest()[:10]


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())[:128]


_TAG = re.compile(r"<[^>]{1,200}>")


def clean(text: str) -> str:
    """Unescape HTML entities (&#x27; -> '), drop leftover tags, collapse whitespace."""
    return _WS.sub(" ", _TAG.sub(" ", html.unescape(text or ""))).strip()


def split_title(title: str) -> tuple[str, str]:
    """'Show HN: Acme – invoices for plumbers' -> ('Acme', 'invoices for plumbers')."""
    t = _YC_TAG.sub("", _PREFIX.sub("", clean(title)))
    parts = _NAME_SPLIT.split(t, maxsplit=1)
    if len(parts) == 2 and 0 < len(parts[0].split()) <= 5:
        return parts[0].strip(" .:"), parts[1].strip()
    words = t.split()
    return (" ".join(words[:5]), t) if len(words) > 5 else (t, "")


def first_sentence(text: str, limit: int = 240) -> str:
    s = _SENT.split(clean(text), maxsplit=1)[0] if text else ""
    return s[:limit]


def find_problem(text: str) -> str:
    for s in _SENT.split(clean(text)):
        if PROBLEM_CUES.search(s) and 25 <= len(s) <= 400:
            return s
    return ""


def find_customer(text: str, metadata: dict[str, Any]) -> str:
    m = CUSTOMER.search(text)
    if m:
        return m.group(1).lower()
    industry = metadata.get("industry")
    return YC_INDUSTRY_CUSTOMER.get(industry, "unknown") if industry else "unknown"


def niche_tags(text: str, extra: list[str]) -> list[str]:
    hay = (text + " " + " ".join(extra)).lower().replace("-", " ")
    scored = [(len(set(rx.findall(hay))), tag) for tag, rx in _NICHE_RE.items()]
    tags = [tag for n, tag in sorted(scored, key=lambda x: (-x[0], x[1])) if n > 0][:3]
    return tags or ["other"]


def to_card(raw: dict[str, Any]) -> dict[str, Any]:
    """Build card fields from a raw_items row."""
    src, kind, md = raw["source"], raw["kind"], raw.get("metadata") or {}
    body = clean(raw.get("text") or "")
    if src == "hackernews" and kind in ("product", "discussion"):
        name, tagline = split_title(raw["title"])
        summary = tagline or first_sentence(body) or raw["title"]
    elif src == "github" and kind == "product":
        name, summary = raw["title"], first_sentence(body)
    elif src == "yc":
        name, summary = raw["title"], md.get("one_liner") or first_sentence(body)
    elif kind == "complaint":
        name = clean(raw["title"])[:120] or "Complaint"
        asked = next((s for s in _SENT.split(body) if NEED_CUE.search(s)), "")  # the sentence that asks
        summary = asked or find_problem(body) or first_sentence(body)
    else:
        name, summary = clean(raw["title"])[:120], first_sentence(body)

    full = clean(f"{name}. {summary}. {body}")
    extra = list(md.get("topics") or []) + list(md.get("tags") or [])
    extra += [md.get("industry") or "", md.get("subindustry") or ""]
    if src == "yc":
        stage = md.get("stage") or "unknown"
    elif src == "github" and kind == "product":
        stage = "open_source"
    elif kind == "product":
        stage = "launched"
    else:
        stage = "unknown"
    return {
        "id": card_id(src, raw["external_id"]),
        "name": name[:200],
        "summary": summary[:500],
        "problem": (find_problem(body) if kind != "complaint" else summary)[:500],
        "customer": find_customer(full, md),
        "niche_tags": niche_tags(full, [e for e in extra if e]),
        "kind": kind,
        "stage": stage,
        "funding_usd": None,
        "source": src,
        "url": raw["url"],
        "norm_name": norm_name(name),
        "published_at": raw.get("published_at"),
        "text": full[:6000],
        "metadata": {k: v for k, v in md.items() if k in (
            "points", "num_comments", "stars", "topics", "tags", "industry", "batch", "product_url",
            "homepage", "website", "repo", "comments", "subreddit", "votes", "team_size", "topic")},
    }


NEED_CUE = re.compile(
    r"\bi wish\b(?! (you|him|her|them|everyone|this company|the (author|company|team)))|"
    r"\bwish (there|someone)\b|\b(would|i'?d) (happily |gladly )?pay\b|\bis there (a|an|any)\b|"
    r"\bfrustrat|\bannoying\b|\bpainful\b|\btedious\b|\bno (good|decent|easy)\b|\blooking for (a|an)\b",
    re.IGNORECASE,
)
SOFTWARE_NOUN = re.compile(
    r"\b(tool|app|apps|software|website|site|service|platform|api|extension|plugin|library|program|product|dashboard|"
    r"tracker|manager|editor|client|bot|system|solution|automat\w+|feature)\b",
    re.IGNORECASE,
)


def is_useful_complaint(raw: dict[str, Any]) -> bool:
    """Complaints are demand evidence, so a generic remark is not kept: one sentence must both complain or ask
    and be about software. Topic-scouted passages were already checked; GitHub feature requests are specific."""
    if raw["kind"] != "complaint" or raw["source"] == "github" or (raw.get("metadata") or {}).get("topic"):
        return True
    return any(NEED_CUE.search(s) and SOFTWARE_NOUN.search(s) for s in _SENT.split(clean(raw.get("text") or "")))


def chunk(card: dict[str, Any], size: int = 900, overlap: int = 150) -> list[dict[str, Any]]:
    """Split card text on sentence boundaries. Every chunk keeps its card id: `card_x#c<i>`."""
    sentences = _SENT.split(card["text"])
    pieces: list[str] = []
    cur = ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > size:
            pieces.append(cur)
            cur = cur[-overlap:].split(" ", 1)[-1] + " " + s if overlap else s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        pieces.append(cur)
    return [{"chunk_id": f"{card['id']}#c{i}", "card_id": card["id"], "idx": i, "text": p}
            for i, p in enumerate(pieces or [card["name"]])]
