from streamlit.testing.v1 import AppTest


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def test_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("NETDOCTOR_LAB", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    app = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not app.exception
    click(app, "Run diagnosis")
    assert app.session_state["result"]["status"] == "pending"
    click(app, "Approve & verify")
    assert app.session_state["result"]["status"] == "verified"
    click(app, "Run diagnosis")
    repeat = app.session_state["result"]
    assert repeat["status"] == "pending"
    assert {r["id"] for r in repeat["sources"]} == {"guide-latency", "incident-1"}, repeat
    click(app, "Decline")
    assert app.session_state["result"]["status"] == "declined"
    click(app, "Diagnose")
    click(app, "Approve & verify")
    assert len(app.success) == 1
