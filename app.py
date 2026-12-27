"""NetDoctor AI dashboard. Run locally with Streamlit, or start the Compose lab."""

import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
from time import monotonic

import streamlit as st

from netdoctor.diagnostics import GUIDES, NODES, title
from netdoctor.knowledge import Knowledge
from netdoctor.lab import Lab
from netdoctor.reports import sanitized, upload
from netdoctor.store import SUMMARY, Store
from netdoctor.ui import CSS, cards, header, value
from netdoctor.workflow import Workflow

st.set_page_config(page_title="NetDoctor AI · Service health", page_icon="🩺", layout="wide")
ss = st.session_state
live = os.getenv("NETDOCTOR_LAB") == "1"
model = bool(os.getenv("OLLAMA_MODEL"))
bucket = os.getenv("REPORT_BUCKET")
mode = "docker" if live else "replay"
st.markdown(CSS, unsafe_allow_html=True)
st.markdown(header(live, model), unsafe_allow_html=True)


@st.cache_resource
def resources(directory):
    db = Store(directory)
    return db, Knowledge(db.directory)


def refresh():
    ss.fleet = asyncio.run(ss.lab.fleet())
    ss.stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
    ss.sampled = monotonic()


@st.fragment(run_every="15s" if live else None)
def service_cards():
    if live and monotonic() - ss.sampled >= 12:
        old_tickets = [m.get("ticket") for m in ss.fleet.values()]
        refresh()
        if old_tickets != [m.get("ticket") for m in ss.fleet.values()]:
            st.rerun()
    st.markdown(cards(ss.fleet, ss.stamp), unsafe_allow_html=True)


def commit(result):
    ss.result = result
    ss.pop("download_url", None)
    ss.pop("conversation", None)
    refresh()
    st.rerun()


if "lab" not in ss:
    ss.lab = Lab(live)
if "fleet" not in ss:
    with st.spinner("Checking three services…"):
        refresh()
db, kb = resources(Path(os.getenv("DATA_DIR", "data")) / mode)
if "result" not in ss and db.waiting():
    restored = Workflow(ss.lab, db, kb)
    state = asyncio.run(restored.restore(ss.fleet))
    if state:
        ss.result, ss.flow = state, restored
        if not live:
            refresh()
        st.info(f"Restored pending decision #{state['incident']} from SQLite. No action has run.")
current = ss.get("result")
pending = bool(current and current["status"] == "pending")
overview, history, probes = st.tabs(["Overview", "Incident history", "Probe details"])

