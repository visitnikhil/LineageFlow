"""Isolated snapshots. No user-supplied filenames are used as paths."""
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from flask import session

TTL = 86400


class SQLiteRepository:
    name = "SQLite"

    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS lf_snapshots (
                workspace TEXT PRIMARY KEY, expires INTEGER NOT NULL, payload TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS lf_expiry ON lf_snapshots(expires)")
            db.execute("DELETE FROM lf_snapshots WHERE expires<=?", (time.time(),))

    def snapshot(self):
        with closing(self.connect()) as db, db:
            now = time.time()
            if db.execute("SELECT 1 FROM lf_snapshots WHERE expires<=? LIMIT 1", (now,)).fetchone():
                db.execute("DELETE FROM lf_snapshots WHERE expires<=?", (now,))
            row = db.execute("SELECT payload FROM lf_snapshots WHERE workspace=? AND expires>?",
                             (session["workspace"], now)).fetchone()
            return json.loads(row[0]) if row else (None, None, [])

    def replace(self, filename, sheet, rows):
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO lf_snapshots VALUES (?, ?, ?)",
                       (session["workspace"], time.time() + TTL, json.dumps([filename, sheet, rows])))

    def remove_active(self):
        with closing(self.connect()) as db, db:
            return bool(db.execute("DELETE FROM lf_snapshots WHERE workspace=?",
                                   (session["workspace"],)).rowcount)


class OracleRepository:
    name = "Oracle"

    def connect(self):
        import oracledb
        return oracledb.connect(user=os.environ["ORACLE_USER"], password=os.environ["ORACLE_PASSWORD"],
                                dsn=os.environ["ORACLE_DSN"])

    def initialize(self):
        import oracledb
        with self.connect() as db, db.cursor() as cur:
            try:
                cur.execute("""CREATE TABLE LF_SNAPSHOTS (
                    WORKSPACE VARCHAR2(64) PRIMARY KEY, EXPIRES NUMBER NOT NULL, PAYLOAD CLOB NOT NULL)""")
            except oracledb.DatabaseError as exc:
                if exc.args[0].code != 955:
                    raise
            cur.execute("DELETE FROM LF_SNAPSHOTS WHERE EXPIRES<=:1", [time.time()])
            db.commit()

    def snapshot(self):
        with self.connect() as db, db.cursor() as cur:
            now = time.time()
            cur.execute("DELETE FROM LF_SNAPSHOTS WHERE EXPIRES<=:1", [now])
            db.commit()
            cur.execute("SELECT PAYLOAD FROM LF_SNAPSHOTS WHERE WORKSPACE=:1 AND EXPIRES>:2",
                        [session["workspace"], now])
            row = cur.fetchone()
            if not row:
                return None, None, []
            return json.loads(row[0].read() if hasattr(row[0], "read") else row[0])

    def replace(self, filename, sheet, rows):
        import oracledb
        with self.connect() as db, db.cursor() as cur:
            cur.setinputsizes(wid=64, deadline=oracledb.DB_TYPE_NUMBER, data=oracledb.DB_TYPE_CLOB)
            cur.execute("""MERGE INTO LF_SNAPSHOTS t USING (SELECT :wid AS id FROM dual) s
                ON (t.WORKSPACE = s.id)
                WHEN MATCHED THEN UPDATE SET t.EXPIRES=:deadline, t.PAYLOAD=:data
                WHEN NOT MATCHED THEN INSERT (WORKSPACE,EXPIRES,PAYLOAD) VALUES (s.id,:deadline,:data)""",
                        wid=session["workspace"], deadline=time.time() + TTL, data=json.dumps([filename, sheet, rows]))
            db.commit()

    def remove_active(self):
        with self.connect() as db, db.cursor() as cur:
            cur.execute("DELETE FROM LF_SNAPSHOTS WHERE WORKSPACE=:1", [session["workspace"]])
            removed = bool(cur.rowcount)
            db.commit()
            return removed


def configured_repository():
    backend = os.getenv("LF_BACKEND", "sqlite").lower()
    if backend == "oracle":
        repo = OracleRepository()
    elif backend == "sqlite":
        repo = SQLiteRepository(os.getenv("LF_PATH", "instance/lineageflow.db"))
    else:
        raise ValueError("LF_BACKEND must be sqlite or oracle")
    repo.initialize()
    return repo
