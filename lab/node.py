"""Bounded exercises for disposable Docker nodes. Only the monitor has the write key."""

import hmac
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PEER = os.environ["PEER"]
CG = Path("/sys/fs/cgroup")
SCRATCH = Path("/scratch/netdoctor.tmp")
LOCK = threading.RLock()
ACTIVE = {}
ACTIONS = {
    "cpu": "stop_cpu",
    "memory": "release_ram",
    "disk": "release_disk",
    "dns": "restore_dns",
    "latency": "remove_delay",
    "loss": "remove_loss",
}


EXERCISES = {
    "near_cpu": ("near_cpu",),
    "near_disk": ("near_disk",),
    "near_delay": ("near_delay",),
    "cpu_disk": ("cpu", "disk"),
    "cpu_delay": ("cpu", "latency"),
    "disk_delay": ("disk", "latency"),
}


def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT, timeout=4)


def reset():
    if ACTIVE.get("dev"):
        run("tc", "qdisc", "del", "dev", ACTIVE["dev"], "root")
    if (worker := ACTIVE.get("worker")) and worker.poll() is None:
        os.killpg(worker.pid, signal.SIGTERM)
        try:
            worker.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(worker.pid, signal.SIGKILL)
            worker.wait()
    SCRATCH.unlink(missing_ok=True)
    ACTIVE.clear()


def expire(ticket):
    with LOCK:
        if ticket == ACTIVE.get("ticket"):
            reset()


def inject(kind):
    if (kind not in ACTIONS and kind not in EXERCISES) or ACTIVE:
        raise ValueError("Choose an idle node and a valid exercise.")
    ticket = secrets.token_hex(12)
    ACTIVE.update(kind=kind, ticket=ticket)
    try:
        parts = EXERCISES.get(kind, (kind,))
        if any(k in parts for k in ("cpu", "memory", "near_cpu")):
            opts = (
                ["--cpu", "1"]
                if "memory" not in parts
                else ["--vm", "1", "--vm-bytes", "185M", "--vm-keep", "--vm-hang", "120"]
            )
            if "near_cpu" in parts:
                opts.extend(["--cpu-load", "74", "--cpu-load-slice", "10"])
            ACTIVE["worker"] = subprocess.Popen(
                ["stress-ng", *opts, "--timeout", "120s"], cwd="/tmp", start_new_session=True
            )
            if "memory" in parts:
                # Wait for the 185 MiB allocation to be populated. A fixed sleep can
                # catch the page-touch CPU spike instead of the steady working set.
                deadline = time.monotonic() + 4
                while int((CG / "memory.current").read_text()) < 185 * 1024**2:
                    if time.monotonic() >= deadline or ACTIVE["worker"].poll() is not None:
                        raise ValueError("Test allocation did not reach its requested size")
                    time.sleep(0.05)
        if "disk" in parts or "near_disk" in parts:
            with SCRATCH.open("wb") as f:
                for _ in range(27 if "near_disk" in parts else 30):
                    f.write(bytes(1024 * 1024))
        if any(k in parts for k in ("latency", "loss", "near_delay")):
            ip = socket.gethostbyname(PEER)
            route = json.loads(run("ip", "-j", "route", "get", ip))[0]
            dev = route["dev"]
            opts = ["delay", "160ms", "20ms"] if "latency" in parts else ["loss", "35%"]
            if "near_delay" in parts:
                opts = ["delay", "85ms"]
            run("tc", "qdisc", "add", "dev", dev, "root", "netem", *opts)
            ACTIVE["dev"] = dev
        # For DNS the probe actually resolves a missing name on the lab network.
        timer = threading.Timer(120, expire, args=(ticket,))
        timer.daemon = True
        timer.start()
        return {"ticket": ticket}
    except Exception:
        reset()
        raise


def usage():
    return int(dict(line.split() for line in (CG / "cpu.stat").read_text().splitlines())["usage_usec"])


