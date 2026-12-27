"""Bounded graph. Only a resumed, approved run can register the recovery tool."""

import asyncio
import json
from datetime import timedelta
import os
import time
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import START, END, StateGraph
from langgraph.types import Command, interrupt
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from .diagnostics import GUIDES, classify, evidence, title
from .knowledge import corroborates, generate, second_opinion
from .store import MEMORY


class State(TypedDict, total=False):
    node: str
    before: dict
    after: dict
    kind: str
    action: str
    incident: int
    status: str
    needs_review: bool
    approved: bool
    executed: bool
    sources: list
    explanation: str
    generation: dict | None
    calls: int
    seconds: float
    started: float


class Workflow:
    """A single-use approval backed by a durable SQLite interrupt."""

    def __init__(self, lab, store, knowledge, use_model=True):
        self.lab, self.db, self.knowledge = lab, store, knowledge
        self.use_model = use_model
        self.config = {"configurable": {"thread_id": uuid4().hex}}
        self.pending = False
        self.started = False
        self.tools = FastMCP("Read-only probes", log_level="WARNING")

        @self.tools.tool()
        async def inspect_node(node: str) -> dict[str, Any]:
            """Read resource, process and peer metrics."""
            return await lab.read(node)

        @self.tools.tool()
        def resolved_cases(node: str, issue: str) -> dict[str, Any]:
            """Find only verified incidents with this signal on this device."""
            return {"rows": store.query(MEMORY, (node, issue))}

        g = StateGraph(State)
        for fn in (self.diagnose, self.approval, self.execute, self.verify):
            g.add_node(fn.__name__, fn)
        g.add_edge(START, "diagnose")
        g.add_conditional_edges("diagnose", lambda s: "approval" if s.get("action") else END)
        g.add_conditional_edges("approval", lambda s: "execute" if s["approved"] else END)
        g.add_edge("execute", "verify")
        g.add_edge("verify", END)
        self.builder = g
        self.path = str(store.directory / "checkpoints.sqlite3")
        self.incident = None

    async def call(self, server, tool, **args):
        async with create_connected_server_and_client_session(
            server, read_timeout_seconds=timedelta(seconds=16)
        ) as client:
            result = await client.call_tool(tool, args)
            if result.isError:
                raise RuntimeError("The requested lab tool failed.")
            if result.structuredContent is not None:
                return result.structuredContent
            return json.loads(result.content[0].text)

    async def diagnose(self, s):
        node = s["node"]
        before = await self.call(self.tools, "inspect_node", node=node)
        kind = classify(before)
        sample = self.db.sample(node, before)
        history = await self.call(self.tools, "resolved_cases", node=node, issue=kind)
        refs = self.knowledge.search(kind, node, title(kind), history["rows"])
        action = GUIDES[kind].action if kind in GUIDES and before.get("ticket") else ""
        generation = None
        review = False
        if kind in GUIDES and self.use_model and os.getenv("OLLAMA_MODEL", "").strip():
            generation, candidates = await asyncio.to_thread(second_opinion, before, self.knowledge)
            # Neither the model nor a disagreement can authorize a write.
            review = not corroborates(generation, kind, candidates, before)
            if review:
                action = ""
        incident = self.db.begin(sample, kind, action, self.thread) if kind != "healthy" or review else 0
        return dict(
            before=before,
            kind=kind,
            action=action,
            incident=incident,
            explanation=evidence(kind, before, node),
            sources=refs,
            calls=2,
            generation=generation,
            needs_review=review,
            seconds=time.perf_counter() - s["started"],
            status="pending" if action else ("healthy" if not incident else "review"),
        )

    def approval(self, s):
        answer = interrupt({"node": s["node"], "action": s["action"], "incident": s["incident"]})
        if answer is not True:
            self.db.update(s["incident"], "declined")
            return {"approved": False, "status": "declined"}
        return {"approved": True, "status": "approved"}

    async def execute(self, s):
        if s.get("approved") is not True or GUIDES[s["kind"]].action != s["action"]:
            raise PermissionError("Explicit approval required")
        gated = FastMCP("One approved action", log_level="WARNING")

        @gated.tool()
        async def undo_exercise() -> dict[str, bool]:
            """Undo only the exercise matched to this investigation."""
            return {"ok": await self.lab.recover(s["node"], s["action"], s["before"]["ticket"])}

        result = await self.call(gated, "undo_exercise")
        return {"executed": result["ok"], "calls": s["calls"] + 1}

    async def verify(self, s):
        after = await self.call(self.tools, "inspect_node", node=s["node"])
        sample = self.db.sample(s["node"], after)
        ok = s["executed"] and not after.get("ticket") and classify(after) == "healthy"
        status = "verified" if ok else "unverified"
        self.db.update(s["incident"], status, sample)
        if ok:
            self.knowledge.remember(s)
        return {"after": after, "status": status, "calls": s["calls"] + 1}

    @property
    def thread(self):
        return self.config["configurable"]["thread_id"]

    async def invoke(self, value):
        # Streamlit creates a new event loop per request. Open and close the async
        # SQLite connection on that loop, using the same thread and file on resume.
        async with AsyncSqliteSaver.from_conn_string(self.path) as saver:
            graph = self.builder.compile(checkpointer=saver)
            out = await graph.ainvoke(value, self.config)
            self.pending = bool(out.pop("__interrupt__", None))
            self.incident = out["incident"]
            if not self.pending:
                await saver.adelete_thread(self.thread)
            return out

    async def start(self, node):
        if self.started:
            raise RuntimeError("Start a new investigation")
        self.started = True
        return await self.invoke({"node": node, "started": time.perf_counter()})

    async def restore(self, fleet):
        """Reattach a pending decision in the local, single-operator dashboard."""
        if self.started:
            raise ValueError("Use a new workflow to restore a decision")
        async with AsyncSqliteSaver.from_conn_string(self.path) as saver:
            graph = self.builder.compile(checkpointer=saver)
            for row in self.db.waiting():
                self.config["configurable"]["thread_id"] = row["thread"]
                snap = await graph.aget_state(self.config)
                state = snap.values
                if "approval" not in snap.next or state.get("incident") != row["incident"]:
                    continue
                ticket = state["before"]["ticket"]
                sample = fleet.get(row["device"], {})
                if self.lab.live and not sample:
                    continue  # A temporarily unreachable node is not proof of expiry.
                if (self.lab.live or sample.get("ticket")) and ticket != sample.get("ticket"):
                    if self.db.claim(row["incident"], self.thread):
                        self.db.update(row["incident"], "expired")
                        await saver.adelete_thread(self.thread)
                    continue
                if not self.lab.live:
                    self.lab.demo[row["device"]] = (state["kind"], ticket)
                self.incident = row["incident"]
                self.started = self.pending = True
                return state
        return None

    async def decide(self, approved):
        if not self.pending or not isinstance(approved, bool):
            raise ValueError("An active decision and an explicit boolean are required")
        self.pending = False
        if not self.db.claim(self.incident, self.thread):
            raise ValueError("This decision was already answered or expired")
        try:
            return await self.invoke(Command(resume=approved))
        except Exception:
            self.db.update(self.incident, "unverified")
            raise

    def ask(self, s, question):
        history = self.db.query(MEMORY, (s["node"], s["kind"]))
        docs = self.knowledge.search(s["kind"], s["node"], question, history)
        if not docs:
            docs = self.knowledge.guides(question, 2)
        response = generate(s, question, docs) if self.use_model else None
        if corroborates(response, s["kind"], docs, s["before"]):
            return response["answer"], [d for d in docs if d["id"] in response["citations"]], True
        return s["explanation"] + " " + " ".join(x["text"] for x in docs[:2]), docs[:2], False
