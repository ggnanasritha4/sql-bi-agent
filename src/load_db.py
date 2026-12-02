"""Create schema (PKs/FKs/indexes), clean the CSVs, and load them into SQLite."""
import os, pathlib, sqlite3, pandas as pd
from db import DB_PATH

RAW = pathlib.Path("data/raw")
SCHEMA = """
CREATE TABLE customers (customer_id TEXT PRIMARY KEY, customer_unique_id TEXT NOT NULL, customer_state TEXT);
CREATE TABLE products  (product_id TEXT PRIMARY KEY, product_category_name TEXT);
CREATE TABLE campaigns (campaign_id TEXT PRIMARY KEY, channel TEXT, month TEXT, spend REAL);
CREATE TABLE orders (
  order_id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customers(customer_id), order_status TEXT,
  order_purchase_timestamp TEXT, order_delivered_customer_date TEXT, order_estimated_delivery_date TEXT,
  campaign_id TEXT REFERENCES campaigns(campaign_id));
CREATE TABLE order_items (
  order_id TEXT REFERENCES orders(order_id), order_item_id INTEGER, product_id TEXT REFERENCES products(product_id),
  seller_id TEXT, price REAL, freight_value REAL, PRIMARY KEY (order_id, order_item_id));
CREATE TABLE payments (order_id TEXT REFERENCES orders(order_id), payment_type TEXT, payment_value REAL);
CREATE TABLE reviews  (order_id TEXT REFERENCES orders(order_id), review_score INTEGER);
CREATE INDEX ix_orders_ts ON orders(order_purchase_timestamp);
CREATE INDEX ix_items_prod ON order_items(product_id);
CREATE INDEX ix_cust_uniq ON customers(customer_unique_id);
"""

def clean(tables):
    r = {n: pd.read_csv(RAW / f"{n}.csv") for n in tables}
    log = []
    o = r["orders"]; n0 = len(o)
    o = o.drop_duplicates("order_id"); log.append(f"orders: dropped {n0-len(o)} duplicate ids")
    for c in ["order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"]:
        o[c] = pd.to_datetime(o[c], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    r["orders"] = o.dropna(subset=["order_purchase_timestamp"])
    p = r["products"]; p["product_category_name"] = p.product_category_name.fillna("unknown").str.strip().str.lower()
    r["products"] = p.drop_duplicates("product_id")
    ids = set(r["orders"].order_id)
    for n in ["order_items", "payments", "reviews"]:        # referential integrity
        b = len(r[n]); r[n] = r[n][r[n].order_id.isin(ids)]; log.append(f"{n}: dropped {b-len(r[n])} orphan rows")
    r["reviews"] = r["reviews"].drop_duplicates("order_id")
    r["order_items"] = r["order_items"].dropna(subset=["price"])
    r["customers"] = r["customers"].drop_duplicates("customer_id")
    return r, log

if __name__ == "__main__":
    if os.path.exists(DB_PATH): os.remove(DB_PATH)
    tables = ["customers", "products", "campaigns", "orders", "order_items", "payments", "reviews"]
    data, log = clean(tables)
    con = sqlite3.connect(DB_PATH); con.executescript(SCHEMA)
    for n in tables: data[n].to_sql(n, con, if_exists="append", index=False)
    con.commit(); con.close()
    print("\n".join(log)); print({n: len(data[n]) for n in tables}); print("Loaded ->", DB_PATH)
