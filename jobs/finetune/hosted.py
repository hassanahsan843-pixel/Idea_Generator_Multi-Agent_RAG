"""Minimal OpenAI-compatible client for the OFFLINE scripts (labelling, evaluation).

Live services call models only through M5; these scripts run on a laptop, outside the cluster.
"""

import os
import time

import httpx

from common_io import REPO

BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openai": "https://api.openai.com/v1",
}
MODELS = {"groq": "openai/gpt-oss-120b", "gemini": "gemini-2.0-flash", "openai": "gpt-4o-mini"}


def setting(name: str, default: str = "") -> str:
    if os.getenv(name):
        return os.environ[name]
    env = REPO / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name and value.strip():
                return value.strip().strip("\"'")
    return default


class Quota(Exception):
    """The provider asks us to wait longer than is worth waiting (daily limit)."""


class Chat:
    def __init__(self, base: str = "", model: str = "", key: str | None = None, transport=None, sleep=time.sleep):
        provider = setting("LLM_PROVIDER", "groq")
        self.base = (base or setting("LLM_BASE_URL") or BASE_URLS.get(provider, "")).rstrip("/")
        self.model = model or setting("LLM_MODEL") or MODELS.get(provider, "")
        self.key = setting("LLM_API_KEY") if key is None else key
        self.http = httpx.Client(timeout=120, transport=transport)
        self.sleep = sleep

    def __call__(self, system: str, user: str) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "max_tokens": 1500,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        for attempt in range(6):
            t = time.perf_counter()
            try:
                r = self.http.post(f"{self.base}/chat/completions", json=body, headers=headers)
            except httpx.TransportError as e:  # network drop: wait and retry, then stop cleanly (progress is saved)
                if attempt == 5:
                    raise Quota(f"network error: {e}") from None
                self.sleep(15 * (attempt + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                wait = float(r.headers.get("retry-after", 2 ** (attempt + 1)))
                if wait > 3600:  # an hour or more means the daily limit: stop, progress is saved
                    raise Quota(f"provider asks to wait {wait:.0f}s")
                self.sleep(wait)
                continue
            if r.status_code == 400 and "json" in r.text.lower():
                return {"content": "", "latency_ms": 0, "tokens_in": 0, "tokens_out": 0}  # counts as invalid JSON
            r.raise_for_status()
            d = r.json()
            usage = d.get("usage") or {}
            return {
                "content": d["choices"][0]["message"].get("content") or "",
                "latency_ms": int((time.perf_counter() - t) * 1000),
                "tokens_in": usage.get("prompt_tokens", 0),
                "tokens_out": usage.get("completion_tokens", 0),
            }
        raise Quota("still rate limited after 6 attempts")
