"""Transactional incident log. A matching sample ID prevents accidental many-to-many joins."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

from .diagnostics import NODES

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (name VARCHAR(32) PRIMARY KEY);
CREATE TABLE IF NOT EXISTS system_metrics (
 id INTEGER PRIMARY KEY, device VARCHAR(32) NOT NULL REFERENCES devices(name),
 observed TIMESTAMP DEFAULT CURRENT_TIMESTAMP, cpu REAL, memory REAL, disk REAL);
CREATE TABLE IF NOT EXISTS network_metrics (
 sample INTEGER PRIMARY KEY REFERENCES system_metrics(id), latency REAL, loss REAL, jitter REAL, dns INTEGER, tcp REAL);
CREATE TABLE IF NOT EXISTS incidents (
 id INTEGER PRIMARY KEY, sample INTEGER UNIQUE REFERENCES system_metrics(id),
 issue VARCHAR(32) NOT NULL, state VARCHAR(32) NOT NULL, action VARCHAR(32),
 verification INTEGER REFERENCES system_metrics(id), created TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS by_device ON system_metrics(device, id);
CREATE TABLE IF NOT EXISTS approvals (
 incident INTEGER PRIMARY KEY REFERENCES incidents(id), thread TEXT UNIQUE NOT NULL);
"""
SUMMARY = """
WITH records AS (
 SELECT d.name, i.issue, i.state, s.cpu, n.latency
 FROM devices d JOIN system_metrics s ON d.name = s.device
 JOIN network_metrics n ON n.sample = s.id
 JOIN incidents i ON i.sample = s.id
)
SELECT name AS device, issue, COUNT(*) AS incidents,
 SUM(CASE WHEN state = 'verified' THEN 1 ELSE 0 END) AS verified,
 AVG(cpu) AS avg_cpu, AVG(latency) AS avg_ms
FROM records GROUP BY name, issue HAVING COUNT(*) > 0
ORDER BY incidents DESC, name, issue
"""
MEMORY = """
SELECT i.id, s.device, i.issue, i.action
FROM incidents i JOIN system_metrics s ON s.id=i.sample
WHERE i.state='verified' AND s.device=? AND i.issue=? ORDER BY i.id DESC LIMIT 3
"""


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(exist_ok=True, parents=True)
        self.path = self.directory / "history.sqlite3"
        with self.connect() as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT OR IGNORE INTO devices VALUES (?)", [(n,) for n in NODES])

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def sample(self, node, m):
        with self.connect() as db:
            result = db.execute(
                "INSERT INTO system_metrics(device,cpu,memory,disk) VALUES(?,?,?,?)",
                (node, m.get("cpu"), m.get("memory"), m.get("disk")),
            )
            db.execute(
                "INSERT INTO network_metrics VALUES(?,?,?,?,?,?)",
                (result.lastrowid, *(m.get(k) for k in ("latency", "loss", "jitter", "dns", "tcp"))),
            )
            return result.lastrowid

    def begin(self, sample, issue, action, thread=None):
        with self.connect() as db:
            state = "pending" if action else "review"
            incident = db.execute(
                "INSERT INTO incidents(sample,issue,state,action) VALUES(?,?,?,?)",
                (sample, issue, state, action),
            ).lastrowid
            if action and thread:
                db.execute("INSERT INTO approvals VALUES (?, ?)", (incident, thread))
            return incident

    def waiting(self):
        return self.query("""SELECT a.incident, a.thread, s.device
              FROM approvals a JOIN incidents i ON i.id=a.incident
              JOIN system_metrics s ON s.id=i.sample
              WHERE i.state='pending' ORDER BY a.incident DESC""")

    def claim(self, incident, thread):
        # Only one dashboard session may submit an answer for this interrupt.
        with self.connect() as db:
            return (
                db.execute(
                    """UPDATE incidents SET state='deciding'
                WHERE id=? AND state='pending'
                AND EXISTS (SELECT 1 FROM approvals WHERE incident=? AND thread=?)""",
                    (incident, incident, thread),
                ).rowcount
                == 1
            )

    def update(self, incident, state, verification=None):
        with self.connect() as db:
            db.execute(
                "UPDATE incidents SET state=?, verification=? WHERE id=?",
                (state, verification, incident),
            )
            db.execute("DELETE FROM approvals WHERE incident=?", (incident,))

    def query(self, sql=SUMMARY, params=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, params)]
