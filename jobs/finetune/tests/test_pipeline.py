import gzip
import json

import httpx
import pytest

import build_dataset as B
import eval as E
import export as X
import label_draft as L
import review as R
from common import DIMENSIONS
from common_io import REPO
from hosted import Chat, Quota
from make_notebook import notebook


@pytest.fixture(scope="module")
def rows():
    with gzip.open(REPO / "data/snapshots/cards.jsonl.gz", "rt", encoding="utf-8") as f:
        cards = [json.loads(line) for line in f]
    return B.build(cards, B.load_ideas())


def labelled(rows, checked=None):
    return [{**r, "label": {"score": 3.0, "confidence": 0.5, "evidence_ids": [r["evidence"][0]["evidence_id"]],
                            "reason": "x"}, "checked_by": checked} for r in rows]


def test_size_dimensions_and_split_by_idea(rows):
    assert len(rows) >= 300
    assert {r["dimension"] for r in rows} == set(DIMENSIONS)
    train = {r["idea_id"] for r in rows if r["split"] == "train"}
    test = {r["idea_id"] for r in rows if r["split"] == "test"}
    assert train and test and not train & test
    assert sum(r["split"] == "test" for r in rows) >= 60
    assert len({r["id"] for r in rows}) == len(rows)


def test_prompt_matches_runtime_contract(rows):
    r = rows[0]
    assert r["system"].startswith(f"Score the idea on {r['dimension']} using rubric {r['rubric_version']}.")
    assert r["user"].startswith("IDEA: ") and "<<DATA " in r["user"]
    assert all(f"[{e['evidence_id']}]" in r["user"] for e in r["evidence"])
    assert 1 <= len(r["evidence"]) <= 10


def test_invented_evidence_ids_are_dropped(rows):
    reply = json.dumps({"score": 4.2, "confidence": 0.9, "evidence_ids": ["card_fake#c0"], "reason": "r"})
    assert L.clean(reply, rows[0])["evidence_ids"] == []
    assert L.clean(reply, rows[0])["score"] == 0
    assert L.clean("not json", rows[0]) is None


def test_review_selection_is_split_between_members(rows):
    data = labelled(rows)
    mine, theirs = R.selection(data, "hussain"), R.selection(data, "ahsan")
    assert len(mine) == len(theirs) == 30
    assert not {r["id"] for r in mine} & {r["id"] for r in theirs}
    assert {r["split"] for r in mine + theirs} == {"test"}
    assert {r["dimension"] for r in mine} == set(DIMENSIONS)


def test_review_records_changes(rows):
    row = labelled(rows[:1])[0]
    assert not R.apply(row, "7", "hussain")
    assert R.apply(row, "1.5", "hussain")
    assert row["label"]["score"] == 1.5 and row["draft_label"]["score"] == 3 and row["changed"]


def test_export_keeps_splits_apart(rows):
    data = labelled(rows, "hussain")
    parts = X.export(data)
    idea_of = {r["user"]: r["idea_id"] for r in data}
    train = {idea_of[p["messages"][1]["content"]] for p in parts["train"]}
    val = {idea_of[p["messages"][1]["content"]] for p in parts["val"]}
    assert not train & val
    assert not (train | val) & {r["idea_id"] for r in parts["test"]}
    assert X.export(labelled(rows))["test"] == []


def test_metrics(rows):
    test = labelled(rows[:2], "hussain")
    good = json.dumps({"score": 4, "confidence": 1, "evidence_ids": [test[0]["label"]["evidence_ids"][0], "nope"]})
    m = E.metrics(test, [{"id": test[0]["id"], "content": good}, {"id": test[1]["id"], "content": "oops"}])
    assert (m["valid_json"], m["mae"], m["within_1"], m["real_ids"]) == (0.5, 1.0, 1.0, 0.5)
    with pytest.raises(ValueError):
        E.metrics(test, [])


def test_daily_quota_stops_cleanly():
    transport = httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": "7200"}))
    with pytest.raises(Quota):
        Chat(base="http://x", model="m", key="k", transport=transport)("s", "u")


def test_committed_notebook_is_current():
    assert json.loads((REPO / "jobs/finetune/train.ipynb").read_text()) == notebook()


def test_bare_card_id_is_accepted(rows):
    r = rows[0]
    card = r["evidence"][0]["evidence_id"].split("#")[0]
    reply = json.dumps({"score": 3, "confidence": 0.8, "evidence_ids": [card], "reason": "r"})
    assert L.clean(reply, r)["score"] == 3


def test_network_drop_stops_cleanly():
    def fail(_):
        raise httpx.ConnectError("down")
    with pytest.raises(Quota):
        Chat(base="http://x", model="m", key="k", transport=httpx.MockTransport(fail), sleep=lambda _: None)("s", "u")
