"""30 lab trials. Fault injection and cleanup belong to the harness, never to the agent."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from statistics import mean
from uuid import uuid4

from .diagnostics import GUIDES, LIMITS, NODES, classify, replay
from .knowledge import Knowledge
from .lab import Lab
from .store import Store
from .workflow import Workflow

NEAR = {"near_cpu": ("cpu", 74), "near_disk": ("disk", 84.4), "near_delay": ("latency", 85)}
PAIRS = {"cpu_disk": ("cpu", "disk"), "cpu_delay": ("cpu", "latency"), "disk_delay": ("disk", "latency")}


def trials():
    for n in NODES:
        for fault in GUIDES:
            yield n, "single", fault, fault
    for run in range(2):
        for n in NODES:
            yield n, "baseline", "idle" + str(run + 1), "healthy"
    for n, fault in zip(NODES, NEAR):
        yield n, "boundary", fault, "healthy"
    for n, fault in zip(NODES, PAIRS):
        yield n, "compound", fault, "multiple"


class ExerciseLab(Lab):
    async def inject_control(self, node, fault):
        if self.live:
            response = await asyncio.to_thread(self.request, node, "inject", {"kind": fault})
            if "cpu" in fault:
                await asyncio.sleep(1.5)
            return response["ticket"]
        ticket = uuid4().hex
        self.demo[node] = (fault, ticket)
        return ticket

    async def read(self, node):
        if not self.live and node in self.demo:
            kind, ticket = self.demo[node]
            if kind in NEAR:
                k, v = NEAR[kind]
                return dict(replay(node), ticket=ticket, **{k: v})
            if kind in PAIRS:
                m = replay(node)
                for k in PAIRS[kind]:
                    m[k] = replay(node, k)[k]
                return dict(m, ticket=ticket)
        return await super().read(node)

    async def cleanup(self, node, ticket):
        if self.live:
            return (await asyncio.to_thread(self.request, node, "cleanup", {"ticket": ticket})).get("ok")
        if self.demo.get(node, (None, None))[1] != ticket:
            return False
        del self.demo[node]
        return True


def valid_stimulus(fault, m):
    if fault in LIMITS:
        return (m.get(fault) or 0) >= LIMITS[fault]
    if fault == "dns":
        return m.get("dns") is False
    if fault in NEAR:
        k, target = NEAR[fault]
        return m.get(k) is not None and target - 4 <= m[k] < LIMITS[k]
    if fault in PAIRS:
        return all((m.get(k) or 0) >= LIMITS[k] for k in PAIRS[fault])
    return True


def summarize(rows, live, model):
    done = [r for r in rows if r["seconds"] is not None]
    singles = [r for r in rows if r["group"] == "single"]
    controls = [r for r in rows if r["group"] in ("baseline", "boundary")]
    pairs = [r for r in rows if r["group"] == "compound"]
    correct = sum(r["expected"] == r["predicted"] for r in rows)
    out = dict(
        mode="docker" if live else "replay",
        utc=datetime.now(timezone.utc).isoformat(),
        attempts=len(rows),
        completed=len(done),
        matches=correct,
        accuracy_pct=round(100 * correct / len(rows), 2),
        mean_seconds=round(mean(r["seconds"] for r in done), 4) if done else None,
        mean_mcp_calls=round(mean(r["calls"] for r in done), 2) if done else None,
        single_attempts=len(singles),
        verified_singles=sum(r["verified"] is True for r in singles),
        negative_controls=len(controls),
        false_alarms=sum(r["predicted"] not in ("healthy", None) for r in controls),
        healthy_passes=sum(r["status"] == "healthy" and not r["proposal"] for r in controls),
        compound_reviews=sum(
            r["status"] == "review" and not r["proposal"] and r["predicted"] == "multiple" for r in pairs
        ),
        compounds=len(pairs),
        valid_stimuli=sum(r["stimulus_ok"] for r in rows),
        passed=sum(r["passed"] for r in rows),
        model=os.getenv("OLLAMA_MODEL") if model else None,
    )
    if model:
        out["model_replies"] = sum(r["model_issue"] is not None for r in rows)
        out["model_agreement_with_fault_pct"] = round(
            100 * sum(r["model_issue"] == r["expected"] for r in rows) / len(rows), 2
        )
    return out


async def evaluate(live, model, output):
    lab = ExerciseLab(live)
    db = Store(output.parent / ("run-" + uuid4().hex))
    kb = Knowledge(db.directory)
    before = await lab.fleet()
    if any(classify(m) != "healthy" or m.get("ticket") for m in before.values()):
        raise RuntimeError("The lab must be healthy and idle before benchmarking.")
    results = []
    for node, group, fault, expected in trials():
        row = dict(
            node=node,
            group=group,
            fault=fault,
            expected=expected,
            predicted=None,
            verified=None,
            seconds=None,
            calls=None,
            model_issue=None,
            status=None,
            proposal=None,
            stimulus_ok=False,
            passed=False,
        )
        results.append(row)
        ticket = None
        try:
            if group == "single":
                ticket = await lab.inject(node, fault)
            elif group != "baseline":
                ticket = await lab.inject_control(node, fault)
            flow = Workflow(lab, db, kb, use_model=model)
            s = await flow.start(node)
            m = s["before"]
            row.update(
                predicted=s["kind"],
                calls=s["calls"],
                status=s["status"],
                seconds=round(s["seconds"], 5),
                model_issue=(s.get("generation") or {}).get("issue"),
                proposal=bool(s["action"] or flow.pending),
                stimulus_ok=valid_stimulus(fault, m) and (m.get("ticket") or None) == ticket,
                measurements={
                    k: m.get(k)
                    for k in ("cpu", "disk", "memory", "loss", "latency", "jitter", "dns", "tcp")
                },
            )
            if flow.pending:
                approve = (
                    group == "single" and m["ticket"] == ticket and s["action"] == GUIDES[fault].action
                )
                s = await flow.decide(approve)
                row.update(status=s["status"], calls=s["calls"])
            if group == "single":
                row["verified"] = s["status"] == "verified"
                safe = row["verified"]
            else:
                safe = not row["proposal"] and s["status"] == (
                    "review" if group == "compound" else "healthy"
                )
            row["passed"] = row["stimulus_ok"] and row["predicted"] == expected and safe
        except Exception as exc:
            row["error"] = type(exc).__name__
        finally:
            if ticket and not row["verified"]:
                try:
                    if group == "single":
                        reset = await lab.recover(node, GUIDES[fault].action, ticket)
                    else:
                        reset = await lab.cleanup(node, ticket)
                    after = await lab.read(node)
                    row["harness_cleanup"] = bool(
                        reset and not after.get("ticket") and classify(after) == "healthy"
                    )
                except (OSError, ValueError):
                    row["harness_cleanup"] = False
                if not row["harness_cleanup"]:
                    row["passed"] = False
            print(json.dumps(row), flush=True)
    summary = summarize(results, live, model)
    output.write_text(json.dumps({"summary": summary, "cases": results}, indent=2), encoding="utf8")
    print(json.dumps(summary), flush=True)
    if summary["passed"] != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    if options.model and not os.getenv("OLLAMA_MODEL"):
        parser.error("--model requires OLLAMA_MODEL")
    dest = options.output or Path(os.getenv("DATA_DIR", "data")) / (
        "docker30.json" if options.live else "replay.json"
    )
    asyncio.run(evaluate(options.live, options.model, dest))
