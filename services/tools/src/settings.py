from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    domains_file: Path = SERVICE_DIR / "config" / "domains.yaml"
    budgets_file: Path = SERVICE_DIR.parent.parent / "config" / "budgets.yaml"
    redis_url: str | None = None
    agentops_url: str | None = None

    user_agent: str = "idea-validator-scout/0.1 (CS4032 course project; respects robots.txt)"
    timeout_s: float = 20.0
    max_attempts: int = 3
    max_rate_wait_s: float = 60.0
    max_body_bytes: int = 5_000_000

    # credentials are injected here, never sent by callers
    github_token: str | None = None
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    reddit_user_agent: str | None = None
    producthunt_token: str | None = None

    # hosted LLM (OpenAI-compatible chat completions)
    llm_provider: str = "groq"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_price_in_per_mtok: float = 0.0
    llm_price_out_per_mtok: float = 0.0


LLM_BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
}

LLM_DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-120b",  # llama-3.3-70b-versatile was retired by Groq
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-5-5",
}

settings = Settings()
