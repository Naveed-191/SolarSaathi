"""
SolarSaathi AI - Streamlit app (Dashboard, Assistant, Quotations)
Uses the same Foundry agent, tools and session logic as agent.py.

Run (API + ngrok must be running for the Assistant):
    streamlit run app.py
"""

import base64
import json
import math
import os
import tempfile
import urllib.request
from datetime import date, datetime
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from openai.types.responses.response_input_param import FunctionCallOutput, McpApprovalResponse

import agent  # FUNCTIONS, create_session_version, check_server, AGENT_NAME ...
import functions

BASE_DIR = Path(__file__).parent
QUOTATION_DIR = BASE_DIR / "output" / "quotations"
UPLOAD_DIR = BASE_DIR / "uploads"
USER_NAME = os.getenv("APP_USER_NAME", "SolarSaathi User")
CITIES = json.loads((BASE_DIR / "data" / "sun_hours.json").read_text(encoding="utf-8"))
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

st.set_page_config(page_title="SolarSaathi AI", page_icon=":material/solar_power:", layout="wide",
                   initial_sidebar_state="auto")

for key, value in {"page": "Dashboard", "messages": [], "conversation_id": None, "voice_reply": False,
                   "quote_no": None}.items():
    st.session_state.setdefault(key, value)

# =====================================================================
# STYLE
# =====================================================================
HERO = base64.b64encode((BASE_DIR / "assets" / "hero_house.jpg").read_bytes()).decode()

