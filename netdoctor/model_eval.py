"""Run real Ollama on fixed Docker snapshots, retaining every reply before policy filtering."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.request import urlopen

from .knowledge import Knowledge, generate, INSTRUCTIONS, QUESTION, METRICS, GENERATION_OPTIONS, SCHEMA
from .diagnostics import GUIDES, LIMITS
from .compare import validate_inputs, ORIGINAL_METRICS

PARAPHRASES = {
    "cpu": "Which process is using all the processor time?",
    "memory": "The container is almost out of RAM.",
    "disk": "The volume has almost no free space for new files.",
    "latency": "Connections take too long even when every ping returns.",
    "loss": "Several ping requests got no reply.",
    "dns": "Can't translate the host name to an IP address.",
}


def run(source, output, frozen=None):
    model = os.environ["OLLAMA_MODEL"]
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    with urlopen(host + "/api/tags", timeout=10) as resp:
        info = next(m for m in json.load(resp)["models"] if m["name"] == model)
    with urlopen(host + "/api/version", timeout=10) as resp:
        version = json.load(resp)["version"]
    rows = json.loads(source.read_text(encoding="utf-8-sig"))["cases"]
    if not rows or any(row.get("expected") not in GUIDES for row in rows):
        raise ValueError("Choose single-fault snapshots, e.g. benchmarks/docker.json.")
    if output.resolve() == source.resolve() or (frozen and output.resolve() == frozen.resolve()):
        raise ValueError("Use separate paths for snapshots and replies.")
    os.environ.setdefault("OLLAMA_TIMEOUT", "300")
    out = {
        "model": model,
        "digest": info["digest"],
        "quantization": info["details"]["quantization_level"],
        "ollama": version,
        "source": source.name,
        "utc": datetime.now(timezone.utc).isoformat(),
        "temperature": GENERATION_OPTIONS["temperature"],
        "seed": GENERATION_OPTIONS["seed"],
        "generation_options": GENERATION_OPTIONS,
        "thresholds": LIMITS,
        "schema": SCHEMA,
        "question": QUESTION,
        "instructions": INSTRUCTIONS,
        "embeddings": "all-MiniLM-L6-v2 (ONNX)",
        "retrieval": [],
        "cases": [],
    }
    if frozen:
        baseline = json.loads(frozen.read_text(encoding="utf-8-sig"))
        out["frozen_from"] = frozen.name
        # Hold both document text and order fixed. Never send the baseline answers.
        out["documents"] = baseline["documents"]
        validate_inputs(rows, baseline, out, pending=True)
        if METRICS != ORIGINAL_METRICS:
            raise ValueError("Telemetry fields or order changed.")
        if output.exists():
            raise FileExistsError("Choose a new output file for each frozen run.")
    else:
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            kb = Knowledge(Path(tmp))
            for kind, q in PARAPHRASES.items():
                ranks = [doc["id"] for doc in kb.guides(q, 6)]
                out["retrieval"].append({"question": q, "expected": "guide-" + kind, "ranked": ranks})
            out["documents"] = kb.guides(QUESTION, len(GUIDES))
    output.parent.mkdir(parents=True, exist_ok=True)
    for i, row in enumerate(rows, 1):
        sample = {k: row["measurements"].get(k) for k in METRICS}
        begin = perf_counter()
        reply = generate({"before": sample}, QUESTION, out["documents"])
        result = {
            "id": i,
            "node": row["node"],
            "measurements": sample,
            "expected": row["expected"],
            "reply": reply,
            "seconds": round(perf_counter() - begin, 3),
        }
        out["cases"].append(result)
        if i == 1 and reply:
            try:
                with urlopen(host + "/api/ps", timeout=5) as resp:
                    loaded = next(
                        (m for m in json.load(resp)["models"] if m["digest"] == info["digest"]), {}
                    )
                out["allocation_bytes"] = {key: loaded.get(key) for key in ("size", "size_vram")}
            except (OSError, KeyError, ValueError):
                out["allocation_bytes"] = None
        output.write_text(json.dumps(out, indent=2), encoding="utf8")
        print(i, row["expected"], reply, result["seconds"], flush=True)
    if any(not row["reply"] for row in out["cases"]):
        raise SystemExit("At least one reply missing. Count it as a failure.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("benchmarks/docker.json"))
    parser.add_argument("--output", type=Path, default=Path("data/model-evaluation.json"))
    parser.add_argument("--frozen", type=Path, help="Reuse the original 18 inputs and ranked guides.")
    args = parser.parse_args()
    run(args.source, args.output, args.frozen)
