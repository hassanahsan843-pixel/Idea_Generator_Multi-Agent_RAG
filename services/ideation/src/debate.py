"""M8: Ideator -> Gap Analyst -> Skeptic -> Critic, repeated for at most 3 rounds (Desc Fig. 2).

Code, not a model, enforces the rules: every idea cites real gap evidence, fits the student's hours and is not a
renamed copy of a KB product. The Skeptic can drop it only with a fatal objection that the critic accepts.
"""

from __future__ import annotations

import json
import re
import uuid

from pydantic import BaseModel

from common import Profile
from common.config import load_yaml
from common.llm import BudgetExceeded, LLMClient, LLMError
from common.prompts import load_prompt
from common.scoring import local_wrap
from common.trace import Tracer

from .clients import Services
from .models import (
    AnalystOut,
    DiscoverRequest,
    DiscoverResponse,
    Dropped,
    Idea,
    IdeaDraft,
    IdeatorOut,
    SkepticOut,
)


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).strip()


def jaccard(a: str, b: str) -> float:
    x, y = set(norm(a).split()), set(norm(b).split())
    return len(x & y) / len(x | y) if x and y else 0.0


def is_renamed_copy(title: str, products: list[dict]) -> str | None:
    """Name of the KB product this idea only renames, if any: same name, or at least 80% of the same words."""
    for p in products:
        n = p.get("name", "")
        if norm(title) == norm(n) or jaccard(title, n) >= 0.8:
            return n
    return None


def max_rounds(requested: int) -> int:
    try:
        cap = int(load_yaml("budgets.yaml").get("debate", {}).get("max_rounds", 3))
    except Exception:
        cap = 3
    return max(1, min(requested, cap, 3))


async def _json(
    llm: LLMClient,
    schema: type[BaseModel],
    system: str,
    user: str,
    run_id: str,
    agent: str,
    tracer: Tracer,
    parent: int | None,
    max_tokens: int = 1200,
):
    """One agent call. A model that cannot produce valid JSON gives an empty result for that step, not a crashed run."""
    t = tracer.timer()
    try:
        out, res = await llm.chat_json(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            schema,
            run_id=run_id,
            agent=agent,
            max_tokens=max_tokens,
        )
    except BudgetExceeded:
        raise
    except LLMError as e:
        tracer.emit(agent, "llm_call", parent, error=f"{type(e).__name__}: {str(e)[:150]}", latency_ms=t.ms())
        return None
    tracer.emit(
        agent,
        "llm_call",
        parent,
        model=res.model,
        tokens_in=res.tokens_in,
        tokens_out=res.tokens_out,
        cost_usd=res.cost_usd,
        latency_ms=res.latency_ms,
        cache_hit=res.cache_hit,
    )
    return out


def gap_block(gaps: list[dict]) -> str:
    return json.dumps(
        [
            {
                "title": g["title"],
                "description": g["description"][:400],
                "evidence_ids": g["evidence_ids"][:6],
                "closest_products": [p.get("name", "") for p in g.get("closest_products", [])][:4],
            }
            for g in gaps
        ],
        ensure_ascii=False,
    )


def profile_block(p: Profile) -> str:
    return (
        f"skills={p.skills}; hours_per_week={p.hours_per_week}; weeks={p.weeks_available}; team={p.team_size}; "
        f"available_hours={p.available_hours:g}; compute={p.compute}; goal={p.goal}; interests={p.interests}"
    )


def evid_lines(items: list[dict]) -> str:
    return "\n".join(
        f"[{i['evidence_id']}] ({i.get('kind', '')}, {i['source']}, {i.get('name', '')}) {i['quote'][:300]}"
        for i in items
    )