st.markdown("""
<style>
:root { --ink:#0d0d12; --soft:#5b5866; --line:#e9e6f1; --lav:#ece3fd; --violet:#7f47cd; }
.block-container { padding: 2rem 2rem 2.5rem; max-width: 1500px; }
header[data-testid="stHeader"] { background: transparent; }
h1 { font-size: 2.5rem !important; font-weight: 700 !important; letter-spacing: -.02em; padding: 0 !important; }
h1 { margin-bottom:.5rem; }
h1 a, h2 a, h3 a { display:none !important; }

/* sidebar */
section[data-testid="stSidebar"] { background:#fefefe; border-right:1px solid var(--line); }
section[data-testid="stSidebar"] .stButton button { justify-content:flex-start; border:0; background:transparent;
  min-height:52px; padding:0 22px; border-radius:12px; color:var(--ink); }
section[data-testid="stSidebar"] .stButton button > div { justify-content:flex-start; gap:18px; }
section[data-testid="stSidebar"] .stButton button p { padding-left:10px; }
section[data-testid="stSidebar"] .stButton button p { font-size:1.12rem; font-weight:500; }
section[data-testid="stSidebar"] .stButton button:hover { background:#f6f1fe; color:var(--ink); }
section[data-testid="stSidebar"] .stButton button[kind="primary"] { background:var(--lav); }
.brand { display:flex; align-items:center; gap:12px; font-size:1.3rem; font-weight:700; padding:0 6px 22px; white-space:nowrap; }
.st-key-profile { position:fixed; bottom:0; width:236px !important; padding:0 0 22px; background:#fefefe; }
section[data-testid="stSidebar"] [data-testid="stSidebarHeader"] { height:2.2rem; padding-bottom:0; margin-bottom:0; }
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap:.55rem; }
section[data-testid="stSidebar"] .stButton button [data-testid="stIconMaterial"] { font-size:1.55rem; }
.who { display:flex; align-items:center; gap:16px; border-top:1px solid var(--line); padding-top:20px; font-size:1.08rem; font-weight:500; }
.who b { width:50px; height:50px; border-radius:50%; background:var(--lav); display:flex; align-items:center; justify-content:center; }

/* buttons */
.stMain .stButton button, .stMain .stDownloadButton button, .stMain [data-testid="stPopoverButton"], .stMain .stFormSubmitButton button {
  border-radius:13px; min-height:50px; padding:0 22px; border:1px solid #dcd6ea; }
.stMain button p { font-size:1.04rem; font-weight:600; }
.stMain button[kind="primary"], .stMain button[kind="primaryFormSubmit"] { background:var(--violet); border-color:var(--violet); color:#fff; }
.stMain button[kind="primary"]:hover, .stMain button[kind="primaryFormSubmit"]:hover { background:#6b38b3; color:#fff; }
.stMain .st-key-new_quote button { background:var(--ink); border-color:var(--ink); color:#fff; }
.stMain .st-key-new_quote button:hover { background:#34303f; color:#fff; }

/* cards */
.st-key-chart_card, .st-key-ask_card, .st-key-start_bill, .st-key-start_units, .st-key-list_card, .st-key-approval {
  background:#fff; border:1px solid var(--line); border-radius:18px; padding:26px 28px; }
.st-key-hero { position:relative; border-radius:18px; min-height:410px; padding:44px 52px; justify-content:center; overflow:hidden;
  background: linear-gradient(90deg,#eee5fe 0%,#eee5fe 36%,rgba(238,229,254,0) 56%),
              url(data:image/jpeg;base64,%HERO%) right bottom / auto 100% no-repeat, #eee5fe; }
.st-key-hero .stButton button { background:#fff; border-color:#fff; min-height:58px; padding:0 30px; box-shadow:0 1px 4px rgba(60,30,110,.12); }
.hero-k { font-size:2rem; font-weight:500; line-height:1.2; }
.hero-v { font-size:5.4rem; font-weight:700; line-height:1.08; letter-spacing:-.03em; white-space:nowrap; }
.hero-s { font-size:1.5rem; color:var(--soft); margin-bottom:14px; }
.title { font-size:1.65rem; font-weight:700; line-height:1.25; display:flex; align-items:center; gap:14px; }
.sub { font-size:1.15rem; color:var(--soft); margin:0 0 12px; }
.title { margin-bottom:8px; }
.st-key-ask_card [data-testid="stForm"] { border:1.5px solid #e2ddec; border-radius:18px; padding:10px 10px 10px 14px; }
.st-key-ask_card [data-testid="stTextInputRootElement"], .st-key-ask_card [data-baseweb="base-input"],
.st-key-ask_card [data-baseweb="input"] { border:0 !important; background:transparent !important; box-shadow:none !important; }
.st-key-ask_card [data-testid="stHorizontalBlock"] { flex-wrap:nowrap; align-items:center; gap:8px; }
.st-key-ask_card [data-testid="stColumn"]:last-child { flex:0 0 54px; min-width:54px; }
.st-key-ask_card [data-testid="stColumn"]:first-child { flex:1 1 auto; min-width:0; }
.st-key-ask_card .stFormSubmitButton button { width:54px; height:54px; padding:0; }
.st-key-ask_card input { font-size:1.08rem; }
.st-key-ask_card [data-testid="InputInstructions"] { display:none; }

/* quotation facts */
.facts { display:grid; padding:14px 0 22px; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:22px 28px; }
.facts span { display:block; color:var(--soft); font-size:1.02rem; }
.facts b { font-size:1.5rem; font-weight:700; }
.row-n { font-size:1.12rem; font-weight:700; } .row-s { color:var(--soft); font-size:1rem; }
.st-key-list_card [data-testid="stHorizontalBlock"] { border-top:1px solid var(--line); padding-top:14px; }

/* chat */
div[data-testid="stChatMessage"] { background:transparent; padding:8px 0; }
div[data-testid="stChatMessage"] p, div[data-testid="stChatMessage"] li { font-size:1.08rem; }
.chip { display:inline-block; padding:4px 11px; margin:2px 4px 2px 0; border-radius:8px; background:var(--lav); font-size:.95rem; }

@media (min-width: 901px) and (max-width: 1480px) {
  .st-key-hero { min-height:340px; padding:30px 40px; }
  .hero-k { font-size:1.6rem; } .hero-v { font-size:4.4rem; } .hero-s { font-size:1.2rem; }
}
@media (max-width: 900px) {
  .block-container { padding: 3.4rem 1rem 2rem; }
  .st-key-hero { padding:30px 26px 260px; background: url(data:image/jpeg;base64,%HERO%) center bottom / auto 260px no-repeat, #eee5fe; }
  .hero-v { font-size:4rem; }
}
@media (min-width: 901px) { [data-testid="stSidebarCollapseButton"] { display:none; } }
</style>
""".replace("%HERO%", HERO), unsafe_allow_html=True)

