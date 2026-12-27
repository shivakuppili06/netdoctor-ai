"""Small HTML components, limited to internal node names and numeric measurements."""

from .diagnostics import NODES, PEERS, UNITS, classify

CSS = """
<style>
header[data-testid="stHeader"]{background:transparent;height:0}
.stMainBlockContainer {max-width:1160px;padding:1.8rem 2rem 4rem}
.stApp {background:#f4f7f8}
.stButton button, .stDownloadButton button {border-radius:9px;font-weight:600;min-height:42px}
div[data-testid=stVerticalBlockBorderWrapper]{background:white;border-radius:15px}
[data-testid=stCaptionContainer] p {color:#536978}
.stTabs [data-baseweb=tab] {height:44px}
.stTabs [data-baseweb=tab-list] {gap:28px}
.stTabs [data-baseweb=tab-panel] {padding-top:16px}
.nd, .nd * {box-sizing:border-box;font-family:Inter,"Segoe UI",sans-serif}
.nd {color:#162d39}
.nd .row {display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.nd .logo {display:flex;align-items:center;gap:11px;letter-spacing:-.9px;font-size:24px;font-weight:740}
.nd .logo b {color:#007868;font-weight:650}
.nd .service {color:#526978;font-size:13px;font-weight:520}
.nd .eyebrow {font-weight:680;letter-spacing:1.4px;text-transform:uppercase;font-size:11px;color:#536d7b}
.nd .pill {background:#e0f5ec;color:#086850;border:1px solid #c3ebda;border-radius:30px;font-size:12px;font-weight:600;padding:4px 10px}
.nd .warn {background:#fff0d9;color:#8a4c08;border-color:#f4ddba}
.nd .deck {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:12px 0 4px}
.nd .tile {padding:18px 20px 16px;border:1px solid #dce5e9;background:#fff;border-radius:15px;box-shadow:0 3px 5px #19314404}
.nd .title {font-size:18px;font-weight:670;letter-spacing:-.5px}
.nd .readings {display:grid;grid-template-columns:repeat(3,1fr);margin:15px 0 13px}
.nd .value {font-size:19px;font-weight:620;letter-spacing:-.65px;font-variant-numeric:tabular-nums}
.nd .muted {font-size:12px;color:#536978}
.nd .line {border-top:1px solid #e7edf0;padding-top:11px;font-size:13px;color:#476170}
.nd .line b {color:#203846}
.nd .banner {padding:19px 23px;background:#123542;border-radius:14px;color:#f8ffff}
.nd .banner .eyebrow {color:#91e0cb}
.nd .banner .headline {font-size:25px;letter-spacing:-.7px;font-weight:630;margin-top:3px}
.nd .banner .desc {color:#d1e2e7;font-size:14px;margin-top:5px}
.nd .banner .route {font-size:13px;color:#d1e2e7}
.nd .banner .big {font-size:26px;font-weight:650;letter-spacing:-.8px}
@media(max-width:800px){.nd .deck{grid-template-columns:1fr}.stMainBlockContainer{padding:1.1rem}.nd .tile{padding:12px 15px}.nd .readings{margin:6px 0}.nd .banner .big{font-size:21px}}
</style>
"""


def header(live, model):
    label = "Docker lab" if live else "Sample replay"
    engine = "Ollama enabled" if model else "Local rules + runbooks"
    return f"""<div class="nd"><div class="row">
    <div class="logo"><svg width="38" height="38" viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#08665b"/><path d="M6 21h7l4-10 6 18 4-11 2 3h5" stroke="#c9ffe6" fill="none" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
    <span>NetDoctor <b>AI</b></span></div><div class="service">{label} &nbsp; / &nbsp; {engine}</div></div></div>"""


def value(m, k):
    if k == "dns":
        return {True: "OK", False: "Failed"}.get(m.get("dns"), "—")
    return "—" if m.get(k) is None else f"{m[k]:g}{UNITS[k]}"


def cards(fleet, stamp):
    tiles = ""
    count = 0
    for node in NODES:
        m = fleet[node]
        kind = classify(m)
        healthy = kind == "healthy"
        count += int(healthy)
        badge = "Healthy" if healthy else ("No data" if kind == "unknown" else "Check")
        stats = "".join(
            f'<div><div class="muted">{label}</div><div class="value">{value(m,k)}</div></div>'
            for k, label in (("cpu", "CPU"), ("memory", "Memory"), ("disk", "Disk"))
        )
        tiles += f"""<div class="tile">
        <div class="row"><span class="title">{node}</span><span class="pill {'' if healthy else 'warn'}">● &nbsp;{badge}</span></div>
        <div class="muted">Peer &nbsp;→&nbsp; {PEERS[node]}</div><div class="readings">{stats}</div>
        <div class="line row"><span>Latency &nbsp;<b>{value(m,'latency')}</b></span>
        <span>Loss &nbsp;<b>{value(m,'loss')}</b></span></div></div>"""
    return f"""<div class="nd"><div class="row"><span class="eyebrow">Service health &nbsp; / &nbsp; {count} of 3 healthy</span>
    <span class="muted">Snapshot &nbsp; {stamp} UTC</span></div><div class="deck">{tiles}</div></div>"""
