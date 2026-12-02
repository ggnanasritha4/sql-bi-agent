
"""Streamlit website: KPI dashboard + 'Ask the agent'.
Run from the project root: streamlit run src/agent/streamlit_app.py"""
import os, sys, pathlib, subprocess
import streamlit as st
import altair as alt

HERE = pathlib.Path(__file__).resolve()
ROOT = next(p for p in HERE.parents if (p / "sql" / "kpis.sql").exists())
os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "src" / "agent")]
st.set_page_config(page_title="BI Agent", layout="wide")

try:
    for k in (
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_MODEL",
        "ALERT_THRESHOLD_PCT",
        "ALERT_FROM",
        "ALERT_TO",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASS",
    ):
        if k in st.secrets:
            os.environ[k] = str(st.secrets[k])
except Exception:
    pass

from db import DB_PATH, query
from analytics import load_kpis

if not pathlib.Path(DB_PATH).exists():
    with st.spinner("Building database..."):
        if not (ROOT / "data/raw/orders.csv").exists():
            subprocess.run([sys.executable, "src/generate_data.py"], check=True, cwd=ROOT)
        subprocess.run([sys.executable, "src/load_db.py"], check=True, cwd=ROOT)

@st.cache_data
def kpis():
    return {n: query(s) for n, s in load_kpis().items()}

@st.cache_resource
def get_ask():
    from graph import ask
    return ask

def bars(df, x, y, sort="-y", color="#2563eb"):
    return alt.Chart(df).mark_bar(color=color).encode(
        x=alt.X(x, sort=sort, title=None, axis=alt.Axis(labelAngle=-35)),
        y=alt.Y(y, title=None)
    ).properties(height=300)

DELAY_ORDER = ["on time", "1-3 days late", "4-7 days late", "8+ days late"]

st.title("E-commerce BI Agent")
tab1, tab2 = st.tabs(["Dashboard", "Ask the agent"])

with tab1:
    k = kpis()
    m = k["monthly_revenue"]
    last = m.iloc[-1]
    rep = k["repeat_customers"].set_index("segment").pct.get("repeat", 0)
    c = st.columns(5)
    c[0].metric("Latest month", last.month)
    c[1].metric("Revenue", f"{last.revenue:,.0f}", f"{last.mom_pct}% MoM")
    c[2].metric("Orders", f"{int(last.orders):,}")
    c[3].metric("Repeat customers", f"{rep}%")
    c[4].metric("Best ROI channel", k["campaign_roi"].iloc[0].channel)

    l, r = st.columns(2)
    l.subheader("Monthly revenue")
    l.altair_chart(alt.Chart(m).mark_line(point=True).encode(
        x=alt.X("month:N", title=None),
        y=alt.Y("revenue:Q", scale=alt.Scale(zero=True), title=None)
    ).properties(height=300), use_container_width=True)

    r.subheader("Revenue by category")
    r.altair_chart(bars(k["top_categories"], "category", "revenue", color="#10b981"), use_container_width=True)

    st.subheader("Category drilldown")
    cm = k["category_monthly"].pivot(index="month", columns="category", values="revenue").fillna(0)
    pick = st.selectbox("Category", ["All categories"] + list(cm.columns))
    st.line_chart(cm if pick == "All categories" else cm[[pick]])

    l, r = st.columns(2)
    l.subheader("Avg review by delivery delay")
    l.altair_chart(bars(k["delay_vs_review"], "bucket", "avg_review", sort=DELAY_ORDER, color="#f59e0b"), use_container_width=True)

    r.subheader("Campaign ROI % by channel")
    r.altair_chart(bars(k["campaign_roi"], "channel", "roi_pct", color="#8b5cf6"), use_container_width=True)

with tab2:
    with st.form("ask"):
        q = st.text_input(
            "Ask a business question",
            placeholder="Which product category dropped in sales last month, and why?",
            max_chars=300
        )
        go = st.form_submit_button("Ask")

    if go and q.strip():
        with st.spinner("Writing SQL, running it, analyzing..."):
            res = get_ask()(q.strip())

        if res.get("alert"):
            st.error(f"Alert triggered: {res.get('email_status')}")

        st.markdown("### Executive summary")
        st.write(res["summary"])

        if "df" in res:
            st.markdown("### Result")
            st.dataframe(res["df"], use_container_width=True)

        for f in res.get("followups", []):
            st.caption(f.get("title", "Follow-up analysis"))
            st.dataframe(f["df"], use_container_width=True)

        with st.expander("SQL used"):
            st.code(res.get("sql", ""), language="sql")
