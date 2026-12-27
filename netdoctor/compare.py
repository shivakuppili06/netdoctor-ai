"""Pair two independently graded Ollama runs on the original 18 Linux snapshots."""

import argparse
import json
from pathlib import Path

from .diagnostics import GUIDES, NODES
from .score import score

# Recovered from the 1.5B request builder. The first run stored temperature,
# seed, question and system instructions, but did not archive the entire request.
ORIGINAL_LIMITS = {"loss": 5, "latency": 90, "disk": 85, "memory": 70, "cpu": 80}
ORIGINAL_OPTIONS = {"temperature": 0, "seed": 42, "num_predict": 200, "num_ctx": 3072, "num_thread": 4}
ORIGINAL_METRICS = ("cpu", "memory", "disk", "latency", "loss", "tcp", "dns")


def validate_inputs(rows, base, candidate, pending=False):
    pairs = [(node, kind) for node in NODES for kind in GUIDES]
    if len(rows) != 18 or [(row["node"], row["expected"]) for row in rows] != pairs:
        raise ValueError("Expected the original 18 single faults in order.")
    # Allow a second run of the baseline on the same hardware as the new model.
    if not pending and candidate["digest"] == base["digest"]:
        raise ValueError("Use different model weights for a comparison.")
    for key in ("instructions", "question", "documents", "temperature", "seed", "source"):
        if json.dumps(base[key]) != json.dumps(candidate[key]):
            raise ValueError(f"Inputs differ in {key}.")
    if {d["id"] for d in base["documents"]} != {"guide-" + k for k in GUIDES} or len(
        base["documents"]
    ) != 6:
        raise ValueError("All six original guides are required.")
    if (
        json.dumps(candidate["thresholds"]) != json.dumps(ORIGINAL_LIMITS)
        or candidate["generation_options"] != ORIGINAL_OPTIONS
    ):
        raise ValueError("Thresholds or inference options changed.")
    if (candidate["temperature"], candidate["seed"]) != (0, 42):
        raise ValueError("Expected temperature 0 and seed 42.")
    for key in ("schema", "generation_options", "thresholds"):
        if key in base and json.dumps(base[key]) != json.dumps(candidate.get(key)):
            raise ValueError(f"Inputs differ in {key}.")
    for run in [base] if pending else [base, candidate]:
        if len(run["cases"]) != len(rows):
            raise ValueError("Incomplete run. Retain every case, including missing answers.")
        for i, (source, case) in enumerate(zip(rows, run["cases"]), 1):
            if (case["id"], case["node"], case["expected"]) != (i, source["node"], source["expected"]):
                raise ValueError(f"Case identity changed at {i}.")
            original = {k: source["measurements"][k] for k in ORIGINAL_METRICS}
            if json.dumps(original) != json.dumps(case["measurements"]):
                raise ValueError(f"Measurements changed at {i}.")
            if case["reply"] and case["reply"]["model"] != run["model"]:
                raise ValueError(f"Wrong model returned at {i}.")


def compare(rows, base, a_review, candidate, b_review):
    validate_inputs(rows, base, candidate)
    if not a_review.get("rubric") or a_review["rubric"] != b_review.get("rubric"):
        raise ValueError("Use the same rubric for both reviews.")
    results = [score(base, a_review), score(candidate, b_review)]
    paired = []
    grades = [{r["id"]: r for r in review["review"]} for review in (a_review, b_review)]
    for a, b in zip(base["cases"], candidate["cases"]):
        idx = a["id"]
        paired.append(
            dict(
                id=idx,
                expected=a["expected"],
                node=a["node"],
                correct=[(r["reply"] or {}).get("issue") == r["expected"] for r in (a, b)],
                faithful=[g[idx]["faithful"] for g in grades],
                supported=[bool(g[idx]["supported_ids"]) for g in grades],
            )
        )
    delta = {}
    for key in ("correct", "faithful", "supported"):
        wins = [r["id"] for r in paired if r[key] == [False, True]]
        losses = [r["id"] for r in paired if r[key] == [True, False]]
        delta[key] = dict(
            gained=wins,
            lost=losses,
            unchanged=18 - len(wins) - len(losses),
            percentage_point_change=round(100 * (len(wins) - len(losses)) / 18, 1),
        )
    return {
        "models": [base["model"], candidate["model"]],
        "inputs": "Original 18 cases in order, identical seven readings, six ordered runbooks and prompt.",
        "settings_source": "Both run records"
        if "schema" in base
        else "Baseline thresholds, schema and token options from original request builder",
        "rubric": a_review["rubric"],
        "scores": results,
        "paired_change": delta,
        "cases": paired,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("benchmarks"))
    parser.add_argument("--baseline", default="qwen", help="Stem of the reference model run")
    parser.add_argument(
        "--candidate", default="qwen7b", help="Stem of the model run and its -review.json file"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    def read(stem):
        return json.loads((args.folder / (stem + ".json")).read_text(encoding="utf-8-sig"))

    result = compare(
        read("docker")["cases"],
        read(args.baseline),
        read(args.baseline + "-review"),
        read(args.candidate),
        read(args.candidate + "-review"),
    )
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(
        json.dumps(
            {k: v for k, v in result.items() if k in {"models", "scores", "paired_change"}}, indent=2
        )
    )


if __name__ == "__main__":
    main()
