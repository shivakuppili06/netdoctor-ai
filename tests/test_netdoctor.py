import asyncio
import json
from unittest.mock import Mock

import pytest
from netdoctor.diagnostics import GUIDES, NODES, classify, replay
from netdoctor.knowledge import Knowledge, generate
from netdoctor.lab import Lab
from netdoctor.reports import sanitized, upload
from netdoctor.store import Store
from netdoctor.workflow import Workflow


@pytest.fixture(scope="module")
def kb(tmp_path_factory):
    return Knowledge(tmp_path_factory.mktemp("kb"))


@pytest.fixture
def context(tmp_path, kb):
    return Lab(), Store(tmp_path), kb


def run(awaitable):
    return asyncio.run(awaitable)


@pytest.mark.parametrize("node", NODES)
@pytest.mark.parametrize("issue", GUIDES)
def test_identify_gate_and_recover(context, node, issue):
    lab, db, kb = context
    ticket = run(lab.inject(node, issue))
    flow = Workflow(lab, db, kb, False)
    s = run(flow.start(node))
    assert s["kind"] == issue and s["status"] == "pending"
    assert run(lab.read(node))["ticket"] == ticket
    assert s["calls"] == 2 and s["sources"][0]["id"] == "guide-" + issue
    with pytest.raises(ValueError):
        run(flow.decide("yes"))
    final = run(flow.decide(True))
    assert final["status"] == "verified" and final["calls"] == 4
    assert classify(final["after"]) == "healthy"
    with pytest.raises(ValueError):
        run(flow.decide(True))
    assert db.query()[0]["verified"] == 1


def test_decline_and_expired_ticket_never_enter_memory(context):
    lab, db, kb = context
    node = NODES[0]
    first = run(lab.inject(node, "cpu"))
    flow = Workflow(lab, db, kb, False)
    run(flow.start(node))
    assert run(flow.decide(False))["status"] == "declined"
    assert run(lab.read(node))["ticket"] == first
    another = Workflow(lab, db, kb, False)
    assert len(run(another.start(node))["sources"]) == 1
    assert run(lab.recover(node, GUIDES["cpu"].action, first))
    new_ticket = run(lab.inject(node, "cpu"))
    assert run(another.decide(True))["status"] == "unverified"
    assert run(lab.read(node))["ticket"] == new_ticket
    assert db.query()[0]["verified"] == 0
    assert db.query()[0]["incidents"] == 2


def test_retrieves_previous_verified_case(context):
    lab, db, kb = context
    for i in range(2):
        run(lab.inject("app-node", "latency"))
        flow = Workflow(lab, db, kb, False)
        s = run(flow.start("app-node"))
        if i:
            assert {r["id"] for r in s["sources"]} == {"guide-latency", "incident-1"}
        run(flow.decide(True))


def test_recent_case_survives_index_lag(context, monkeypatch):
    lab, db, kb = context
    run(lab.inject("cache-node", "loss"))
    flow = Workflow(lab, db, kb, False)
    run(flow.start("cache-node"))
    run(flow.decide(True))
    table = Mock()
    table.query.return_value = {"ids": [[]], "documents": [[]]}
    monkeypatch.setattr(kb, "table", table)
    run(lab.inject("cache-node", "loss"))
    state = run(Workflow(lab, db, kb, False).start("cache-node"))
    assert {row["id"] for row in state["sources"]} == {"guide-loss", "incident-1"}


def test_fail_closed_for_missing_or_mixed_evidence(context):
    m = replay("app-node")
    assert classify({}) == "unknown"
    assert classify(dict(m, cpu=float("nan"))) == "unknown"
    assert classify(dict(m, tcp=-1)) == "unknown"
    assert classify(dict(m, memory=101)) == "unknown"
    assert classify(dict(m, latency=False)) == "unknown"
    assert classify(dict(m, cpu=98, disk=96)) == "multiple"
    assert classify(dict(m, tcp=None)) == "tcp"
    assert classify(dict(m, loss=100, latency=None)) == "loss"
    assert classify(dict(m, latency=90)) == "latency"
    flow = Workflow(*context, False)
    assert run(flow.start("cache-node"))["status"] == "healthy"
    with pytest.raises(ValueError):
        run(flow.decide(True))


def test_export_allows_only_fixed_fields(context):
    lab, db, kb = context
    run(lab.inject("db-node", "cpu"))
    state = run(Workflow(lab, db, kb, False).start("db-node"))
    state["before"]["top"] = ["private-token"]
    state["generation"] = {"answer": "private-token"}
    report = sanitized(state, True)
    assert b"private-token" not in report and b"ticket" not in report
    client = Mock()
    upload(client, "sample", state, True)
    put = client.put_object.call_args.kwargs
    assert put["Key"].startswith("reports/") and put["ServerSideEncryption"] == "AES256"
    assert client.generate_presigned_url.call_args.kwargs["ExpiresIn"] == 300
    assert client.generate_presigned_url.call_args.kwargs["Params"]["Key"] == put["Key"]


def test_generation_contract(monkeypatch):
    from io import BytesIO

    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    observed = []

    def reply(request, timeout):
        observed.append(request.data)
        return BytesIO(
            json.dumps(
                {"message": {"content": json.dumps({"issue": "cpu", "answer": "CPU at 96%."})}}
            ).encode()
        )

    monkeypatch.setattr("netdoctor.knowledge.urlopen", reply)
    state = {"before": dict(replay("app-node", "cpu"), ticket="secret-ticket")}
    assert generate(state, "Explain", [])["issue"] == "cpu"
    assert b"secret-ticket" not in observed[0]
    monkeypatch.setattr("netdoctor.knowledge.urlopen", lambda *a, **k: BytesIO(b"invalid"))
    assert generate(state, "Explain", []) is None