with overview:
    service_cards()
    with st.container(border=True):
        st.markdown("#### Diagnose a service")
        active = [n for n in NODES if ss.fleet[n].get("ticket")]
        a, b, c, d = st.columns([1, 1.42, 1, 0.82], vertical_alignment="bottom")
        node = a.selectbox("Service", NODES, disabled=pending)
        choices = (
            ["inspect"] if active else ["latency", "cpu", "memory", "disk", "loss", "dns", "inspect"]
        )
        labels = {
            "inspect": "Inspect only",
            "cpu": "CPU load",
            "memory": "Memory pressure",
            "disk": "Full scratch disk",
            "dns": "Missing DNS name",
            "latency": "Network delay",
            "loss": "Packet loss",
        }
        case = b.selectbox(
            "Lab scenario" if live else "Sample scenario",
            choices,
            format_func=labels.get,
            disabled=pending,
        )
        run = c.button(
            "Diagnose" if case == "inspect" else "Run diagnosis",
            type="primary",
            disabled=pending,
            width="stretch",
        )
        if d.button("Refresh", width="stretch"):
            refresh()
            st.rerun()
        if live:
            st.caption(
                "Cards refresh every 15 seconds. Exercises expire after two minutes. Inspect only leaves the service unchanged."
            )
        else:
            st.caption(
                "Replay uses sample readings. Start the Docker lab to measure real Linux containers."
            )
        if active and not pending:
            st.info(
                f"An exercise is active on {', '.join(active)}. Inspect that service to review a fix."
            )
        if run:
            with st.spinner("Reading probes and matching runbooks…"):
                try:
                    if case != "inspect":
                        asyncio.run(ss.lab.inject(node, case))
                    ss.flow = Workflow(ss.lab, db, kb)
                    commit(asyncio.run(ss.flow.start(node)))
                except (OSError, ValueError, RuntimeError):
                    refresh()
                    st.error(
                        "Could not run this exercise. Refresh the snapshot and inspect the active service."
                    )
    if not current:
        st.markdown(
            """<div class="nd"><div class="banner"><div class="eyebrow">First walkthrough</div>
        <div class="headline">Why is the app slow?</div>
        <div class="desc">Run the network delay scenario. Compare latency with CPU use, review the proposed fix and check the result.</div></div></div>""",
            unsafe_allow_html=True,
        )
    else:
        s = current
        kind, status = s["kind"], s["status"]
        headings = {
            "verified": "Recovery verified",
            "pending": "Awaiting approval",
            "unverified": "Recovery unconfirmed",
            "declined": "Fix declined",
            "healthy": "No action needed",
            "review": "Manual review",
        }
        before = s["before"]
        reading = value(before, kind) if kind in GUIDES else ""
        if "after" in s and reading:
            reading += " → " + value(s["after"], kind)
        st.markdown(
            f"""<div class="nd"><div class="banner"><div class="row"><div>
        <div class="eyebrow">{s['node']} &nbsp; / &nbsp; {headings[status]}</div>
        <div class="headline">{title(kind)}</div></div><div class="big">{reading}</div></div>
        <div class="desc">{s['explanation']}</div></div></div>""",
            unsafe_allow_html=True,
        )
        if pending:
            with st.container(border=True):
                action, accept, reject = st.columns([2.25, 1.2, 0.8], vertical_alignment="center")
                action.markdown(
                    f"**{GUIDES[kind].fix}**  \nOnly the current exercise on `{s['node']}` will change."
                )
                yes = accept.button("Approve & verify", type="primary", width="stretch")
                no = reject.button("Decline", width="stretch")
                if yes or no:
                    with st.spinner("Checking recovery…" if yes else "Recording your decision…"):
                        try:
                            commit(asyncio.run(ss.flow.decide(yes)))
                        except ValueError:
                            ss.pop("result", None)
                            ss.pop("flow", None)
                            refresh()
                            st.rerun()
        elif status == "verified":
            st.success(
                f"All checks passed on {s['node']}. Incident #{s['incident']} is now available as a reference."
            )
        elif status == "unverified":
            st.warning(
                "The action expired, did not match or a check still failed. Inspect the service again."
            )
        elif status == "declined":
            st.info("No fix was executed. Inspect the service again to reconsider.")
        st.caption(
            f"Diagnosis in {s['seconds']:.2f} s  ·  {s['calls']} MCP calls  ·  {len(s['sources'])} references  ·  {mode.capitalize()} measurements"
        )
        generated = s.get("generation")
        if s.get("needs_review"):
            st.warning(
                "Manual review required. The model was unavailable or failed the label, reading or citation checks. No fix is enabled."
            )
        elif generated and generated["issue"] == kind:
            st.markdown("**Model assessment · verify against the measurements**")
            st.text(generated["answer"])
            st.caption(generated["model"] + " · " + ", ".join(generated["citations"]))
        elif model:
            st.caption("No matching model response. Showing the measured evidence and local references.")
        with st.expander("Runbook and prior fixes", expanded=bool(s["sources"])):
            for source in s["sources"]:
                st.markdown(f"**{source['id']}** &nbsp; {source['text']}")
            if not s["sources"]:
                st.caption("No matching runbook or verified case.")
            with st.form("ask", clear_on_submit=True):
                message = st.text_input(
                    "Ask about this incident" if model else "Search local references",
                    placeholder="What should I check next?",
                    max_chars=500,
                )
                if st.form_submit_button("Ask" if model else "Search") and message.strip():
                    ss.conversation = ss.flow.ask(s, message)
            if "conversation" in ss:
                text, refs, ai = ss.conversation
                st.text(text)
                st.caption(
                    ("Model · " if ai else "Local references · ") + ", ".join(r["id"] for r in refs)
                )
        with st.expander("Download or export report"):
            raw = sanitized(s, live)
            st.download_button("Download JSON", raw, f"netdoctor-{mode}.json", "application/json")
            if bucket:
                allow = st.checkbox(
                    "I approve uploading the report shown below to the configured S3 bucket.",
                    key=f"allow-{s['started']}-{status}",
                )
                if st.button("Upload to S3", disabled=not allow):
                    import boto3
                    from botocore.exceptions import BotoCoreError, ClientError

                    try:
                        ss.download_url = upload(boto3.client("s3"), bucket, s, live)
                    except (BotoCoreError, ClientError):
                        st.error("S3 export failed. Check your region, credentials and bucket policy.")
                if ss.get("download_url"):
                    st.link_button("Download from S3 · 5 minutes", ss.download_url)
            else:
                st.caption(
                    "Cloud export is off. Only the numeric readings, lab identifiers and status below are included."
                )
            st.code(raw.decode(), language="json")

with history:
    st.markdown("#### Recurring issues")
    rows = db.query()
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
        st.markdown("#### Latest investigations")
        st.dataframe(
            db.query("""SELECT i.id, i.created AS utc, s.device, i.issue, i.state, i.action
          FROM incidents i JOIN system_metrics s ON s.id=i.sample ORDER BY i.id DESC LIMIT 25"""),
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("Run a scenario to record your first incident.")
    with st.expander("View the SQL query"):
        st.code(SUMMARY, language="sql")

with probes:
    st.markdown("#### Peer connectivity and processes")
    st.caption(
        "Each node checks one peer. CPU is measured against one core. Disk covers the dedicated scratch mount."
    )
    details = []
    for n, m in ss.fleet.items():
        details.append(
            {
                "Service": n,
                "DNS": value(m, "dns"),
                "Lookup": value(m, "dns_ms"),
                "TCP": value(m, "tcp"),
                "Jitter": value(m, "jitter"),
                "Sockets": m.get("sockets"),
                "Processes by CPU time": ", ".join(m.get("top", [])),
            }
        )
    st.dataframe(details, hide_index=True, width="stretch")
    if st.button("Refresh all probes"):
        refresh()
        st.rerun()
