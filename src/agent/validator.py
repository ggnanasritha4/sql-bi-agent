"""Guardrails. 1) check_question: refuse requests to change data before any SQL is written.
2) validate: single read-only SELECT, auto LIMIT, and a guard against the campaign-spend fan-out bug.
(The DB connection is ALSO read-only, so safety never depends on these checks alone.)"""
import re

BLOCKED = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|truncate|vacuum|grant)\b", re.I)
WRITE_INTENT = re.compile(
    r"^\s*(?:please\s+|can you\s+|could you\s+|go ahead and\s+)?(?:delete|drop|truncate|erase|wipe|purge|remove|update|insert|alter|modify|set)\s+"
    r"(?:all|the|every|my|our|any|these|those|this|that|prices?|orders?|customers?|products?|sellers?|reviews?|payments?|rows?|records?|table|data|column|\w+\s+table)\b"
    r"|\b(?:delete\s+from|drop\s+table|truncate\s+table|update\s+\w+\s+set|insert\s+into)\b", re.I)
SUM_SPEND = re.compile(r"\bsum\s*\(\s*(?:\w+\.)?spend\s*\)", re.I)
FANOUT = re.compile(r"(?:\b(?:orders|order_items)\b[^()]*\bjoin\s+campaigns\b)|(?:\bcampaigns\b[^()]*\bjoin\s+(?:orders|order_items)\b)", re.I)

def check_question(q: str):
    """Return a refusal message if the question asks to change data, else None."""
    if WRITE_INTENT.search(q or ""):
        return ("This agent is read-only: it can answer questions about the data, but it cannot delete, change or insert records. "
                "If you want to see which records match, ask me to list or count them instead.")
    return None

def validate(sql: str, limit: int = 200) -> str:
    s = re.sub(r"--.*?$|/\*.*?\*/", "", sql, flags=re.S | re.M).strip().rstrip(";").strip()
    if ";" in s: raise ValueError("Multiple statements are not allowed")
    if not re.match(r"^(select|with)\b", s, re.I): raise ValueError("Only SELECT queries are allowed")
    if BLOCKED.search(s): raise ValueError("Query contains a forbidden keyword")
    if SUM_SPEND.search(s) and FANOUT.search(s):
        raise ValueError("SUM(campaigns.spend) after joining campaigns directly to orders/order_items repeats the spend once per order row. "
                         "Aggregate revenue per campaign_id in a subquery first, then join that subquery to campaigns.")
    if not re.search(r"\blimit\s+\d+\s*$", s, re.I): s += f" LIMIT {limit}"
    return s
