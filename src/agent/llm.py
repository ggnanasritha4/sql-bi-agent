"""LLM wrapper. Uses Claude if ANTHROPIC_API_KEY + anthropic SDK are available;
otherwise an offline rule-based DemoLLM answers a fixed set of questions so the
whole pipeline (validator, retries, follow-ups, email) can still be demoed."""
import os, re, json, time, urllib.request, urllib.error

def _latest(m):  # helper for demo SQL
    return m

def _clean_sql(text):
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    t = (m.group(1) if m else text).strip()
    if not re.match(r"(?i)\s*(select|with)\b", t):
        m = re.search(r"(?is)\b(select\b.*|with\b\s+\w+\s+as\b.*)", t)
        t = m.group(1).strip() if m else t
    return t

DATA_NOTES = ("DATA NOTES: (1) A person is identified by customers.customer_unique_id; orders.customer_id is a NEW id for every order, "
              "so never count repeat customers by customer_id. "
              "(2) campaigns.spend is one total per campaign (channel + month), not per order/product/category. NEVER join campaigns directly to "
              "orders or order_items and SUM(spend). For ROI use: SELECT c.channel, SUM(c.spend) AS spend, SUM(rv.revenue) AS revenue FROM campaigns c "
              "JOIN (SELECT o.campaign_id, SUM(oi.price) AS revenue FROM orders o JOIN order_items oi USING(order_id) WHERE o.order_status='delivered' "
              "GROUP BY o.campaign_id) rv USING(campaign_id) GROUP BY c.channel; ROI % = (revenue - spend) / spend * 100. "
              "(3) The database has NO cost, margin, profit, product-name, stock or inventory data; products have only an id and a category. "
              "If the question needs data that does not exist, reply exactly: CANNOT_ANSWER: <one sentence saying what is missing and the closest available data>. "
              "(4) 'Delivered in <month>' means by order_delivered_customer_date; revenue or orders per month means by order_purchase_timestamp. "
              "Reviews: one row per order. Revenue = order_items.price.")

class ClaudeLLM:
    def __init__(self):
        import anthropic
        self.c = anthropic.Anthropic(); self.model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    def _ask(self, system, user, max_tokens=1200):
        r = self.c.messages.create(model=self.model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in r.content if b.type == "text").strip()
    def sql(self, question, schema, error=None, prev=None):
        sys = ("You are a senior data analyst writing SQLite SQL. Return ONLY one SELECT query, no prose, no markdown fences. "
               "Use only tables/columns in the schema. Revenue = SUM(order_items.price) on orders with order_status='delivered'. "
               "Months: strftime('%Y-%m', order_purchase_timestamp). 'Last month' = the latest month in the data (given below). "
               "For questions about drops/declines, include a column named pct_change (percent change vs previous period), "
               "and ORDER BY pct_change ASC so the biggest decline comes first. For results per month, ORDER BY month ASC. "
               "Round percentages to 1 decimal place and money amounts to whole numbers using ROUND(). " + DATA_NOTES)
        u = f"SCHEMA:\n{schema}\n\nQUESTION: {question}"
        if error: u += f"\n\nYour previous query failed.\nQUERY: {prev}\nERROR: {error}\nFix it."
        raw = self._ask(sys, u)
        if re.match(r"\s*CANNOT_ANSWER", raw): return raw.strip()
        return _clean_sql(raw)
    def followups(self, question, schema, sql, df):
        sys = ("Return a JSON list of at most 3 SQLite SELECT queries that help explain WHY the result looks as it does "
               "Prefer these factors: order count, average price, delivery days vs estimate, review score, split by state. "
               "Use campaign/marketing data only if the question is about marketing. JSON only. " + DATA_NOTES)
        out = self._ask(sys, f"SCHEMA:\n{schema}\n\nQUESTION: {question}\nSQL: {sql}\nRESULT:\n{df.head(15).to_string()}")
        try:
            m = re.search(r"\[.*\]", out, re.S)
            return json.loads(m.group(0)) if m else []
        except Exception: return []
    def summarize(self, question, evidence, **_):
        sys = ("You write executive summaries for a business manager. Max 5 sentences. Plain business language: never mention column names, "
               "tables, SQL or 'follow-up tables'. Lead with the direct answer and state the definition used (for example 'delivered orders placed in October'). "
               "Mention every item in the main result; for rankings or changes list the largest first; for time series keep chronological order. "
               "Quote numbers exactly as in the data, with a % sign for percentages; do not add, subtract or total numbers yourself; "
               "do not assume a currency or use currency symbols. Call a product category a category, never a product. "
               "Do not describe month-to-month changes in a rate as a trend unless the data shows a consistent direction over at least 6 months; "
               "otherwise say it varies from month to month. "
               "If 'Root-cause check' sections are given, say which factors changed clearly (orders, average price, delivery delay, reviews) and which did not; "
               "the cause is a factor that changed, never a breakdown of the drop itself (by state, channel, etc.) and never review scores or review counts, "
               "which follow from orders and delivery. "
               "End with one recommended action ONLY if the data shows a clear problem (a drop larger than 5%, or a clear delivery delay) and make it follow "
               "from the factor you found; never recommend marketing, promotions or budget changes, and never recommend action on small differences; "
               "if nothing clearly needs action, write no recommendation. Do not invent facts.")
        return self._ask(sys, f"QUESTION: {question}\n\nDATA:\n{evidence}", 600)