STAR = ('<svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="#7f47cd" stroke-width="1.8" '
        'stroke-linejoin="round" aria-hidden="true"><path d="M12 2c1 6 4 9 10 10-6 1-9 4-10 10-1-6-4-9-10-10 6-1 9-4 10-10z"/></svg>')
LOGO = ('<svg width="54" height="34" viewBox="0 0 54 34" fill="#9a63dd" aria-hidden="true">'
        '<path d="M17 1h12q2 0 1 2l-5 11q-1 2-3 2H10q-2 0-1-2l5-11q1-2 3-2zM36 1h15q2 0 1 2l-5 11q-1 2-3 2H29q-2 0-1-2l5-11q1-2 3-2z'
        'M8 19h12q2 0 1 2l-5 10q-1 2-3 2H2q-2 0-1-2l4-10q1-2 3-2zM27 19h14q2 0 1 2l-5 10q-1 2-3 2H20q-2 0-1-2l5-10q1-2 3-2z"/></svg>')


# =====================================================================
# QUOTATION DATA (PostgreSQL + quotations made in this app)
# =====================================================================
def remember_quote(arguments, result):
    """Keep the details of a new quotation beside its PDF, so the dashboard can show it."""
    try:
        args, res = json.loads(arguments), json.loads(result)
        if not res.get("quotation_no"):
            return
        calc = json.loads(functions.calculate_solar_system(args["monthly_units"], args["sun_hours"], args["system_type"]))
        quote = {
            "no": res["quotation_no"], "name": args["customer_name"], "city": args["city"],
            "units": args["monthly_units"], "kw": res["system_kw"], "type": res["system_type"],
            "total": res["total_cost"], "saving": calc.get("monthly_saving"), "payback": calc.get("payback_years"),
            "months": args.get("installment_months") or 0, "installment": res.get("monthly_installment"),
            "created": datetime.now().isoformat(timespec="seconds"),
        }
        (QUOTATION_DIR / f"{quote['no']}.json").write_text(json.dumps(quote), encoding="utf-8")
        st.session_state.quote_no = quote["no"]
    except Exception as ex:
        print(f"(Could not store quotation details: {ex})")


@st.cache_data(ttl=15, show_spinner=False)
def database_quotes():
    try:
        import psycopg2
        conn = psycopg2.connect(os.getenv("DATABASE_URL", ""), connect_timeout=3)
        try:
            with conn.cursor() as cur:
                cur.execute("""SELECT q.quotation_no, c.name, c.city, q.monthly_units, q.system_kw, q.system_type, q.total_cost,
                               q.monthly_saving, q.payback_years, q.installment_months, q.created_at
                               FROM quotations q JOIN customers c ON c.id = q.customer_id
                               ORDER BY q.created_at DESC LIMIT 100""")
                rows = cur.fetchall()
        finally:
            conn.close()
        num = lambda v: float(v) if v is not None else None
        return [{"no": r[0], "name": r[1], "city": r[2], "units": r[3], "kw": num(r[4]), "type": r[5], "total": num(r[6]),
                 "saving": num(r[7]), "payback": num(r[8]), "months": r[9] or 0, "installment": None,
                 "created": r[10].isoformat(timespec="seconds")} for r in rows]
    except Exception as ex:
        print(f"(Dashboard: database not available: {ex})")
        return []


def load_quotes():
    quotes = {q["no"]: q for q in database_quotes()}
    for f in QUOTATION_DIR.glob("*.json") if QUOTATION_DIR.exists() else []:
        try:
            q = json.loads(f.read_text(encoding="utf-8"))
            quotes[q["no"]] = q
        except (ValueError, KeyError):
            pass
    return sorted(quotes.values(), key=lambda q: q["created"], reverse=True)


def pdf_of(quote):
    return next(iter(sorted(QUOTATION_DIR.glob(f"{quote['no']}*.pdf"))), None) if QUOTATION_DIR.exists() else None


def money(value):
    return f"PKR {value:,.0f}" if value is not None else "Not saved"


def kw(value):
    return f"{value:g} kW"


