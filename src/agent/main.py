"""CLI: python src/agent/main.py "Which product category dropped in sales last month, and why?" """
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from graph import ask

if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or input("Ask a business question: ")
    r = ask(q)
    print("\n".join(r.get("log", [])))
    print("\n--- SQL ---\n" + r.get("sql", "")); 
    if "df" in r: print("\n--- RESULT ---\n" + r["df"].head(10).to_string(index=False))
    for f in r.get("followups", []): print("\n--- FOLLOW-UP ---\n" + f["df"].head(6).to_string(index=False))
    print("\n--- EXECUTIVE SUMMARY ---\n" + r["summary"]); print("\n--- ALERT ---\n" + str(r.get("email_status")))
