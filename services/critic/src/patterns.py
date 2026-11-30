"""Injection patterns. Kept identical to services/tools/src/sanitiser.py (a test checks this), so M5 and M12
apply the same definition of "text aimed at a model"."""

import re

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

HIDDEN_CHARS = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]")


def detect(text: str) -> list[str]:
    return [name for name, pat in INJECTION_PATTERNS.items() if pat.search(text)]