async def discover(
    req: DiscoverRequest, llm: LLMClient, svc: Services, tracer: Tracer | None = None
) -> DiscoverResponse:
    tracer = tracer or Tracer(req.run_id)
    p = req.profile
    root = tracer.emit("ideation", "decision", input={"niche_wish": req.niche_wish, "n_ideas": req.n_ideas})
    ideator_sys, v_ide = load_prompt("ideator")
    analyst_sys, v_gap = load_prompt("gap_analyst")
    skeptic_sys, v_sk = load_prompt("skeptic")

    # Step 2 (Desc Fig. 2): niches and gaps that fit the profile
    text = " ".join([req.niche_wish or "", *p.interests]).strip() or "software project"
    niches = await svc.match_niches(text, p.interests)
    gaps = await svc.gaps(30)
    if niches:
        keep = {n["id"] for n in niches if "id" in n}
        narrowed = [g for g in gaps if g.get("niche_id") in keep]
        gaps = narrowed or gaps
    gaps = [g for g in gaps if g.get("evidence_ids")][:12]
    gap_ids = {i for g in gaps for i in g["evidence_ids"]}
    tracer.emit(
        "ideation",
        "tool_call",
        root,
        tool="analyst_gaps",
        output={"n_gaps": len(gaps), "niches": [n.get("name") for n in niches]},
    )

    survivors: list[Idea] = []
    dropped: list[Dropped] = []
    last_objections: list[str] = []
    rounds_run = 0

    for rnd in range(1, max_rounds(req.max_rounds) + 1):
        rounds_run = rnd
        round_root = tracer.emit(
            "ideation", "decision", root, tool="round", input={"round": rnd, "survivors": len(survivors)}
        )
        need = req.n_ideas - len(survivors)
        # 3. Ideator
        if need > 0 and gaps:
            user = (
                f"STUDENT: {profile_block(p)}\nNICHE WISH: {req.niche_wish or 'none'}\nPROPOSE: up to {need} ideas\n"
                f"ALREADY KEPT (do not repeat): {[i.title for i in survivors]}\n"
                f"EARLIER OBJECTIONS: {last_objections or 'none'}\nGAPS:\n{local_wrap(gap_block(gaps))}"
            )
            out = await _json(
                llm,
                IdeatorOut,
                ideator_sys.replace("{n_ideas}", str(need)),
                user,
                req.run_id,
                "ideator",
                tracer,
                round_root,
            )
            drafts = out.ideas if out else []  # type: ignore[union-attr]
        else:
            drafts = []
        fresh: list[Idea] = []
        for d in drafts[:need]:
            reason = await rule_check(d, p, gap_ids, survivors + fresh, svc, req.run_id)
            if reason:
                dropped.append(Dropped(title=d.title, round=rnd, reason=reason[1], kind=reason[0]))  # type: ignore[arg-type]
                tracer.emit(
                    "ideation", "decision", round_root, tool="drop", output={"title": d.title, "why": reason[1]}
                )
                continue
            fresh.append(
                Idea(
                    id="gen_" + uuid.uuid4().hex[:8],
                    title=d.title,
                    text=d.text,
                    niche=d.niche,
                    gap_evidence_ids=[i for i in d.gap_evidence_ids if i in gap_ids],
                    est_hours=d.est_hours,
                )
            )
        # 4. Gap Analyst: complaints and missing features for each new idea
        evidence: dict[str, dict] = {}
        for idea in fresh:
            complaints = await svc.search(f"{idea.title}. {idea.text}", ["complaint"], 5, req.run_id)
            tracer.emit(
                "gap_analyst",
                "tool_call",
                round_root,
                tool="search_kb",
                output={"idea": idea.title, "n": len(complaints)},
            )
            for c in complaints:
                evidence[c["evidence_id"]] = c
            if complaints:
                user = f"IDEA: {idea.title}. {idea.text}\nCOMPLAINTS:\n{local_wrap(evid_lines(complaints))}"
                a = await _json(llm, AnalystOut, analyst_sys, user, req.run_id, "gap_analyst", tracer, round_root, 600)
                if a:
                    ok = {c["evidence_id"] for c in complaints}
                    idea.missing_features = [
                        m.model_copy(update={"evidence_ids": [i for i in m.evidence_ids if i in ok]})
                        for m in a.missing_features
                        if any(i in ok for i in m.evidence_ids)
                    ]  # type: ignore[union-attr]
        # 5. Skeptic argues against every idea still standing, with evidence from the KB
        pool = survivors + fresh
        if pool:
            block = []
            for k, idea in enumerate(pool):
                prods = await svc.search(f"{idea.title}. {idea.text}", ["product"], 4, req.run_id)
                comps = await svc.search(idea.text, ["complaint"], 3, req.run_id)
                for it in prods + comps:
                    evidence[it["evidence_id"]] = it
                block.append(
                    f"IDEA {k}: {idea.title}. {idea.text} (est_hours={idea.est_hours})\n{evid_lines(prods + comps)}"
                )
            user = f"STUDENT: {profile_block(p)}\n" + local_wrap("\n\n".join(block))
            sk = await _json(llm, SkepticOut, skeptic_sys, user, req.run_id, "skeptic", tracer, round_root)
            objections = sk.objections if sk else []  # type: ignore[union-attr]
        else:
            objections = []
        # 6. Critic keeps only objections backed by real evidence
        claims, meta = [], {}
        for n, o in enumerate(objections):
            ids = [i for i in o.evidence_ids if i in evidence]
            if o.idea >= len(pool) or not ids:
                tracer.emit(
                    "critic",
                    "decision",
                    round_root,
                    tool="discard",
                    output={"why": "no real evidence id", "text": o.text[:80]},
                )
                continue
            cid = f"obj{rnd}_{n}"
            claims.append({"claim_id": cid, "text": o.text, "evidence_ids": ids, "dimension": o.dimension})
            meta[cid] = (pool[o.idea], o, ids)
        verdicts = await svc.check(claims, req.run_id) if claims else {}
        defeated: set[str] = set()
        last_objections = []
        for cid, (idea, o, ids) in meta.items():
            res = verdicts.get(cid)
            accepted = bool(res and res.get("supported"))
            tracer.emit(
                "critic",
                "decision",
                round_root,
                tool="check",
                output={
                    "idea": idea.title,
                    "accepted": accepted,
                    "fatal": o.fatal,
                    "verdict": res.get("verdict") if res else "critic_unreachable",
                },
            )
            if not accepted:
                continue
            last_objections.append(f"{idea.title}: {o.text}")
            if o.fatal:
                defeated.add(idea.id)
                dropped.append(
                    Dropped(
                        title=idea.title,
                        round=rnd,
                        kind="defeated",
                        reason=o.text,
                        evidence_ids=ids,
                        objection={"dimension": o.dimension, "text": o.text},
                    )
                )
            else:
                idea.objections.append({"dimension": o.dimension, "text": o.text, "claim_id": cid})
        survivors = [i for i in pool if i.id not in defeated]
        for i in survivors:
            i.rounds_survived += 1
        tracer.emit(
            "ideation",
            "decision",
            round_root,
            tool="round_end",
            output={"survivors": [i.title for i in survivors], "defeated": len(defeated)},
        )
        if not defeated and len(survivors) >= min(req.n_ideas, len(gaps)):
            break  # nothing was defeated and we have enough ideas: the debate has settled
        if not gaps:
            break

    tracer.emit(
        "ideation",
        "decision",
        root,
        output={"ideas": [i.title for i in survivors[: req.n_ideas]], "dropped": len(dropped), "rounds": rounds_run},
    )
    return DiscoverResponse(
        ideas=survivors[: req.n_ideas],
        dropped=dropped,
        rounds=rounds_run,
        niches=niches,
        prompt_versions={"ideator": v_ide, "gap_analyst": v_gap, "skeptic": v_sk},
    )


async def rule_check(
    d: IdeaDraft, p: Profile, gap_ids: set[str], existing: list[Idea], svc: Services, run_id: str
) -> tuple[str, str] | None:
    """Code-enforced rules. Returns (kind, reason) when the idea must be dropped."""
    cited = [i for i in d.gap_evidence_ids if i in gap_ids]
    if not cited:
        return "no_gap_evidence", "It does not cite any gap evidence from the analyst's list."
    if d.est_hours is not None and d.est_hours > p.available_hours:
        return "too_big", f"Needs about {d.est_hours:g} hours but the student has {p.available_hours:g}."
    if any(jaccard(d.title, e.title) >= 0.8 for e in existing):
        return "duplicate_title", "Same idea as one already kept."
    products = await svc.search(f"{d.title}. {d.text}", ["product"], 5, run_id)
    copy = is_renamed_copy(d.title, products)
    if copy:
        return "renamed_copy", f"Only renames the existing product {copy}."
    return None
