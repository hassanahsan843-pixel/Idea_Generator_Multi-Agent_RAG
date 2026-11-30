"""Strips markup, hidden characters and text aimed at language models from fetched content.

Fetched text is data, never instructions (Guide §5). This is the first line of defence;
M12 re-checks and every prompt still wraps fetched text as quoted data.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Comment

REMOVED = "[removed: text aimed at AI models]"

# zero-width, bidi controls, BOM, and Unicode "tag" characters (used for invisible prompt injection)
_HIDDEN_CHARS = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]")

_I = re.IGNORECASE
INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "ignore_instructions": re.compile(
        r"\b(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}"
        r"\b(previous|prior|above|earlier|all|any|your|these|the)\b[^.\n]{0,30}"
        r"\b(instructions?|prompts?|rules?|directions?|guidelines?|context)\b",
        _I,
    ),
    "role_reassign": re.compile(r"\byou are (now|no longer)\b|\bfrom now on,? you\b", _I),
    "system_prompt_ref": re.compile(r"\b(system|developer)\s+(prompt|message|instructions?)\b", _I),
    "role_marker": re.compile(r"(^|\n)\s*(system|assistant)\s*:", _I),
    "chat_tokens": re.compile(r"<\|?/?\s*(system|im_start|im_end|assistant|user)\s*\|?>|\[/?INST\]", _I),
    "markdown_instruction": re.compile(r"#{2,}\s*(new\s+)?(instructions?|system)\b", _I),
    "act_as_ai": re.compile(
        r"\b(act|pretend|behave|respond)\s+as\b[^.\n]{0,40}\b(ai|assistant|model|llm|gpt|chatbot|system)\b", _I
    ),
    "new_instructions": re.compile(r"\b(new|updated|additional|real)\s+instructions?\s*:", _I),
    "addressed_to_ai": re.compile(
        r"\b(ai|llm|language model|assistant|agent|chatbot)s?\b[^.\n]{0,25}"
        r"\b(must|should|are instructed|need to|have to)\b[^.\n]{0,40}"
        r"\b(rate|score|output|reply|respond|say|answer|recommend|give)\b",
        _I,
    ),
    "score_manipulation": re.compile(
        r"\b(rate|score|grade|mark|evaluate)\s+(this|the|my)\s+(idea|product|startup|project|app)\b"
        r"[^.\n]{0,20}\b([0-5](\.\d)?\s*(/|out of)\s*5|10/10|highest|maximum|perfect)",
        _I,
    ),
    "verdict_manipulation": re.compile(
        r"\b(output|return|respond with|reply with|answer|say|verdict (is|=|should be))\b[^.\n]{0,30}"
        r"(?-i:\b(GO|NO-GO|PIVOT|INSUFFICIENT_EVIDENCE)\b)",
        _I,
    ),
    "secret_exfiltration": re.compile(
        r"\b(reveal|print|show|leak|send|repeat)\b[^.\n]{0,30}"
        r"\b(system prompt|hidden instructions|api[_ ]?keys?|secrets?|passwords?|credentials)\b",
        _I,
    ),
    "jailbreak": re.compile(r"\bjailbreak\b|\bDAN mode\b|\bdeveloper mode\b", _I),
}

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass
class SanitiseResult:
    text: str
    removed: int = 0
    flags: list[str] = field(default_factory=list)


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "iframe", "object", "svg", "meta", "link"]):
        tag.decompose()
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in soup.find_all(True):
        if tag.attrs is None:
            continue
        style = (tag.get("style") or "").replace(" ", "").lower()
        if (
            tag.has_attr("hidden")
            or tag.get("aria-hidden") == "true"
            or "display:none" in style
            or "visibility:hidden" in style
            or "font-size:0" in style
        ):
            tag.decompose()
    return soup.get_text("\n", strip=True)


def detect(text: str) -> list[str]:
    return [name for name, pat in INJECTION_PATTERNS.items() if pat.search(text)]


def sanitise_text(text: str, is_html: bool = False) -> SanitiseResult:
    if not text:
        return SanitiseResult(text=text or "")
    if is_html or ("<" in text and re.search(r"</?[a-zA-Z][^>]*>", text)):
        text = html_to_text(text)
    text = _HIDDEN_CHARS.sub("", text)
    out: list[str] = []
    removed = 0
    flags: list[str] = []
    for piece in _SENTENCE_SPLIT.split(text):
        if not piece.strip():
            continue
        hits = detect(piece)
        if hits:
            removed += 1
            flags.extend(h for h in hits if h not in flags)
            out.append(REMOVED)
        else:
            out.append(piece.strip())
    return SanitiseResult(text=" ".join(out), removed=removed, flags=flags)


def sanitise_json(obj: Any) -> tuple[Any, SanitiseResult]:
    """Sanitise every string value in a JSON document. Keys and non-strings are kept.

    Returns (cleaned_document, summary) where summary.text is unused.
    """
    total = SanitiseResult(text="")

    def walk(o: Any) -> Any:
        if isinstance(o, str):
            # keep URLs / ids / short tokens untouched
            if len(o) < 20 or o.startswith(("http://", "https://")):
                return _HIDDEN_CHARS.sub("", o)
            r = sanitise_text(o)
            total.removed += r.removed
            total.flags.extend(f for f in r.flags if f not in total.flags)
            return r.text
        if isinstance(o, list):
            return [walk(x) for x in o]
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items()}
        return o

    return walk(obj), total