def snapshot():
    with LOCK:
        ticket = ACTIVE.get("ticket", "")
        name = "missing-netdoctor.invalid" if ACTIVE.get("kind") == "dns" else PEER
    start, cpu0 = time.monotonic(), usage()
    try:
        ip = socket.gethostbyname(name)
    except socket.gaierror:
        ip = None
    dns_ms = round((time.monotonic() - start) * 1000, 1)
    latency = loss = jitter = tcp = None
    if ip:
        ping = subprocess.run(
            ["ping", "-n", "-q", "-c", "20", "-i", "0.05", "-W", "1", ip],
            capture_output=True,
            text=True,
            timeout=4,
        )
        match = re.search(r"([\d.]+)% packet loss", ping.stdout)
        if match:
            loss = float(match[1])
        times = re.search(r"= [\d.]+/([\d.]+)/[\d.]+/([\d.]+) ms", ping.stdout)
        if times:
            latency, jitter = [round(float(x), 2) for x in times.groups()]
        now = time.monotonic()
        try:
            with socket.create_connection((ip, 8090), timeout=0.6):
                tcp = round((time.monotonic() - now) * 1000, 2)
        except OSError:
            pass
    else:
        time.sleep(0.45)
    # Each node is limited to one CPU. /proc/stat alone would describe the VM.
    cpu = min(100, (usage() - cpu0) / (time.monotonic() - start) / 10000)
    ram = 100 * int((CG / "memory.current").read_text()) / int((CG / "memory.max").read_text())
    disk = shutil.disk_usage("/scratch")
    tasks = []
    for p in Path("/proc").glob("[0-9]*/stat"):
        try:
            stat = p.read_text()
            fields = stat.rsplit(")", 1)[1].split()
            tasks.append((int(fields[11]) + int(fields[12]), stat.split("(", 1)[1].rsplit(")", 1)[0]))
        except (OSError, IndexError):
            pass
    sockets = len(Path("/proc/net/tcp").read_text().splitlines()) - 1
    return dict(
        cpu=round(cpu, 1),
        memory=round(ram, 1),
        disk=round(100 * disk.used / disk.total, 1),
        dns=bool(ip),
        dns_ms=dns_ms,
        latency=latency,
        loss=loss,
        jitter=jitter,
        tcp=tcp,
        sockets=sockets,
        top=[name for _, name in sorted(tasks, reverse=True)[:3]],
        ticket=ticket,
    )


class Probe(BaseHTTPRequestHandler):
    def reply(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/metrics":
            self.reply(200, snapshot())
        else:
            self.reply(404, {})

    def do_POST(self):
        key = Path("/key/secret")
        if not key.exists() or not hmac.compare_digest(
            self.headers.get("X-Lab-Key", ""), key.read_text()
        ):
            return self.reply(403, {})
        try:
            data = json.loads(self.rfile.read(min(512, int(self.headers["Content-Length"]))))
            with LOCK:
                if self.path == "/inject":
                    return self.reply(200, inject(data["kind"]))
                if (
                    self.path == "/cleanup"
                    and ACTIVE.get("kind") in EXERCISES
                    and data["ticket"] == ACTIVE["ticket"]
                ):
                    reset()
                    return self.reply(200, {"ok": True})
                if (
                    self.path == "/recover"
                    and ACTIVE
                    and data["ticket"] == ACTIVE["ticket"]
                    and ACTIVE["kind"] in ACTIONS
                    and data["action"] == ACTIONS[ACTIVE["kind"]]
                ):
                    reset()
                    return self.reply(200, {"ok": True})
                return self.reply(409, {"error": "Expired or mismatched exercise"})
        except (KeyError, ValueError, subprocess.SubprocessError, OSError) as exc:
            print("Lab error", exc, getattr(exc, "output", ""))
            self.reply(409, {"error": "Lab action unavailable"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8090), Probe).serve_forever()
