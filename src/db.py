"""Single place for DB access. Swap to PostgreSQL by changing connect()
(e.g. psycopg2) and the date functions in sql/kpis.sql."""
import os, sqlite3, pandas as pd
from dotenv import load_dotenv
load_dotenv()
DB_PATH = os.getenv("DB_PATH", "data/olist.db")

def connect(readonly=True):
    if readonly:  # enforced by SQLite itself, not just by the validator
        return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    return sqlite3.connect(DB_PATH)

def query(sql, params=()):
    con = connect()
    try:
        return pd.read_sql_query(sql, con, params=params)
    finally:
        con.close()
