r"""LangGraph flow:  schema -> generate_sql -> execute --(error, <3 tries)--> generate_sql
                                                   \--(ok)--> analyze -> report -> END
Hybrid: the LLM writes the SQL and the summary; fixed code runs the root-cause checks.
Falls back to a plain-Python runner with the same nodes if langgraph isn't installed."""
import os, re, sys, pathlib
from typing import TypedDict, Optional, List
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pandas as pd
from db import query
from agent.validator import validate, check_question
from agent.diagnostics import pick_target, checks as diag_checks
from agent.llm import get_llm
from agent.emailer import send_alert

MAX_TRIES = 3
WHY = re.compile(r"\b(why|cause|reason|explain|driver|drivers|due to|behind|how come)\b", re.I)
llm = get_llm()

class S(TypedDict, total=False):
    question: str; schema: str; sql: str; error: Optional[str]; refusal: str; tries: int
    df: pd.DataFrame; followups: List[dict]; summary: str; alert: bool; email_status: str; log: List[str]

def schema_node(s: S) -> S:
    t = query("SELECT name, sql FROM sqlite_master WHERE type='table'")
    latest = query("SELECT strftime('%Y-%m', MAX(order_purchase_timestamp)) m FROM orders").m[0]
    return {"schema": "\n".join(t.sql) + f"\nlatest month: {latest}", "tries": 0, "log": []}

def generate_node(s: S) -> S:
    sql = llm.sql(s["question"], s["schema"], s.get("error"), s.get("sql"))
    return {"sql": sql, "tries": s["tries"] + 1, "log": s["log"] + [f"[try {s['tries']+1}] {sql[:200]}"]}

def execute_node(s: S) -> S:
    raw = s["sql"].strip()
    if re.match(r"(?i)cannot_answer", raw):        # the model says the data can't answer this
        return {"refusal": re.sub(r"(?i)^cannot_answer\s*:?\s*", "", raw), "error": None}
    try:
        safe = validate(s["sql"]); df = query(safe)
        return {"df": df, "sql": safe, "error": None}
    except Exception as e:
        return {"error": str(e), "log": s["log"] + [f"   error: {e}"]}

def route(s: S) -> str:
    if s.get("refusal"): return "report"
    if s.get("error"): return "generate" if s["tries"] < MAX_TRIES else "report"
    return "analyze"

def analyze_node(s: S) -> S:
    out = []
    target = pick_target(s["question"], s["df"])
    if target:                                      # fixed root-cause checks
        latest = re.search(r"latest month: (\d{4}-\d{2})", s["schema"]).group(1)
        for title, sql, params in diag_checks(target, latest):
            try: out.append({"title": title, "sql": sql, "df": query(sql, params)})
            except Exception as e: s["log"].append(f"   check skipped: {e}")
    elif WHY.search(s["question"]):                 # open-ended 'why' question: let the LLM propose follow-ups
        for q in (llm.followups(s["question"], s["schema"], s["sql"], s["df"]) or [])[:3]:
            try: out.append({"title": "Follow-up analysis", "sql": q, "df": query(validate(q))})
            except Exception as e: s["log"].append(f"   follow-up skipped: {e}")
    return {"followups": out}                       # simple lookups get no follow-ups

def report_node(s: S) -> S:
    thr = float(os.getenv("ALERT_THRESHOLD_PCT", 10))
    if s.get("refusal"):
        return {"summary": "This can't be answered from the data. " + s["refusal"], "alert": False, "email_status": "no alert"}
    if s.get("error"):
        return {"summary": f"Could not answer after {MAX_TRIES} attempts. Last error: {s['error']}", "alert": False, "email_status": "no alert"}
    df = s["df"]; ev = f"Main result:\n{df.head(15).to_string(index=False)}\n"
    for f in s.get("followups", []): ev += f"\n{f.get('title', 'Follow-up')}:\n{f['df'].head(10).to_string(index=False)}\n"
    summary = llm.summarize(s["question"], ev, df=df, followups=[f["df"] for f in s.get("followups", [])])
    alert = bool("pct_change" in df.columns and not df.empty and df["pct_change"].min() < -thr)
    status = send_alert(f"[BI Alert] {s['question'][:70]}", summary + f"\n\nSQL:\n{s['sql']}") if alert else "no alert (threshold not hit)"
    return {"summary": summary, "alert": alert, "email_status": status}

def build():
    try:
        from langgraph.graph import StateGraph, END
        g = StateGraph(S)
        for n, f in [("get_schema", schema_node), ("generate", generate_node), ("execute", execute_node),
                     ("analyze", analyze_node), ("report", report_node)]:
            g.add_node(n, f)
        g.set_entry_point("get_schema"); g.add_edge("get_schema", "generate"); g.add_edge("generate", "execute")
        g.add_conditional_edges("execute", route, {"generate": "generate", "analyze": "analyze", "report": "report"})
        g.add_edge("analyze", "report"); g.add_edge("report", END)
        return g.compile()
    except Exception as e:          # langgraph missing or incompatible -> use the plain-Python runner
        print("LangGraph unavailable, using fallback runner:", repr(e))
        return None

_app = build()

def ask(question: str) -> S:
    blocked = check_question(question)               # refuse write requests before any SQL is written
    if blocked:
        return {"question": question, "summary": blocked, "alert": False, "email_status": "no alert", "log": []}
    if _app: return _app.invoke({"question": question})
    s: S = {"question": question}; s.update(schema_node(s))           # fallback runner, same nodes
    while True:
        s.update(generate_node(s)); s.update(execute_node(s)); nxt = route(s)
        if nxt != "generate": break
    if nxt == "analyze": s.update(analyze_node(s))
    s.update(report_node(s)); return s