@st.cache_data(ttl=86400, show_spinner=False)
def month_shape(city):
    """How strong each month's sun is compared with the yearly average (1.0 = average)."""
    info = CITIES.get(city.strip().lower())
    lat = info["lat"] if isinstance(info, dict) else 31.0
    if isinstance(info, dict):
        try:      # last full calendar year from Open-Meteo
            year = date.today().year - 1
            url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={info['lon']}"
                   f"&start_date={year}-01-01&end_date={year}-12-31&daily=shortwave_radiation_sum&timezone=auto")
            with urllib.request.urlopen(url, timeout=6) as resp:
                daily = json.load(resp)["daily"]
            sums = {}
            for day, value in zip(daily["time"], daily["shortwave_radiation_sum"]):
                if value is not None:
                    sums.setdefault(int(day[5:7]), []).append(value)
            means = [sum(sums[m]) / len(sums[m]) for m in range(1, 13)]
            avg = sum(means) / 12
            return [m / avg for m in means], "Open-Meteo sunlight data"
        except Exception as ex:
            print(f"(Open-Meteo not available, using sun angle: {ex})")
    phi, means = math.radians(lat), []      # no internet: strength from the sun's angle in mid-month
    for m in range(12):
        n = 15 + 30.4 * m
        d = math.radians(23.45 * math.sin(math.radians(360 * (284 + n) / 365)))
        w = math.acos(-math.tan(phi) * math.tan(d))
        means.append(w * math.sin(phi) * math.sin(d) + math.cos(phi) * math.cos(d) * math.sin(w))
    avg = sum(means) / 12
    return [m / avg for m in means], "the sun's angle"


def monthly_generation(quote):
    info = CITIES.get(quote["city"].strip().lower())
    sun = info["sun_hours"] if isinstance(info, dict) else 5.0
    shape, source = month_shape(quote["city"])
    base = quote["kw"] * sun * functions.POLICY["loss_factor"] * 365 / 12
    return [round(base * s) for s in shape], source


# =====================================================================
# FOUNDRY CONNECTION (one session version for the whole app)
# =====================================================================
@st.cache_resource(show_spinner="Connecting to Microsoft Foundry...")
def foundry():
    credential = DefaultAzureCredential()
    project_client = AIProjectClient(endpoint=agent.PROJECT_ENDPOINT, credential=credential)
    openai_client = project_client.get_openai_client()
    session = agent.create_session_version(project_client)
    return project_client, openai_client, session


AGENT_REF = {"agent_reference": {"name": agent.AGENT_NAME, "type": "agent_reference"}}

TOOL_LABELS = {
    "openapi_call": ("SolarSaathi API", "portal"),
    "mcp_call": ("MCP", "portal"),
    "a2a_preview_call": ("A2A Messenger", "portal"),
    "browser_automation_preview_call": ("Browser", "portal"),
    "file_search_call": ("Knowledge", "portal"),
}


def tool_label(item):
    if item.type == "function_call":
        return item.name, "code"
    if item.type == "mcp_call":
        server = getattr(item, "server_label", "mcp")
        return f"{server}.{item.name}", "code" if server == "solar_data" else "portal"
    for key, (label, kind) in TOOL_LABELS.items():
        if item.type.startswith(key.replace("_call", "")):
            return label, kind
    return item.type.replace("_call", "").replace("_output", "").replace("_", " "), "portal"


# =====================================================================
# AGENT LOOP (same as agent.py, but email approval is a button)
# =====================================================================
def run_agent(openai_client, conversation_id, input_items, tools_used):
    """Run the agent until it answers. Returns ('done', text) or ('approval', item, outputs)."""
    response = openai_client.responses.create(
        conversation=conversation_id, extra_body=AGENT_REF, input=input_items
    )
    for _ in range(15):
        if response.status == "failed":
            return ("done", f"⚠️ The agent could not finish: {response.error}")
        outputs = []
        for item in response.output:
            if item.type == "function_call":
                tools_used.append(tool_label(item))
                fn = agent.FUNCTIONS.get(item.name)
                try:
                    result = fn(**json.loads(item.arguments)) if fn else json.dumps({"error": "Unknown function"})
                except Exception as ex:
                    result = json.dumps({"error": str(ex)})
                if item.name == "generate_quotation_pdf":
                    remember_quote(item.arguments, result)
                outputs.append(FunctionCallOutput(type="function_call_output", call_id=item.call_id, output=result))
            elif item.type == "mcp_approval_request" and item.id:
                return ("approval", item, outputs)          # wait for the user's button
            elif item.type not in ("message", "reasoning", "mcp_list_tools") and not item.type.endswith("_output"):
                tools_used.append(tool_label(item))
        if not outputs:
            return ("done", response.output_text)
        response = openai_client.responses.create(
            conversation=conversation_id, extra_body=AGENT_REF, input=outputs
        )
    return ("done", response.output_text)


