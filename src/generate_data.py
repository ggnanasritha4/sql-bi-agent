"""Generate an Olist-shaped synthetic dataset (CSV) into data/raw/.
Use this if you can't download the real Olist dataset. It plants a known
anomaly: electronics revenue drops in the latest month (fewer orders +
delivery delays in RJ/MG), so the agent has a real 'why' to discover.
"""
import numpy as np, pandas as pd, pathlib

rng = np.random.default_rng(42)
OUT = pathlib.Path("data/raw"); OUT.mkdir(parents=True, exist_ok=True)
MONTHS = pd.period_range("2025-01", "2026-10", freq="M")
CATS = {  # name: (mean price, share)
    "electronics": (180, .18), "furniture": (220, .10), "health_beauty": (70, .16),
    "sports_leisure": (95, .12), "toys": (60, .12), "bed_bath_table": (85, .14),
    "computers_accessories": (130, .10), "watches_gifts": (150, .08)}
STATES = ["SP", "RJ", "MG", "RS", "PR", "BA"]; SW = [.40, .18, .14, .10, .10, .08]
CHANNELS = ["email", "social", "search", "affiliate"]
CAT_P = np.array([v[1] for v in CATS.values()]); CAT_P = CAT_P / CAT_P.sum()

prods = pd.DataFrame([(f"{c[:4]}-{i:03d}", c, round(rng.lognormal(np.log(p), .35), 2))
                      for c, (p, _) in CATS.items() for i in range(40)],
                     columns=["product_id", "product_category_name", "base_price"])
by_cat = {c: g for c, g in prods.groupby("product_category_name")}
sellers = [f"S{i:03d}" for i in range(60)]
n_uniq = 120000
uniq = [f"U{i:05d}" for i in range(n_uniq)]
uniq_state = dict(zip(uniq, rng.choice(STATES, n_uniq, p=SW)))

orders, items, pays, revs, custs = [], [], [], [], []
oid = 0
for mi, per in enumerate(MONTHS):
    n = int(1000 * 1.025 ** mi * (1.25 if per.month in (11, 12) else 1))
    last = str(per) == "2026-10"
    for _ in range(n):
        cu = uniq[int(rng.zipf(1.6)) % n_uniq] if rng.random() < .06 else uniq[int(rng.integers(n_uniq))]
        st = uniq_state[cu]
        cats = list(rng.choice(list(CATS), size=int(rng.choice([1, 1, 1, 2])), p=CAT_P))
        if last and "electronics" in cats and rng.random() < .40:   # planted volume drop
            continue
        oid += 1; order_id = f"O{oid:06d}"; cid = f"C{oid:06d}"
        day = int(rng.integers(1, per.days_in_month + 1))
        ts = pd.Timestamp(per.year, per.month, day, int(rng.integers(8, 22)), int(rng.integers(60)))
        status = rng.choice(["delivered", "canceled", "shipped"], p=[.96, .02, .02])
        est = ts + pd.Timedelta(days=14)
        dd = max(2, rng.normal(10, 3))
        if last and "electronics" in cats and st in ("RJ", "MG"): dd += 7   # planted delays
        deliv = ts + pd.Timedelta(days=float(dd)) if status == "delivered" else None
        camp = f"{rng.choice(CHANNELS)}-{per}" if rng.random() < .35 else None
        orders.append((order_id, cid, status, ts, deliv, est, camp)); custs.append((cid, cu, st))
        tot = 0
        for k, c in enumerate(cats, 1):
            p = by_cat[c].iloc[int(rng.integers(len(by_cat[c])))]
            price = round(float(p.base_price) * rng.uniform(.9, 1.1), 2); fr = round(float(rng.uniform(8, 35)), 2)
            items.append((order_id, k, p.product_id, rng.choice(sellers), price, fr)); tot += price + fr
        pays.append((order_id, rng.choice(["credit_card", "boleto", "voucher", "debit_card"], p=[.74, .19, .04, .03]), round(tot, 2)))
        if deliv is not None:
            late = max(0, (deliv - est).days)
            revs.append((order_id, int(np.clip(round(rng.normal(4.5 - .3 * late, .7)), 1, 5))))

o = pd.DataFrame(orders, columns=["order_id", "customer_id", "order_status", "order_purchase_timestamp",
                                  "order_delivered_customer_date", "order_estimated_delivery_date", "campaign_id"])
it = pd.DataFrame(items, columns=["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"])
# campaigns: spend = a channel-dependent fraction of attributed revenue (gives varied ROI)
a = o.dropna(subset=["campaign_id"]).merge(it.groupby("order_id").price.sum().rename("rev"), left_on="order_id", right_index=True)
camp = a.groupby("campaign_id").rev.sum().reset_index()
camp["channel"] = camp.campaign_id.str.split("-").str[0]
camp["month"] = camp.campaign_id.str.split("-", n=1).str[1]
mult = {"email": .06, "social": .30, "search": .18, "affiliate": .45}
camp["spend"] = (camp.rev * camp.channel.map(mult) * rng.uniform(.8, 1.2, len(camp))).round(2)

prods[["product_id", "product_category_name"]].to_csv(OUT / "products.csv", index=False)
o.to_csv(OUT / "orders.csv", index=False); it.to_csv(OUT / "order_items.csv", index=False)
pd.DataFrame(pays, columns=["order_id", "payment_type", "payment_value"]).to_csv(OUT / "payments.csv", index=False)
pd.DataFrame(revs, columns=["order_id", "review_score"]).to_csv(OUT / "reviews.csv", index=False)
pd.DataFrame(custs, columns=["customer_id", "customer_unique_id", "customer_state"]).to_csv(OUT / "customers.csv", index=False)
camp[["campaign_id", "channel", "month", "spend"]].to_csv(OUT / "campaigns.csv", index=False)
print(f"Generated {len(o):,} orders, {len(it):,} items -> {OUT}")
