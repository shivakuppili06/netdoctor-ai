"""One async interface for the isolated Docker exercises and local sample replays."""

import asyncio
import json
import os
import secrets
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request

from .diagnostics import GUIDES, NODES, replay


class Lab:
    def __init__(self, live=False):
        self.live = live
        self.demo = {}
        if live:
            if os.getenv("NETDOCTOR_LAB") != "1":
                raise RuntimeError("Live probes must run inside the lab.")
            key = Path("/data/key/secret")
            if not key.exists():
                try:
                    with key.open("x") as f:
                        f.write(secrets.token_hex(32))
                    key.chmod(0o644)
                except FileExistsError:
                    pass
            self.key = key.read_text()

    def request(self, node, endpoint, payload):
        if node not in NODES:
            raise ValueError("Unknown lab node")
        req = Request(
            f"http://{node}:8090/{endpoint}",
            None if payload is None else json.dumps(payload).encode(),
            headers={} if payload is None else {"X-Lab-Key": self.key},
        )
        with build_opener(ProxyHandler({})).open(req, timeout=6) as response:
            return json.load(response)

    async def read(self, node):
        if not self.live:
            kind, ticket = self.demo.get(node, ("healthy", ""))
            return dict(replay(node, kind), ticket=ticket)
        for attempt in range(2):
            try:
                return await asyncio.to_thread(self.request, node, "metrics", None)
            except (OSError, ValueError):
                if attempt:
                    return {}
                await asyncio.sleep(0.2)

    async def fleet(self):
        return dict(zip(NODES, await asyncio.gather(*(self.read(n) for n in NODES))))

    async def inject(self, node, kind):
        if node not in NODES or kind not in GUIDES:
            raise ValueError("Unknown exercise")
        if self.live:
            response = await asyncio.to_thread(self.request, node, "inject", {"kind": kind})
            if kind in ("cpu", "memory"):
                await asyncio.sleep(1.5)
            return response["ticket"]
        if node in self.demo:
            raise ValueError("Exercise already running")
        ticket = secrets.token_hex(12)
        self.demo[node] = (kind, ticket)
        return ticket

    async def recover(self, node, action, ticket):
        if not ticket or action not in {g.action for g in GUIDES.values()}:
            return False
        if self.live:
            try:
                answer = await asyncio.to_thread(
                    self.request, node, "recover", {"action": action, "ticket": ticket}
                )
                return answer.get("ok") is True
            except (OSError, ValueError):
                return False
        kind, current = self.demo.get(node, (None, None))
        if ticket != current or GUIDES[kind].action != action:
            return False
        del self.demo[node]
        return True