def handle_result(result, tools_used):
    if result[0] == "approval":
        st.session_state.pending = {"item": result[1], "outputs": result[2], "tools": tools_used}
    else:
        add_reply(result[1], tools_used)


def add_reply(text, tools_used):
    msg = {"role": "assistant", "content": text or "(no answer)", "tools": dedupe(tools_used)}
    if st.session_state.voice_reply and text:
        try:
            from voice import speech_bytes
            msg["audio"] = speech_bytes(text)
        except Exception as ex:
            msg["content"] += f"\n\n_(voice reply failed: {ex})_"
    st.session_state.messages.append(msg)


def dedupe(items):
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def conversation_id():
    """Create the Foundry conversation only when the first message is sent."""
    if not st.session_state.conversation_id:
        st.session_state.conversation_id = foundry()[1].conversations.create().id
    return st.session_state.conversation_id


def queue(text):
    """Show the message at once on the Assistant page; the agent answers in the next run."""
    st.session_state.messages.append({"role": "user", "content": text})
    st.session_state.todo = text
    st.session_state.page = "Assistant"


def answer(text):
    tools_used = []
    try:
        _, openai_client, _ = foundry()
        conv = conversation_id()
        openai_client.conversations.items.create(
            conversation_id=conv, items=[{"type": "message", "role": "user", "content": text}]
        )
        handle_result(run_agent(openai_client, conv, [], tools_used), tools_used)
    except Exception as ex:
        add_reply(f"⚠️ Error: {ex}\n\nCheck Foundry > Agents > {agent.AGENT_NAME} > Traces.", tools_used)


def answer_approval(approve: bool):
    _, openai_client, _ = foundry()
    pending = st.session_state.pop("pending")
    outputs = pending["outputs"] + [
        McpApprovalResponse(type="mcp_approval_response", approve=approve, approval_request_id=pending["item"].id)
    ]
    tools_used = pending["tools"]
    tools_used.append(tool_label(pending["item"]))
    try:
        handle_result(run_agent(openai_client, conversation_id(), outputs, tools_used), tools_used)
    except Exception as ex:
        add_reply(f"⚠️ Error: {ex}", tools_used)


# =====================================================================
# SIDEBAR
# =====================================================================
def go(page):
    st.session_state.page = page


def new_quote():
    st.session_state.update(page="Assistant", messages=[], conversation_id=None)
    st.session_state.pop("pending", None)
    st.session_state.pop("todo", None)


def ask(text):
    if text and text.strip():
        queue(text.strip())


with st.sidebar:
    st.markdown(f'<div class="brand">{LOGO}SolarSaathi AI</div>', unsafe_allow_html=True)
    for name, icon in (("Dashboard", "home"), ("Assistant", "auto_awesome"), ("Quotations", "description")):
        st.button(name, icon=f":material/{icon}:", key=f"nav_{name}", on_click=go, args=(name,), width="stretch",
                  type="primary" if st.session_state.page == name else "secondary")
    with st.container(key="profile"):
        initials = "".join(w[0] for w in USER_NAME.split()[:2]).upper()
        st.markdown(f'<div class="who"><b>{escape(initials)}</b>{escape(USER_NAME)}</div>', unsafe_allow_html=True)


def header(title):
    a, b = st.columns([4, 1], vertical_alignment="center")
    a.title(title)
    with b.container(horizontal_alignment="right"):
        st.button("New quote", icon=":material/add:", key="new_quote", on_click=new_quote)


