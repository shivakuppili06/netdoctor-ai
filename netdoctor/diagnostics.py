"""Diagnostic policy, runbooks and offline sample data. No label is passed to the policy."""

from dataclasses import dataclass
import math

NODES = ("app-node", "cache-node", "db-node")
PEERS = dict(zip(NODES, NODES[1:] + NODES[:1]))
UNITS = {
    "cpu": "%",
    "memory": "%",
    "disk": "%",
    "latency": " ms",
    "loss": "%",
    "jitter": " ms",
    "tcp": " ms",
    "dns_ms": " ms",
}


@dataclass(frozen=True)
class Guide:
    title: str
    action: str
    fix: str
    text: str


GUIDES = {
    "cpu": Guide(
        "CPU saturation",
        "stop_cpu",
        "Stop the CPU exercise",
        "Check whether one worker consumes the CPU quota. Compare worker time with incoming traffic before scaling. Recheck utilization below 80%.",
    ),
    "memory": Guide(
        "Memory pressure",
        "release_ram",
        "Release the test allocation",
        "Compare the memory working set to the container limit. Inspect allocations and cache growth. Check that usage falls below 70% without a restart.",
    ),
    "disk": Guide(
        "Scratch disk full",
        "release_disk",
        "Remove the lab's scratch file",
        "Check free space on the affected mount. Identify the owner of large files before removing anything. Verify that utilization drops below 85%.",
    ),
    "latency": Guide(
        "High network latency",
        "remove_delay",
        "Remove the test delay",
        "Compare peer round-trip time with TCP connection time. Check queueing and jitter on the path. Recheck latency below 90 ms.",
    ),
    "loss": Guide(
        "Packet loss",
        "remove_loss",
        "Remove simulated packet loss",
        "Repeat the ICMP sample and compare it with the TCP connection result. Check interface drops and congestion. Verify loss below 5%.",
    ),
    "dns": Guide(
        "DNS lookup failed",
        "restore_dns",
        "Restore the lab service name",
        "Verify the service name and network alias before changing resolver settings. Retry name resolution and a TCP connection to the peer.",
    ),
}
LIMITS = {"loss": 5, "latency": 90, "disk": 85, "memory": 70, "cpu": 80}
EXTRA = {
    "healthy": "All checks passed",
    "unknown": "Insufficient evidence",
    "tcp": "TCP connection failed",
    "multiple": "Multiple signals need review",
}


def title(kind):
    return GUIDES[kind].title if kind in GUIDES else EXTRA[kind]


def classify(m):
    if m.get("dns") is False:
        return "dns"
    if m.get("dns") is not True:
        return "unknown"
    hits = []
    for key, limit in LIMITS.items():
        value = m.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            if key == "latency" and value is None and "loss" in hits:
                continue
            return "unknown"
        if key != "latency" and value > 100:
            return "unknown"
        if value >= limit:
            hits.append(key)
    if len(hits) > 1:
        return "multiple"
    if hits:
        return hits[0]
    if "tcp" not in m:
        return "unknown"
    tcp = m["tcp"]
    if tcp is None:
        return "tcp"
    if type(tcp) not in (int, float) or not math.isfinite(tcp) or tcp < 0:
        return "unknown"
    return "healthy"


def evidence(kind, m, node):
    if kind in LIMITS:
        return f"{node} recorded {m[kind]:g}{UNITS[kind]} for {kind}. The alert threshold is {LIMITS[kind]}{UNITS[kind]}."
    return {
        "dns": f"{node} could not resolve the configured peer. No latency or loss estimate is available.",
        "unknown": "The probe returned incomplete data. Check the collector before making changes.",
        "multiple": "Several readings exceed their thresholds. Repeat the checks to isolate the cause.",
        "tcp": "DNS and ICMP succeeded, but the TCP service did not accept a connection.",
        "healthy": "Resource use, name resolution, packet delivery and TCP connectivity passed the checks.",
    }[kind]


def replay(node, kind="healthy"):
    i = NODES.index(node)
    sample = dict(
        cpu=[27, 14, 32][i],
        memory=[46, 38, 57][i],
        disk=[23, 12, 41][i],
        dns=True,
        dns_ms=0.8,
        latency=[4, 3, 6][i],
        jitter=0.7,
        loss=0,
        tcp=3,
        sockets=8,
        top=["python"],
        ticket="",
    )
    if kind == "dns":
        sample.update(dns=False, latency=None, loss=None, jitter=None, tcp=None)
    elif kind == "latency":
        sample.update(latency=168, tcp=172, jitter=16)
    elif kind in GUIDES:
        sample[kind] = {"cpu": 96, "memory": 88, "disk": 94, "loss": 35}[kind]
    return sample
