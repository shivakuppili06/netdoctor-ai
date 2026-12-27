"""Recalculate single-fault model metrics using a review bound to the exact evidence."""

import argparse
import json
from pathlib import Path
from statistics import median


def evidence(raw):
    # Runtime and token count may vary across runs with identical answers.
    return {
        "model": raw["digest"],
        "documents": raw["documents"],
        "cases": [
            {k: row[k] for k in ("id", "measurements", "expected", "reply")} for row in raw["cases"]
        ],
    }


def template(raw):
    return {
        "evidence": evidence(raw),
        "review": [
            {"id": row["id"], "faithful": None, "supported_ids": [], "note": ""} for row in raw["cases"]
        ],
    }


def score(raw, review):
    if evidence(raw) != review["evidence"]:
        raise ValueError("The evidence changed. Review the new run before scoring it.")
    cases = raw["cases"]
    rows = review["review"]
    ids = {r["id"]: r for r in rows}
    if (
        not cases
        or len(ids) != len(cases)
        or len(ids) != len(rows)
        or set(ids) != {r["id"] for r in cases}
    ):
        raise ValueError("Each case requires exactly one review.")
    docs = {ref["id"] for ref in raw["documents"]}
    responses = matched = faithful = citations = valid = relevant = supported = covered = 0
    for row in cases:
        grade = ids[row["id"]]
        if type(grade["faithful"]) is not bool or not grade["note"].strip():
            raise ValueError("Record a decision and reason for each case.")
        reply = row["reply"] or {}
        expected = "guide-" + row["expected"]
        cited = reply.get("citations", [])
        checked = set(grade["supported_ids"])
        if not checked <= (set(cited) & docs & {expected}):
            raise ValueError("Supported IDs must be supplied, cited and relevant.")
        correct = row["expected"] == reply.get("issue")
        if grade["faithful"] and not correct:
            raise ValueError("A missing or incorrect diagnosis fails strict faithfulness.")
        responses += bool(reply)
        matched += correct
        faithful += grade["faithful"]
        citations += len(cited)
        valid += sum(c in docs for c in cited)
        relevant += sum(c in docs and c == expected for c in cited)
        supported += sum(c in checked for c in cited)
        covered += bool(cited) and all(c in checked for c in cited)
    queries = raw["retrieval"]
    return dict(
        cases=len(cases),
        replies=responses,
        correct_labels=matched,
        faithful=faithful,
        citations=citations,
        valid_ids=valid,
        relevant_ids=relevant,
        supported_citations=supported,
        cases_fully_cited=covered,
        retrieval_questions=len(queries),
        retrieval_top1=sum(q["ranked"][:1] == [q["expected"]] for q in queries),
        median_seconds=round(median(r["seconds"] for r in cases), 3),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, default=Path("benchmarks/qwen.json"))
    p.add_argument("--review", type=Path, default=Path("benchmarks/qwen-review.json"))
    p.add_argument("--template", type=Path, help="Save an empty rubric for a new run and stop.")
    p.add_argument(
        "--rubric-from", type=Path, help="Copy the grading criteria only, without prior judgments."
    )
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    raw = json.loads(args.raw.read_text(encoding="utf-8-sig"))
    if args.template:
        draft = template(raw)
        if args.rubric_from:
            draft["rubric"] = json.loads(args.rubric_from.read_text(encoding="utf-8-sig"))["rubric"]
        with args.template.open("x", encoding="utf-8") as f:
            json.dump(draft, f, indent=2)
        return
    result = score(raw, json.loads(args.review.read_text(encoding="utf-8-sig")))
    value = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(value + "\n", encoding="utf-8")
    print(value)


if __name__ == "__main__":
    main()
