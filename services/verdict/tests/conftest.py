import pytest

from common import DIMENSIONS, DimensionScore, GateInputs, Profile, VerdictRequest
from common.config import load_engine_config


@pytest.fixture(scope="session")
def cfg():
    return load_engine_config()


def make_request(
    scores: dict[str, float] | float = 3.5,
    conf: float = 0.8,
    goal: str = "portfolio",
    gates: GateInputs | None = None,
    profile: Profile | None = None,
    confs: dict[str, float] | None = None,
    objections=None,
    version: int = 1,
) -> VerdictRequest:
    if isinstance(scores, (int, float)):
        scores = {d: float(scores) for d in DIMENSIONS}
    ds = [
        DimensionScore(
            dimension=d,
            score=scores[d],
            confidence=(confs or {}).get(d, conf),
            evidence_ids=[f"card_a{i}#c0"],
            rubric_version=f"{d}@v1",
            model="test",
        )
        for i, d in enumerate(DIMENSIONS)
    ]
    return VerdictRequest(
        idea_id="idea_t",
        version=version,
        run_id="run_t",
        profile=profile or Profile(goal=goal, hours_per_week=10, weeks_available=12, team_size=2),
        scores=ds,
        gates=gates or GateInputs(n_sources=5, n_platforms=3, est_hours=100),
        objections=objections or [],
    )


@pytest.fixture
def mk():
    return make_request
