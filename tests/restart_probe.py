"""Two-phase live dashboard smoke test. Restart only the monitor between phases."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
from streamlit.testing.v1 import AppTest


def main(phase):
    root = Path(os.environ["DATA_DIR"])
    if os.getenv("NETDOCTOR_LAB") != "1" or not root.name.startswith("restart-test-"):
        raise RuntimeError("Use a dedicated restart-test-* directory in the Docker lab.")
    results = root / "restart.json"
    ui = AppTest.from_file(Path.cwd() / "app.py", default_timeout=80).run()
    assert not ui.exception

    def click(label):
        next(b for b in ui.button if b.label == label).click().run()
        assert not ui.exception

    if phase == "before":
        assert not results.exists()
        click("Run diagnosis")
        state = ui.session_state["result"]
        assert state["status"] == "pending" and state["kind"] == "latency"
        log = {
            "before_utc": datetime.now(timezone.utc).isoformat(),
            "incident": state["incident"],
            "started": state["started"],
            "before_status": state["status"],
            "before_ms": state["before"]["latency"],
        }
    elif phase == "after":
        log = json.loads(results.read_text())
        state = ui.session_state["result"]
        assert state["status"] == "pending" and log["incident"] == state["incident"]
        assert state["started"] == log["started"] and state["before"]["latency"] == log["before_ms"]
        log.update(restored_status=state["status"], restored_same_invocation=True)
        click("Approve & verify")
        final = ui.session_state["result"]
        log.update(
            after_utc=datetime.now(timezone.utc).isoformat(),
            after_status=final["status"],
            after_ms=final["after"]["latency"],
            pending_rows=len(ui.session_state["flow"].db.waiting()),
        )
        assert log["after_status"] == "verified" and not log["pending_rows"]
    else:
        raise ValueError("Choose before or after")
    results.write_text(json.dumps(log, indent=2))
    print(json.dumps(log))


if __name__ == "__main__":
    main(sys.argv[1])