# =====================================================================
# PAGE 1: DASHBOARD
# =====================================================================
def dashboard():
    header("Solar overview")
    quotes = load_quotes()
    quote = next((q for q in quotes if q["no"] == st.session_state.quote_no), quotes[0] if quotes else None)

    with st.container(key="hero"):
        if quote:
            st.markdown(
                f'<div class="hero-k">Recommended system</div><div class="hero-v">{kw(quote["kw"])}</div>'
                f'<div class="hero-s">{escape(quote["city"])} • {quote["units"]:g} kWh/month</div>', unsafe_allow_html=True)
            if st.button("View estimate", icon=":material/arrow_outward:", icon_position="right", key="view_estimate"):
                st.session_state.update(page="Quotations", quote_no=quote["no"])
                st.rerun()
        else:
            st.markdown('<div class="hero-k">Your solar plan</div><div class="hero-v" style="font-size:3.6rem">Start with<br>your bill</div>'
                        '<div class="hero-s">Photo or PDF</div>', unsafe_allow_html=True)
            st.button("Upload a bill", icon=":material/upload:", key="hero_upload", on_click=new_quote)

    left, right = st.columns([1.44, 1], gap="medium")
    with left.container(key="chart_card", height="stretch"):
        st.markdown('<div class="title">Monthly generation</div>', unsafe_allow_html=True)
        if quote:
            values, source = monthly_generation(quote)
            df = pd.DataFrame({"Month": MONTHS, "kWh": values})
            chart = alt.Chart(df).encode(
                x=alt.X("Month", sort=MONTHS, title=None, axis=alt.Axis(labelAngle=0, ticks=False, domainColor="#ddd9e8")),
                y=alt.Y("kWh", title=None, axis=alt.Axis(tickCount=5, ticks=False, domain=False, gridColor="#e4e0ee")),
                tooltip=[alt.Tooltip("Month"), alt.Tooltip("kWh", format=",")],
            ).mark_bar(color="#cfb0f7", cornerRadiusTopLeft=5, cornerRadiusTopRight=5).properties(height=235, background="#ffffff").configure_view(
                stroke=None).configure_axis(labelFontSize=15, labelColor="#5b5866", labelPadding=8).configure_scale(
                bandPaddingInner=0.24)
            st.altair_chart(chart, width="stretch", theme=None)
            st.markdown(f'<div class="row-s">Estimated kWh for {kw(quote["kw"])}, based on {source}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="sub">Make your first quotation to see how much your panels can produce each month.</div>',
                        unsafe_allow_html=True)
    with right.container(key="ask_card", height="stretch"):
        st.markdown(f'<div class="title">{STAR}Solar assistant</div>', unsafe_allow_html=True)
        st.markdown('<div class="sub">Need help with your estimate?</div>', unsafe_allow_html=True)
        with st.form("quick_ask", clear_on_submit=True):
            a, b = st.columns([6, 1])
            text = a.text_input("Your question", placeholder="Ask about your solar quote...", label_visibility="collapsed")
            sent = b.form_submit_button("", icon=":material/arrow_forward:", type="primary", help="Ask")
        if sent and text.strip():
            if quote:
                st.session_state.context = quote_text(quote)
            ask(text)
            st.rerun()


def quote_text(q):
    """Quotation facts for the agent, because a new chat does not know older quotations."""
    pdf = pdf_of(q)
    lines = [f"Quotation {q['no']} for {q['name']}, {q['city']}: {kw(q['kw'])} {q['type']}, {q['units']:g} units/month, "
             f"total {money(q['total'])}, monthly saving {money(q['saving'])}, payback {q['payback']} years"]
    if q["months"]:
        lines.append(f"installments: {q['months']} months of {money(installment(q))}")
    if pdf:
        lines.append(f"pdf_url: {agent.PUBLIC_URL}/quotations/{pdf.name}")
    return "; ".join(lines) + "."


def installment(q):
    if q["installment"] or not q["months"]:
        return q["installment"]
    try:
        return json.loads(functions.calculate_financing(q["total"], q["months"])).get("monthly_installment")
    except Exception:
        return None


# =====================================================================
# PAGE 2: ASSISTANT
# =====================================================================
def read_bill(file):
    UPLOAD_DIR.mkdir(exist_ok=True)
    name = Path(file.name).name
    (UPLOAD_DIR / name).write_bytes(file.getvalue())
    return f"Please read my electricity bill: uploads/{name}"


