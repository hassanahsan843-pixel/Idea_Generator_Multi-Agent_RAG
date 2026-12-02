"""Prompt registry: prompts are versioned files in git (prompts/<name>@v<N>.md). Runs record the versions used."""

import os
from functools import lru_cache
from pathlib import Path


def prompts_dir() -> Path:
    env = os.getenv("PROMPTS_DIR")
    if env:
        return Path(env)
    for parent in Path(__file__).resolve().parents:
        if (parent / "prompts").is_dir():
            return parent / "prompts"
    return Path("/etc/idea-validator/prompts")


@lru_cache(maxsize=64)
def load_prompt(name: str, version: int | None = None) -> tuple[str, str]:
    """Return (text, "name@vN"). Latest version unless one is pinned."""
    d = prompts_dir()
    if version is None:
        found = sorted(d.glob(f"{name}@v*.md"), key=lambda p: int(p.stem.split("@v")[1]))
        if not found:
            raise FileNotFoundError(f"no prompt {name} in {d}")
        path = found[-1]
    else:
        path = d / f"{name}@v{version}.md"
    return path.read_text().strip(), path.stem


def list_prompts() -> dict[str, str]:
    """Every prompt name with its latest version, for the registry endpoint."""
    out: dict[str, int] = {}
    for p in prompts_dir().glob("*@v*.md"):
        n, v = p.stem.split("@v")
        out[n] = max(out.get(n, 0), int(v))
    return {n: f"{n}@v{v}" for n, v in sorted(out.items())}
