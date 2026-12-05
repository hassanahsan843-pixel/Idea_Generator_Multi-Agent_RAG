# ruff: noqa: E501  (the topic table reads best as one topic list per line)
"""Topic-specific complaints: keep only the passage where a complaint cue and the topic meet.

Searching a bare phrase ("I would pay for") returned long comments about anything, so demand evidence was
often unrelated to the idea. A comment now counts only if a sentence with a complaint cue sits next to a
mention of the topic, and only that passage is stored.
"""

import html
import re

# Broad product domains (not derived from any evaluation set): (search words, stem that must appear).
TOPICS: list[tuple[str, str]] = [
    ("invoice", r"invoic"), ("bookkeeping", r"bookkeep|accounting"), ("expense tracking", r"expense"),
    ("budgeting app", r"budget"), ("taxes software", r"\btax"), ("payroll", r"payroll"),
    ("subscription billing", r"billing|subscription"), ("flashcards", r"flash ?card|spaced repetition|anki"),
    ("studying students", r"stud(y|ying|ents?)\b"), ("language learning", r"language learn|learn(ing)? a language"),
    ("online courses", r"online (course|class)|bmoocs?b|bcourse (platform|site|app|material)"), ("note taking", r"note[- ]?taking|\bnotes\b"), ("meeting notes", r"meeting"),
    ("transcription", r"transcri"), ("calendar scheduling", r"calendar|schedul"), ("todo list", r"to-?do|task list"),
    ("email inbox", r"e-?mail|inbox"), ("bookmarks", r"bookmark"), ("password manager", r"password"),
    ("photo organizing", r"photo"), ("video editing", r"video edit"), ("podcast", r"podcast"),
    ("music practice", r"music"), ("recipe meal planning", r"recipe|meal"), ("grocery shopping", r"grocer"),
    ("fitness tracking", r"fitness|workout|exercise"), ("medication reminder", r"medication|pills?\b"),
    ("doctor appointment", r"doctor|clinic|patient"), ("mental health", r"mental health|therap"),
    ("job search resume", r"resume|job (search|application|hunt)"), ("hiring interviews", r"hiring|interview|recruit"),
    ("contracts legal", r"contract|lawyer|legal"), ("rental landlord", r"landlord|tenant|rental"),
    ("travel itinerary", r"travel|itinerary|trip\b"), ("restaurant ordering", r"restaurant"),
    ("inventory shop", r"inventory|shopify|online store"), ("customer support", r"customer (support|service)|helpdesk"),
    ("CRM sales leads", r"\bcrm\b|sales lead"), ("newsletter marketing", r"newsletter|marketing"),
    ("form builder spam", r"\bforms?\b|spam"), ("website uptime monitoring", r"uptime|monitor"),
    ("log monitoring", r"\blogs?\b|observability"), ("CI build pipeline", r"\bci\b|build (time|pipeline)|pipeline"),
    ("docker containers", r"docker|container"), ("kubernetes", r"kubernetes|k8s"), ("cloud costs", r"cloud (cost|bill)|aws bill"),
    ("code review", r"code review|pull request"), ("API testing", r"\bapi\b"), ("documentation", r"document(ation|ing)\b|\bdocs\b"),
    ("database migrations", r"database|migration"), ("git workflow", r"\bgit\b"), ("debugging", r"debug"),
    ("browser extension", r"extension"), ("self hosted backup", r"backup|self[- ]?host"), ("PDF editing", r"\bpdf"),
    ("spreadsheet", r"spreadsheet|excel"), ("web scraping", r"scrap(e|ing)"), ("accessibility screen reader", r"accessib|screen reader"),
    ("home automation", r"home automation|smart home|home assistant"), ("gardening plants", r"garden|plants?\b"),
    ("pet care", r"\bpets?\b|\bdog\b|\bcat\b"), ("volunteer nonprofit", r"volunteer|non-?profit"),
    ("event planning", r"\bevents?\b"), ("parents kids chores", r"parent|\bkids?\b|chores"),
]
CUES = ['"I wish"', '"would pay for"', '"frustrating"', '"is there a tool"', '"is there an app"']

CUE = re.compile(
    r"\bi wish\b(?! (you|him|her|them|everyone|this company|the (author|company|team)))|\bwish (there|someone|it|they)\b|\b(would|i'?d) (happily |gladly )?pay\b|\bis there (a|an|any)\b|"
    r"\bfrustrat|\bannoying\b|\bpainful\b|\btedious\b|\bi hate\b|\bstruggl|\bhard to find\b|\bno (good|decent|easy)\b|"
    r"\blooking for (a|an)\b|\bi (really )?need (a|an)\b|\bwaste[sd]? (of )?time\b",
    re.IGNORECASE,
)
SOFTWARE = re.compile(
    r"\b(tool|app|apps|software|website|site|service|platform|api|extension|plugin|library|program|product|dashboard|"
    r"tracker|manager|editor|client|bot|system|solution|automat\w+|feature)\b",
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^>]{1,300}>")
_SENT = re.compile(r"(?<=[.!?])\s+")


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", _TAG.sub(" ", html.unescape(text or ""))).strip()


def passage(text: str, stem: str, limit: int = 600) -> str:
    """The cue sentence with its neighbours, if the topic is mentioned there and it concerns software. Else ''."""
    sentences = [s for s in _SENT.split(plain(text)) if s and not s.startswith(">")]
    topic = re.compile(stem, re.IGNORECASE)
    for i, sentence in enumerate(sentences):
        if not CUE.search(sentence):
            continue
        window = " ".join(sentences[max(0, i - 1): i + 2])
        # the topic must be in the cue sentence or the one just before it, not merely somewhere in the comment
        near = " ".join(sentences[max(0, i - 1): i + 1])
        if topic.search(near) and SOFTWARE.search(window) and 40 <= len(sentence) <= limit:
            return window if len(window) <= limit else sentence
    return ""