def hear(audio):
    from voice import transcribe_wav
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(audio.getvalue())
    try:
        return transcribe_wav(f.name)
    finally:
        os.unlink(f.name)


@st.cache_data(ttl=20, show_spinner=False)
def server_online():
    return agent.check_server()


def assistant():
    header("Solar assistant")
    if not server_online():
        st.warning("The SolarSaathi server is offline. Start uvicorn and ngrok, then try again.", icon=":material/cloud_off:")
        if st.button("Try again", icon=":material/refresh:"):
            server_online.clear()
            st.rerun()
        return

    if not st.session_state.messages:
        start_cards()
    for i, m in enumerate(st.session_state.messages):
        with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else ":material/solar_power:"):
            st.markdown(m["content"])
            if m.get("audio"):
                st.audio(m["audio"], format="audio/wav", autoplay=i == len(st.session_state.messages) - 1 and not m.get("played"))
                m["played"] = True
            if m.get("tools"):
                with st.expander(f"Tools used ({len(m['tools'])})"):
                    st.markdown(" ".join(f'<span class="chip">{escape(n)}</span>' for n, _ in m["tools"]), unsafe_allow_html=True)

    if st.session_state.get("todo"):
        text = st.session_state.pop("todo")
        context = st.session_state.pop("context", None)
        with st.chat_message("assistant", avatar=":material/solar_power:"), st.spinner("Working on it..."):
            answer(f"{text}\n\n(Details: {context})" if context else text)
        st.rerun()

    if st.session_state.get("pending"):
        approval_card()

    if st.session_state.messages:
        st.toggle("Read answers aloud", key="voice_toggle", value=st.session_state.voice_reply,
                  on_change=lambda: st.session_state.update(voice_reply=st.session_state.voice_toggle))
    msg = st.chat_input("Ask about solar, attach a bill, or speak", accept_file=True, file_type=["png", "jpg", "jpeg", "pdf"],
                        accept_audio=True, disabled=bool(st.session_state.get("pending")))
    if msg:
        text = msg.text or ""
        try:
            if msg.audio:
                text = f"{text} {hear(msg.audio)}".strip()
            if msg.files:
                text = f"{read_bill(msg.files[0])}\n\n{text}".strip()
        except Exception as ex:
            st.error(f"Could not read that: {ex}")
            return
        if text:
            ask(text)
            st.rerun()
        st.warning("I could not hear anything. Please try again.")


def start_cards():
    left, right = st.columns(2, gap="medium")
    with left.container(key="start_bill", height="stretch"):
        st.markdown('<div class="title">Upload your bill</div><div class="sub">We read your units from it</div>', unsafe_allow_html=True)
        bill = st.file_uploader("Electricity bill", type=["png", "jpg", "jpeg", "pdf"], label_visibility="collapsed")
        if st.button("Read my bill", type="primary", icon=":material/document_scanner:", width="stretch", disabled=not bill):
            ask(read_bill(bill))
            st.rerun()
    with right.container(key="start_units", height="stretch"):
        st.markdown('<div class="title">Or enter your units</div>', unsafe_allow_html=True)
        name = st.text_input("Name", placeholder="Ahmed Raza")
        a, b = st.columns(2)
        phone = a.text_input("Phone", placeholder="03001234567")
        city = b.selectbox("City", [c.title() for c in CITIES if not c.startswith("_")], index=4)
        a, b = st.columns(2)
        units = a.number_input("Units per month", 50, 10000, 600, step=50)
        kind = b.selectbox("System", ["Hybrid", "On-grid", "Off-grid"])
        if st.button("Get my quotation", type="primary", icon=":material/bolt:", width="stretch"):
            if not name.strip() or not phone.strip():
                st.warning("Please fill in the name and phone number.")
            else:
                ask(f"My name is {name.strip()}, phone {phone.strip()}, city {city}. I use {units} units a month. "
                    f"Make {'a' if kind == 'Hybrid' else 'an'} {kind.lower()} quotation.")
                st.rerun()


