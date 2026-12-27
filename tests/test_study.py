"""Durable resume, policy safety, MiniLM and non-happy-path controls."""

import asyncio
from types import SimpleNamespace
import pytest
from streamlit.testing.v1 import AppTest

from netdoctor.diagnostics import NODES, classify
from netdoctor.evaluate import ExerciseLab, trials, valid_stimulus
from netdoctor.knowledge import Knowledge
from netdoctor.lab import Lab
from netdoctor.store import Store
from netdoctor.workflow import Workflow


@pytest.fixture(scope="module")
def kb(tmp_path_factory):
    return Knowledge(tmp_path_factory.mktemp("study"))


def test_resume_once_after_new_session(tmp_path, kb):
    db = Store(tmp_path)
    lab = Lab()
    run = asyncio.run
    run(lab.inject("app-node", "disk"))
    original = Workflow(lab, db, kb, False)
    old = run(original.start("app-node"))
    lab2 = Lab()
    restored = Workflow(lab2, Store(tmp_path), kb, False)
    state = run(restored.restore(run(lab2.fleet())))
    assert state["incident"] == old["incident"]
    assert state["before"]["ticket"] == old["before"]["ticket"]
    assert run(restored.decide(True))["status"] == "verified"
    assert not db.waiting()
    with pytest.raises(ValueError):
        run(original.decide(True))
    assert db.query()[0]["verified"] == 1


def test_expired_checkpoint_does_not_mutate_new_exercise(tmp_path, kb):
    db = Store(tmp_path)
    lab = Lab()
    asyncio.run(lab.inject("db-node", "dns"))
    old = Workflow(lab, db, kb, False)
    asyncio.run(old.start("db-node"))
    another = SimpleNamespace(live=True)
    fresh = Workflow(another, db, kb, False)
    assert asyncio.run(fresh.restore({"db-node": {"ticket": "different"}})) is None
    assert not db.waiting()
    assert db.query("SELECT state FROM incidents")[0]["state"] == "expired"
    with pytest.raises(ValueError):
        asyncio.run(old.decide(True))


def test_dashboard_refresh_restores_decision(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("NETDOCTOR_LAB", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)

    def boot():
        return AppTest.from_file("../app.py", default_timeout=90).run()

    initial = boot()
    next(b for b in initial.button if b.label == "Run diagnosis").click().run()
    second = boot()
    assert not second.exception
    assert second.session_state["result"]["incident"] == initial.session_state["result"]["incident"]
    next(b for b in second.button if b.label == "Approve & verify").click().run()
    assert second.session_state["result"]["status"] == "verified"
    assert not any(b.label == "Approve & verify" for b in boot().button)


@pytest.mark.parametrize("case", [t for t in trials() if t[1] != "single"])
def test_non_actionable(case, tmp_path, kb):
    node, group, fault, expected = case
    lab = ExerciseLab()
    if group != "baseline":
        asyncio.run(lab.inject_control(node, fault))
    flow = Workflow(lab, Store(tmp_path), kb, False)
    s = asyncio.run(flow.start(node))
    assert valid_stimulus(fault, s["before"])
    assert s["kind"] == expected and not s["action"] and not flow.pending
    assert s["status"] == ("review" if group == "compound" else "healthy")
    assert s["calls"] == 2


@pytest.mark.parametrize(
    "reply",
    [
        None,
        {"issue": "cpu", "citations": ["guide-cpu"]},
        {"issue": "loss", "citations": ["invented"]},
        {"issue": "loss", "citations": ["guide-cpu"]},
    ],
)
def test_busy_or_contradictory_model_cannot_authorize(tmp_path, kb, reply, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test")
    monkeypatch.setattr("netdoctor.workflow.second_opinion", lambda m, k: (reply, k.guides("health", 6)))
    lab = Lab()
    asyncio.run(lab.inject("app-node", "loss"))
    flow = Workflow(lab, Store(tmp_path), kb)
    result = asyncio.run(flow.start("app-node"))
    assert result["kind"] == "loss" and result["needs_review"]
    assert result["status"] == "review" and not flow.pending and not result["action"]


def test_embedding_synonym_retrieval(kb):
    assert kb.guides("Out of RAM")[0]["id"] == "guide-memory"
    assert kb.guides("The drive is almost out of free space")[0]["id"] == "guide-disk"


@pytest.mark.parametrize(
    "answer,accept",
    [
        ("Disk usage is 93.8%. Identify large files.", True),
        ("Free space on the affected mount is 93.8%.", False),
        ("Disk usage is 85%.", False),
        ("Disk usage is 93.8% and latency is 100 ms.", False),
        ("DNS lookup failed. Disk usage is 93.8%.", False),
    ],
)
def test_reading_gate(answer, accept):
    from netdoctor.knowledge import corroborates

    reply = {"issue": "disk", "citations": ["guide-disk"], "answer": answer}
    assert corroborates(reply, "disk", [{"id": "guide-disk"}], {"disk": 93.8, "dns": True}) is accept


def test_boundaries():
    from netdoctor.diagnostics import replay, LIMITS

    sample = replay(NODES[0])
    for key, value in LIMITS.items():
        assert classify(dict(sample, **{key: value - 0.1})) == "healthy"
        assert classify(dict(sample, **{key: value})) == key
        assert classify(dict(sample, **{key: value + 0.1})) == key


def test_matching_model_still_requires_approval(tmp_path, kb, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test")
    reply = {"issue": "cpu", "citations": ["guide-cpu"], "answer": "CPU is 96%. Check worker quota."}
    monkeypatch.setattr("netdoctor.workflow.second_opinion", lambda m, k: (reply, k.guides("health", 6)))
    lab = Lab()
    asyncio.run(lab.inject("app-node", "cpu"))
    flow = Workflow(lab, Store(tmp_path), kb)
    s = asyncio.run(flow.start("app-node"))
    assert s["status"] == "pending" and flow.pending and not s["needs_review"]
    assert asyncio.run(flow.decide(False))["status"] == "declined"
    assert asyncio.run(lab.read("app-node"))["ticket"] == s["before"]["ticket"]
