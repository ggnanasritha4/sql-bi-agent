# Text-to-SQL Business Intelligence & Automated Action Agent

A manager asks a business question in plain English. An agent writes and validates SQL, runs it on a
read-only database, investigates *why* with follow-up queries, writes an executive summary, and emails
an alert if a metric breaches a threshold. Paired with a KPI dashboard built from the same database.

```mermaid
flowchart LR
  Q[Manager question] --> S[Schema node] --> G[Generate SQL] --> V[Validate + execute read-only]
  V -- error, under 3 tries --> G
  V -- ok --> A[Follow-up why queries] --> R[Executive summary] --> E[Email alert if over threshold]
```

Plain-text view:
```
question -> [schema] -> [generate SQL] -> [validate + execute (read-only)] --error--> back to generate (max 3)
                                                      | ok
                                              [follow-up "why" queries] -> [executive summary] -> [email alert if > threshold]
```

## Quick start
```bash
pip install -r requirements.txt
python src/generate_data.py      # or drop the real Olist CSVs into data/raw/ (see below)
python src/load_db.py            # schema + cleaning + load -> data/olist.db
python src/analytics.py          # KPI SQL -> pandas -> exports/*.csv + dashboard/index.html
python src/agent/main.py "Which product category dropped in sales last month, and why?"
python eval/run_eval.py          # accuracy on a question set
```
Copy `.env.example` to `.env` and add a key: free Groq/Gemini via `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, or `ANTHROPIC_API_KEY` for Claude. Without a key a rule-based
DemoLLM answers a fixed set of questions so everything still runs. Without `SMTP_HOST`, alert emails are
saved to `outbox/` (dry run).

## Part 1: Data and BI
- `src/load_db.py`: schema with PK/FK/indexes; cleaning (duplicate orders, date parsing, orphan rows, null categories).
- `sql/kpis.sql`: monthly revenue + MoM (`LAG`), top categories, repeat vs one-time customers (churn proxy),
  delivery delay vs review score, campaign ROI by channel.
- `dashboard/index.html`: quick local dashboard (Chart.js). `exports/*.csv` are ready to import into
  **Looker Studio** (free: Create -> Data source -> File Upload / Google Sheets) or Power BI. Build the 2 pages:
  Executive overview (monthly_revenue, repeat_customers, campaign_roi) and Category drilldown (category_monthly, top_categories).

## Part 2: Agent
- `src/agent/graph.py`: LangGraph state machine with a self-correcting SQL loop (plain-Python fallback if langgraph is missing).
- `src/agent/validator.py`: SELECT-only, single statement, forbidden-keyword block, auto `LIMIT`. The DB connection is also
  opened read-only (`mode=ro`), so safety does not depend on the validator alone.
- `src/agent/llm.py`: Claude for SQL generation, follow-up planning and summaries.
- `src/agent/emailer.py`: SMTP alert when `pct_change` < -`ALERT_THRESHOLD_PCT` (default 10).

## Dataset notes
`generate_data.py` creates an Olist-shaped synthetic dataset (Jan 2025 - Oct 2026) with a **planted anomaly**:
electronics falls ~31% in Oct 2026 (fewer orders + slower deliveries in RJ/MG). The agent finds it, so you can
verify it. For the real [Olist dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), rename its CSVs
to match `data/raw/{customers,products,orders,order_items,payments,reviews}.csv` (columns: `customer_id`,
`customer_unique_id`, `customer_state`, `product_category_name`, `review_score`, `payment_value`, ...) and add a
`campaigns.csv` (or remove campaigns from the loader and the ROI query).

## PostgreSQL
Change `connect()` in `src/db.py` and the date functions noted at the top of `sql/kpis.sql`; create a
read-only DB role for the agent.

## Resume line
Built an LLM agent (LangGraph, SQL) that converts natural-language business questions into validated, read-only SQL,
self-corrects failed queries, investigates root causes, and emails executive summaries; paired with a KPI dashboard
(SQL + pandas + Looker Studio).

## Website (Streamlit)
```bash
streamlit run src/agent/streamlit_app.py   # dashboard + 'Ask the agent'; builds the database on first run
```

## Website (plain Python server, no extra packages)
```bash
python src/web/server.py        # http://127.0.0.1:8000  (dashboard + "Ask a business question" box)
```
Deploy on a Python host (Render, Railway, Fly.io): start command `python src/web/server.py`, env `HOST=0.0.0.0`,
`ANTHROPIC_API_KEY`, and run `load_db.py` at build time. Static hosts (GitHub Pages) can only serve the dashboard, not the agent.
Before making it public add auth and rate limiting: every question costs API credits.