def approval_card():
    item = st.session_state.pending["item"]
    try:
        details = json.loads(item.arguments or "{}")
    except ValueError:
        details = {}
    email = details.get("emailMessage", details) if isinstance(details, dict) else {}
    with st.container(key="approval"):
        if "To" in email:
            st.markdown('<div class="title">Send this email?</div>', unsafe_allow_html=True)
            st.markdown(f"**To:** {email.get('To')}  \n**Subject:** {email.get('Subject')}")
            with st.expander("Show email"):
                st.html(email.get("Body", ""))
        else:
            st.markdown('<div class="title">Allow this action?</div>', unsafe_allow_html=True)
            st.markdown(f"`{item.server_label}.{item.name}`")
            st.json(details)
        a, b, _ = st.columns([1, 1, 2])
        yes = a.button("Send email" if "To" in email else "Allow", type="primary", width="stretch", key="yes")
        no = b.button("Cancel", width="stretch", key="no")
        if yes or no:
            with st.spinner("Sending..." if yes else "Cancelling..."):
                answer_approval(yes)
            st.rerun()


# =====================================================================
# PAGE 3: QUOTATIONS
# =====================================================================
def quotations():
    header("Quotations")
    quotes = load_quotes()
    if not quotes:
        st.markdown('<div class="sub">No quotations yet. Click <b>New quote</b> to make the first one.</div>', unsafe_allow_html=True)
        return
    q = next((x for x in quotes if x["no"] == st.session_state.quote_no), quotes[0])
    facts = [("Total price", money(q["total"])), ("Monthly saving", money(q["saving"])),
             ("Payback", f"{q['payback']:g} years" if q["payback"] else "Not saved")]
    if q["months"] and installment(q):
        facts.append((f"{q['months']} installments", f"{money(installment(q))} a month"))
    with st.container(key="start_bill"):
        st.markdown(f'<div class="title">{kw(q["kw"])} {escape(q["type"])} for {escape(q["name"])}</div>'
                    f'<div class="sub">{escape(q["city"])} • {q["units"]:g} kWh/month • {escape(q["no"])}</div>', unsafe_allow_html=True)
        st.markdown('<div class="facts">' + "".join(f"<div><span>{a}</span><b>{b}</b></div>" for a, b in facts) + "</div>",
                    unsafe_allow_html=True)
        pdf = pdf_of(q)
        a, b, c = st.columns(3)
        if pdf:
            a.download_button("Download PDF", pdf.read_bytes(), file_name=pdf.name, mime="application/pdf", type="primary",
                              icon=":material/download:", width="stretch")
        else:
            a.button("PDF is not on this laptop", disabled=True, width="stretch")
        with b.popover("Email it", icon=":material/mail:", width="stretch"):
            to = st.text_input("Email address", placeholder="name@example.com")
            if st.button("Prepare email", type="primary", width="stretch") and "@" in to:
                st.session_state.context = quote_text(q)
                ask(f"Email quotation {q['no']} to {to.strip()}. The address is correct, prepare the email now.")
                st.rerun()
        if c.button("Book roof survey", icon=":material/calendar_month:", width="stretch"):
            st.session_state.context = quote_text(q)
            ask(f"I want to book a site survey for quotation {q['no']}. Show me the free slots.")
            st.rerun()

    with st.container(key="list_card"):
        st.markdown('<div class="title">All quotations</div>', unsafe_allow_html=True)
        for x in quotes[:30]:
            a, b, c, d = st.columns([2.4, 1.8, 1.6, 1], vertical_alignment="center")
            a.markdown(f'<div class="row-n">{escape(x["name"])}</div><div class="row-s">{escape(x["city"])}</div>', unsafe_allow_html=True)
            b.markdown(f'<div class="row-n">{kw(x["kw"])} {escape(x["type"])}</div>'
                       f'<div class="row-s">{datetime.fromisoformat(x["created"]):%d %b %Y}</div>', unsafe_allow_html=True)
            c.markdown(f'<div class="row-n">{money(x["total"])}</div>', unsafe_allow_html=True)
            if d.button("Open", key=f"open_{x['no']}", width="stretch", disabled=x["no"] == q["no"]):
                st.session_state.quote_no = x["no"]
                st.rerun()


{"Dashboard": dashboard, "Assistant": assistant, "Quotations": quotations}[st.session_state.page]()

