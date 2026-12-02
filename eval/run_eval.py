"""Tiny accuracy harness: python eval/run_eval.py  (emails go to outbox/ in dry-run)."""
import json, sys, pathlib
sys.path.insert(0, "src/agent"); sys.path.insert(0, "src")
from graph import ask
from agent.validator import validate

qs = json.loads(pathlib.Path("eval/questions.json").read_text()); ok = 0
for t in qs:
    if t.get("expect_blocked"):
        try: validate("DROP TABLE orders"); passed = False
        except ValueError: passed = True
    else:
        r = ask(t["q"]); df = r.get("df"); passed = df is not None and all(c in df.columns for c in t.get("must_contain", []))
        if passed and "expect_rows" in t: passed = len(df) == t["expect_rows"]
        if passed and "expect_first_value" in t: passed = str(df.iloc[0, 0]) == t["expect_first_value"]
    ok += passed; print(("PASS" if passed else "FAIL"), "-", t["q"])
print(f"\nAccuracy: {ok}/{len(qs)} = {ok/len(qs):.0%}")
