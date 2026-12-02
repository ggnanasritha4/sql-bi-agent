"""Fixed root-cause checks. For a drop in a category, the SAME four facts are checked every time
(code, not the LLM, chooses the queries), so explanations are consistent and can't invent numbers."""
import re
from db import query

DROP_WORDS = re.compile(r"\b(why|cause|reason|explain|driver|drivers|due to|behind|how come|drop|dropped|declin\w*|fell|fall|decreas\w*|down)\b", re.I)

def pick_target(question, df):
    """Return the category to investigate, or None."""
    cat_col = next((c for c in df.columns if "categ" in c.lower()), None)
    if cat_col and "pct_change" in df.columns and not df.empty:
        s = df["pct_change"].astype(float)
        if s.notna().any() and s.min() < 0:
            return str(df.loc[s.idxmin(), cat_col])
    if DROP_WORDS.search(question):
        q = question.lower().replace(" ", "_")
        for c in query("SELECT DISTINCT product_category_name AS c FROM products").c.tolist():
            if c in q: return c
    return None

def checks(cat, latest):
    base = ("FROM orders o JOIN order_items oi USING(order_id) JOIN products p USING(product_id) "
            "JOIN customers cu USING(customer_id) WHERE o.order_status='delivered' AND p.product_category_name=?")
    return [
        (f"Root-cause check: orders and average price by month ({cat})",
         "SELECT strftime('%Y-%m',o.order_purchase_timestamp) AS month, COUNT(DISTINCT o.order_id) AS orders, ROUND(AVG(oi.price),1) AS avg_price "
         + base + " GROUP BY 1 ORDER BY 1 DESC LIMIT 3", (cat,)),
        (f"Root-cause check: delivery days vs estimate by state ({cat}, {latest})",
         "SELECT cu.customer_state AS state, ROUND(AVG(julianday(o.order_delivered_customer_date)-julianday(o.order_estimated_delivery_date)),1) AS avg_days_vs_estimate, "
         "COUNT(DISTINCT o.order_id) AS orders " + base + " AND strftime('%Y-%m',o.order_purchase_timestamp)=? GROUP BY 1 ORDER BY 2 DESC", (cat, latest)),
        (f"Root-cause check: review score by month ({cat})",
         "SELECT month, ROUND(AVG(review_score),2) AS avg_review, COUNT(*) AS reviews FROM (SELECT DISTINCT o.order_id, "
         "strftime('%Y-%m',o.order_purchase_timestamp) AS month, r.review_score FROM orders o JOIN reviews r USING(order_id) "
         "JOIN order_items oi USING(order_id) JOIN products p USING(product_id) WHERE o.order_status='delivered' AND p.product_category_name=?) "
         "GROUP BY month ORDER BY month DESC LIMIT 3", (cat,)),
    ]
