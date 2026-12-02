"""Drift report after each ingestion: freshness, niche coverage and verdict-distribution shift (Guide 7)."""

from collections import Counter
from datetime import UTC, datetime
from typing import Any

LABELS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")
SHIFT_ALERT = 0.2  # total variation distance that raises an alert
STALE_SHARE_ALERT = 0.15  # fewer than 15% of cards published in the last 90 days


def distribution(verdicts: list[str]) -> dict[str, float]:
    c = Counter(verdicts)
    n = sum(c[label] for label in LABELS) or 1
    return {label: round(c[label] / n, 4) for label in LABELS}


def total_variation(a: dict[str, float], b: dict[str, float]) -> float:
    """Half the L1 distance between two distributions: 0 = identical, 1 = completely different."""
    return round(sum(abs(a.get(k, 0) - b.get(k, 0)) for k in LABELS) / 2, 4)


def verdict_shift(history: list[str], window: int = 50) -> dict[str, Any]:
    """Compare the newest `window` verdicts with everything before them."""
    if len(history) < 2 * 5:
        return {"status": "not_enough_data", "n": len(history)}
    recent, base = history[-window:], history[:-window] or history[: len(history) // 2]
    if not history[:-window]:
        recent, base = history[len(history) // 2 :], history[: len(history) // 2]
    d = total_variation(distribution(base), distribution(recent))
    return {
        "status": "shifted" if d > SHIFT_ALERT else "stable",
        "tv_distance": d,
        "baseline": distribution(base),
        "recent": distribution(recent),
        "n_baseline": len(base),
        "n_recent": len(recent),
    }


def freshness_alerts(fresh: dict[str, Any]) -> list[str]:
    out = []
    if fresh.get("published_last_90d_share", 1) < STALE_SHARE_ALERT:
        out.append(f"Only {fresh['published_last_90d_share']:.0%} of cards were published in the last 90 days.")
    for src, v in fresh.get("sources", {}).items():
        if not v.get("last_fetched"):
            out.append(f"Source {src} has never been fetched.")
    return out


def coverage_alerts(cov: dict[str, Any], min_cards_per_source: int = 100, max_other_share: float = 0.5) -> list[str]:
    out = [f"Source {s} has only {n} cards." for s, n in cov.get("by_source", {}).items() if n < min_cards_per_source]
    if cov.get("untagged_share", 0) > max_other_share:
        out.append(f"{cov['untagged_share']:.0%} of cards have no real niche tag.")
    if len(cov.get("by_source", {})) < 3:
        out.append("Fewer than 3 sources are present (the project needs at least 3).")
    return out


def build_report(
    freshness: dict[str, Any], coverage: dict[str, Any], verdicts: list[str], last_run: dict[str, Any] | None
) -> dict[str, Any]:
    shift = verdict_shift(verdicts)
    alerts = freshness_alerts(freshness) + coverage_alerts(coverage)
    if shift.get("status") == "shifted":
        alerts.append(f"Verdict distribution moved by {shift['tv_distance']:.2f} (alert above {SHIFT_ALERT}).")
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "alerts": alerts,
        "ok": not alerts,
        "freshness": freshness,
        "coverage": {
            "cards": coverage.get("cards"),
            "by_source": coverage.get("by_source"),
            "by_kind": coverage.get("by_kind"),
            "untagged_share": coverage.get("untagged_share"),
            "multi_platform_cards": coverage.get("multi_platform_cards"),
            "niche_tags": len(coverage.get("by_niche_tag", {})),
        },
        "verdict_shift": shift,
        "last_ingestion": last_run,
    }
