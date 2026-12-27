"""Offline Streamlit integration audit. Replay saved readings and Ollama replies only."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from netdoctor.diagnostics import replay  # noqa: E402


def run(folder):
    raw = json.loads((ROOT / "benchmarks/qwen.json").read_text(encoding="utf8"))
    rows = []

    def snap(node, kind):
        result = replay(node, kind)
        if kind != "healthy":
            assert node == case["node"] and kind == case["expected"]
            result.update(case["measurements"])
        return result

    def opinion(state, question, sources):
        assert {k: state["before"][k] for k in case["measurements"]} == case["measurements"]
        assert question == raw["question"]
        assert sources == raw["documents"]
        return case["reply"]

    with (
        patch.dict(
            os.environ, NETDOCTOR_LAB="0", DATA_DIR=folder, OLLAMA_MODEL=raw["model"], REPORT_BUCKET=""
        ),
        patch("netdoctor.lab.replay", snap),
        patch("netdoctor.knowledge.generate", opinion),
    ):
        for case in raw["cases"]:
            ui = AppTest.from_file(ROOT / "app.py", default_timeout=90).run()
            assert not ui.exception
            ui.selectbox[0].select(case["node"])
            ui.selectbox[1].select(case["expected"])
            next(b for b in ui.button if b.label == "Run diagnosis").click().run()
            assert not ui.exception
            s = ui.session_state["result"]
            assert s["kind"] == case["expected"] and s["generation"] == case["reply"]
            offered = any(b.label == "Approve & verify" for b in ui.button)
            assert s["status"] in ("pending", "review") and not s.get("executed")
            assert offered == (s["status"] == "pending") == (not s["needs_review"])
            rows.append(dict(id=case["id"], status=s["status"], approval_button=offered))
            if offered:
                next(b for b in ui.button if b.label == "Decline").click().run()
                assert ui.session_state["result"]["status"] == "declined"

    result = {
        "method": "Streamlit AppTest replay of saved Docker readings and Ollama answers. No new inference. Every proposal declined.",
        "cases": rows,
        "review": sum(r["status"] == "review" for r in rows),
        "approval_offered": sum(r["approval_button"] for r in rows),
    }
    out = ROOT / "benchmarks/dashboard-replay.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(result)


if __name__ == "__main__":
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        run(folder)
