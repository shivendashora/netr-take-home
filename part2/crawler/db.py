"""SQLite storage for the QuickShelf crawl.

SQLite: one file, no server, built into Python, with real transactions.
A page and its task status are saved together, so a killed crawler never leaves half a page behind.
"""
import sqlite3
import threading

SCHEMA = """
-- One row per crawler run (lets us see which runs were killed).
CREATE TABLE IF NOT EXISTS runs (
    run_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'running',   -- running | finished | interrupted
    args        TEXT
);

-- Store and keyword lists from the API.
CREATE TABLE IF NOT EXISTS stores (
    store_id TEXT PRIMARY KEY, name TEXT, city TEXT, lat REAL, lng REAL, fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS keywords (
    keyword TEXT PRIMARY KEY, monthly_searches INTEGER, fetched_at TEXT
);

-- The to-do list: one row per page to fetch. This is how a restart knows where to continue.
CREATE TABLE IF NOT EXISTS tasks (
    store_id   TEXT NOT NULL,
    keyword    TEXT NOT NULL,
    day        TEXT NOT NULL,
    page       INTEGER NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
        -- pending | in_progress | done | failed_permanent | not_needed
    attempts   INTEGER NOT NULL DEFAULT 0,      -- tries so far (429s not counted)
    last_error TEXT,
    updated_at TEXT,
    PRIMARY KEY (store_id, keyword, day, page)
);
CREATE INDEX IF NOT EXISTS ix_tasks_status ON tasks(status, page);

-- Every HTTP call we made, good or bad, with its raw body.
CREATE TABLE IF NOT EXISTS attempts (
    attempt_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER,
    endpoint     TEXT NOT NULL,          -- search | stores | keywords
    store_id     TEXT, keyword TEXT, day TEXT, page INTEGER,
    started_at   TEXT NOT NULL,
    latency_ms   INTEGER,
    http_status  INTEGER,                -- empty for timeouts / connection errors
    outcome      TEXT NOT NULL,          -- ok | rate_limited | timeout | conn_error | http_5xx | http_4xx
                                         -- | soft_failure | wrong_store | mismatch | bad_shape
    detail       TEXT,
    retry_after  REAL,
    body         TEXT
);
CREATE INDEX IF NOT EXISTS ix_attempts_key ON attempts(store_id, keyword, day, page);

-- The accepted raw response for each page.
CREATE TABLE IF NOT EXISTS pages (
    store_id   TEXT NOT NULL, keyword TEXT NOT NULL, day TEXT NOT NULL, page INTEGER NOT NULL,
    total      INTEGER NOT NULL,
    has_next   INTEGER NOT NULL,
    n_results  INTEGER NOT NULL,
    attempt_id INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    raw_json   TEXT NOT NULL,
    PRIMARY KEY (store_id, keyword, day, page)
);

-- One row per search result, parsed from the accepted pages.
CREATE TABLE IF NOT EXISTS results (
    store_id   TEXT NOT NULL, keyword TEXT NOT NULL, day TEXT NOT NULL,
    position   INTEGER NOT NULL,
    page       INTEGER NOT NULL,
    product_id TEXT, title TEXT, brand TEXT,
    price      REAL, mrp REAL,
    in_stock   INTEGER NOT NULL,
    sponsored  INTEGER NOT NULL,
    PRIMARY KEY (store_id, keyword, day, position)
);
CREATE INDEX IF NOT EXISTS ix_results_brand ON results(brand, day);
"""


class DB:
    """One shared connection, guarded by a lock so worker threads take turns."""

    def __init__(self, path):
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            # WAL lets readers (the page) work while the crawler writes
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA busy_timeout=30000")
            self.conn.executescript(SCHEMA)

    def execute(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params)

    def query(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def tx(self):
        """Use as `with db.tx() as c:`. Everything inside is saved together, or not at all."""
        return _Tx(self)


class _Tx:
    """Starts a transaction on enter; commits on success, rolls back on error."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN IMMEDIATE")
        return self.db.conn

    def __exit__(self, exc_type, exc, tb):
        try:
            self.db.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db.lock.release()
        return False