class OpenAICompatLLM(ClaudeLLM):
    """Any OpenAI-compatible chat API (Google Gemini, Groq, OpenRouter, Ollama...). No SDK needed."""
    def __init__(self):
        self.base = os.environ["LLM_BASE_URL"].rstrip("/")
        self.key = os.getenv("LLM_API_KEY", ""); self.model = os.environ["LLM_MODEL"]
    def _ask(self, system, user, max_tokens=1200):
        body = json.dumps({"model": self.model, "temperature": 0,
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json", "Authorization": "Bearer " + self.key,
                   "User-Agent": "Mozilla/5.0 (compatible; bi-agent/1.0)"}   # Cloudflare (Groq) blocks the default Python-urllib agent (error 1010)
        for attempt in range(3):
            try:
                req = urllib.request.Request(self.base + "/chat/completions", body, headers)
                with urllib.request.urlopen(req, timeout=90) as r:
                    text = json.load(r)["choices"][0]["message"]["content"] or ""
                    return re.sub(r"(?s)<think>.*?</think>", "", text).strip()   # drop reasoning text some models add
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 2: time.sleep(6 * (attempt + 1)); continue   # free-tier rate limit
                raise RuntimeError(f"LLM API error {e.code}: {e.read().decode()[:300]}")

class DemoLLM:
    """Offline fallback: handles a handful of canned question types."""
    def __init__(self, latest_month="2026-10"):
        self.m = latest_month
    def sql(self, question, schema, error=None, prev=None):
        q = question.lower(); m = re.search(r"latest month: (\d{4}-\d{2})", schema); m = m.group(1) if m else self.m
        if error is None and "__fail_once__" in q: return "SELEC broken"      # exercise self-correction
        if re.search(r"drop|declin|fell|decreas", q):
            return f"""WITH m AS (SELECT strftime('%Y-%m', o.order_purchase_timestamp) AS month, p.product_category_name AS category, SUM(oi.price) AS revenue
 FROM orders o JOIN order_items oi USING(order_id) JOIN products p USING(product_id) WHERE o.order_status='delivered' GROUP BY 1,2)
SELECT cur.category, ROUND(prev.revenue) AS prev_revenue, ROUND(cur.revenue) AS cur_revenue,
 ROUND(100.0*(cur.revenue-prev.revenue)/prev.revenue,1) AS pct_change
FROM m cur JOIN m prev ON cur.category=prev.category AND prev.month=strftime('%Y-%m', date(cur.month||'-01','-1 month'))
WHERE cur.month='{m}' ORDER BY pct_change LIMIT 10"""
        if "repeat" in q or "churn" in q:
            return "SELECT CASE WHEN n=1 THEN 'one-time' ELSE 'repeat' END AS segment, COUNT(*) AS customers FROM (SELECT cu.customer_unique_id, COUNT(DISTINCT o.order_id) n FROM orders o JOIN customers cu USING(customer_id) GROUP BY 1) GROUP BY 1"
        if "roi" in q or "campaign" in q:
            return "SELECT c.channel, ROUND(SUM(c.spend)) AS spend, ROUND(SUM(rv.r)) AS revenue, ROUND(100.0*(SUM(rv.r)-SUM(c.spend))/SUM(c.spend),1) AS roi_pct FROM campaigns c JOIN (SELECT o.campaign_id, SUM(oi.price) r FROM orders o JOIN order_items oi USING(order_id) GROUP BY 1) rv USING(campaign_id) GROUP BY 1 ORDER BY roi_pct DESC"
        if "review" in q or "delay" in q or "late" in q:
            return "SELECT CASE WHEN d<=0 THEN 'on time' ELSE 'late' END AS bucket, COUNT(*) AS orders, ROUND(AVG(review_score),2) AS avg_review FROM (SELECT r.review_score, julianday(o.order_delivered_customer_date)-julianday(o.order_estimated_delivery_date) d FROM orders o JOIN reviews r USING(order_id) WHERE o.order_status='delivered') GROUP BY 1"
        if "category" in q or "categories" in q:
            return "SELECT p.product_category_name AS category, ROUND(SUM(oi.price)) AS revenue FROM orders o JOIN order_items oi USING(order_id) JOIN products p USING(product_id) WHERE o.order_status='delivered' GROUP BY 1 ORDER BY revenue DESC LIMIT 5"
        return "SELECT strftime('%Y-%m', o.order_purchase_timestamp) AS month, ROUND(SUM(oi.price)) AS revenue FROM orders o JOIN order_items oi USING(order_id) WHERE o.order_status='delivered' GROUP BY 1 ORDER BY 1 DESC LIMIT 12"
    def followups(self, question, schema, sql, df):
        if "pct_change" not in df.columns or df.empty: return []
        cat, m = df.iloc[0]["category"], re.search(r"latest month: (\d{4}-\d{2})", schema).group(1)
        base = f"FROM orders o JOIN order_items oi USING(order_id) JOIN products p USING(product_id) JOIN customers cu USING(customer_id) WHERE o.order_status='delivered' AND p.product_category_name='{cat}'"
        return [
            f"SELECT strftime('%Y-%m',o.order_purchase_timestamp) AS month, COUNT(DISTINCT o.order_id) AS orders, ROUND(AVG(oi.price),1) AS avg_price {base} GROUP BY 1 ORDER BY 1 DESC LIMIT 3",
            f"SELECT cu.customer_state AS state, ROUND(AVG(julianday(o.order_delivered_customer_date)-julianday(o.order_estimated_delivery_date)),1) AS avg_days_vs_estimate, COUNT(*) AS items {base} AND strftime('%Y-%m',o.order_purchase_timestamp)='{m}' GROUP BY 1 ORDER BY 2 DESC"]
    def summarize(self, question, evidence, df=None, followups=None):
        if df is None or df.empty: return "No data returned for this question."
        if "pct_change" in df.columns:
            w = df.iloc[0]
            s = f"{w['category']} had the biggest decline last month: down {abs(w['pct_change']):.1f}% (from {w['prev_revenue']:,.0f} to {w['cur_revenue']:,.0f})."
            more = df[(df["pct_change"] < -10) & (df.index > 0)]
            if len(more): s += " Other categories down more than 10%: " + ", ".join(f"{r.category} ({r.pct_change:.1f}%)" for r in more.itertuples()) + "."
            for f in followups or []:
                if {"orders", "avg_price"} <= set(f.columns) and len(f) >= 2:
                    a, b = f.iloc[0], f.iloc[1]
                    s += f" Its orders fell from {int(b.orders)} to {int(a.orders)} while the average price stayed near {a.avg_price:.0f}, so the drop is driven by volume, not pricing."
                if "avg_days_vs_estimate" in f.columns:
                    late = f[f.avg_days_vs_estimate > 0].state.tolist()
                    if late: s += " Deliveries ran later than estimated in " + ", ".join(late) + ", a possible factor."
            return s + " Suggested action: review stock levels and delivery performance for this category."
        return "Result (demo mode, no API key):\n" + df.head(5).to_string(index=False)

def get_llm():
    if os.getenv("LLM_BASE_URL") and os.getenv("LLM_MODEL"):      # free providers (Gemini, Groq, OpenRouter, Ollama)
        print("Using OpenAI-compatible LLM:", os.getenv("LLM_MODEL")); return OpenAICompatLLM()
    if os.getenv("ANTHROPIC_API_KEY"):
        try: return ClaudeLLM()
        except Exception as e: print("Claude unavailable, using DemoLLM:", e)
    return DemoLLM()
