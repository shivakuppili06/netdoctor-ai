"""Regression tests for the paired, frozen comparison. No inference or network required."""

from copy import deepcopy
import json
from io import BytesIO

import pytest

from netdoctor.compare import (
    ORIGINAL_LIMITS,
    ORIGINAL_OPTIONS,
    ORIGINAL_METRICS,
    compare,
    validate_inputs,
)
from netdoctor.diagnostics import NODES, GUIDES, replay
from netdoctor.knowledge import generate, QUESTION, INSTRUCTIONS, SCHEMA
from netdoctor.score import template


@pytest.fixture
def pair():
    rows = [
        dict(node=node, expected=issue, measurements=replay(node, issue))
        for node in NODES
        for issue in GUIDES
    ]
    raw = dict(
        temperature=0,
        seed=42,
        source="docker.json",
        generation_options=ORIGINAL_OPTIONS,
        thresholds=ORIGINAL_LIMITS,
        model="small",
        digest="original",
        instructions=INSTRUCTIONS,
        question=QUESTION,
        documents=[{"id": "guide-" + issue, "text": g.text} for issue, g in GUIDES.items()],
        retrieval=[],
        cases=[
            dict(
                id=i,
                node=r["node"],
                expected=r["expected"],
                seconds=1,
                measurements={k: r["measurements"][k] for k in ORIGINAL_METRICS},
                reply=None,
            )
            for i, r in enumerate(rows, 1)
        ],
    )
    other = deepcopy(raw)
    other.update(model="large", digest="new")
    return rows, raw, other


def test_frozen_changes_rejected(pair):
    rows, raw, other = pair
    validate_inputs(*pair)
    for change in [
        {"documents": list(reversed(raw["documents"]))},
        {"instructions": "Different prompt"},
        {"digest": raw["digest"]},
        {"cases": raw["cases"][:-1]},
        {"thresholds": dict(ORIGINAL_LIMITS, cpu=95)},
        {"generation_options": dict(ORIGINAL_OPTIONS, num_ctx=1024)},
    ]:
        with pytest.raises(ValueError):
            validate_inputs(rows, raw, dict(other, **change))
    other["cases"][5]["measurements"]["dns"] = 0
    with pytest.raises(ValueError, match="Measurements changed"):
        validate_inputs(*pair)


def test_paired_changes_and_missing_responses(pair):
    rows, raw, other = pair

    def grade(run, index):
        case = run["cases"][index]
        cited = ["guide-" + case["expected"]]
        case["reply"] = {
            "model": run["model"],
            "issue": case["expected"],
            "answer": "fixture",
            "citations": cited,
        }
        review = template(run)
        review["rubric"] = {"faithful": "fixture"}
        for j, r in enumerate(review["review"]):
            r.update(faithful=j == index, supported_ids=cited if j == index else [], note="fixture")
        return review

    a, b = grade(raw, 0), grade(other, 1)
    result = compare(rows, raw, a, other, b)
    assert result["scores"][0]["cases"] == 18 and result["scores"][1]["replies"] == 1
    assert result["paired_change"]["faithful"] == dict(
        gained=[2], lost=[1], unchanged=16, percentage_point_change=0.0
    )
    b["rubric"]["faithful"] = "changed"
    with pytest.raises(ValueError, match="rubric"):
        compare(rows, raw, a, other, b)


def test_ollama_requests_only_differ_in_model(pair, monkeypatch):
    rows, raw, other = pair
    requests = []

    def capture(req, timeout):
        requests.append(json.loads(req.data))
        return BytesIO(json.dumps({"message": {"content": "{}"}}).encode())

    monkeypatch.setattr("netdoctor.knowledge.urlopen", capture)
    for row in rows:
        for run in (raw, other):
            monkeypatch.setenv("OLLAMA_MODEL", run["model"])
            generate(
                {"before": dict(row["measurements"], ticket="private"), "kind": row["expected"]},
                run["question"],
                run["documents"],
            )
        a, b = requests[-2:]
        assert a.pop("model") != b.pop("model") and a == b
        assert a["options"] == ORIGINAL_OPTIONS and a["format"] == SCHEMA
        assert a["messages"][0] == dict(role="system", content=INSTRUCTIONS)
        payload = json.loads(a["messages"][1]["content"])
        assert payload == dict(
            references=raw["documents"],
            thresholds=ORIGINAL_LIMITS,
            question=QUESTION,
            measurements={k: row["measurements"][k] for k in ORIGINAL_METRICS},
        )
