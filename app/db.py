import json, sqlite3, threading
from . import config

LOCK = threading.RLock()
_conn = None
JSON_COLS = ("case_json", "hidden_json", "planted_json", "trace_json", "graph_json", "narrative_json",
             "attribution_json", "verified_json")

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, created_at TEXT, round INTEGER,
  case_json TEXT, hidden_json TEXT, planted_json TEXT, trace_json TEXT, graph_json TEXT,
  decision TEXT, proposed TEXT, mandated INTEGER, confidence REAL, raw_conf REAL,
  prev_hash TEXT, hash TEXT, narrative_json TEXT, rerun_of TEXT,
  outcome TEXT, outcome_at TEXT, correct INTEGER, attribution_json TEXT, verified_json TEXT);
CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY, alpha REAL, beta REAL, prior REAL, n INTEGER);
CREATE TABLE IF NOT EXISTS trust_history(id INTEGER PRIMARY KEY AUTOINCREMENT, step INTEGER, label TEXT,
  source TEXT, mean REAL, alpha REAL, beta REAL);
CREATE TABLE IF NOT EXISTS params(key TEXT PRIMARY KEY, value TEXT);
"""


def conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        _conn.commit()
    return _conn


def q(sql, args=()):
    with LOCK:
        rows = conn().execute(sql, args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for c in JSON_COLS:
            if c in d and d[c] is not None:
                d[c] = json.loads(d[c])
        out.append(d)
    return out


def x(sql, args=()):
    with LOCK:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


def get_param(key, default=None):
    r = q("SELECT value FROM params WHERE key=?", (key,))
    return json.loads(r[0]["value"]) if r else default


def set_param(key, value):
    x("INSERT INTO params(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
      (key, json.dumps(value)))


def wipe():
    with LOCK:
        c = conn()
        for t in ("decisions", "sources", "trust_history", "params"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM sqlite_sequence")
        c.commit()
