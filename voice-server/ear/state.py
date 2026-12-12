"""Durable state. Ambient rows and permanent, explicitly delegated work never mix."""

import json
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def now():
    return int(time.time())


class Store:
    def __init__(self, filename: Path, zone: str):
        self.zone = ZoneInfo(zone)
        filename.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(filename, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA secure_delete=ON;
          CREATE TABLE IF NOT EXISTS today(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, ts INTEGER, kind TEXT,
            text TEXT, analysed INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, title TEXT, status TEXT, rev INTEGER,
            result TEXT DEFAULT '', pending TEXT DEFAULT '', updated INTEGER, unread INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY, ts INTEGER);
          CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);
          CREATE TABLE IF NOT EXISTS suggestions(id TEXT PRIMARY KEY, day TEXT, text TEXT);
        """)
        self.purge()
        with self.db:
            # A process death between dispatch and receipt is not a license to retry an action.
            self.db.execute(
                "UPDATE jobs SET status='unknown' WHERE status IN ('running','stopping')"
            )

    def date(self):
        return datetime.now(self.zone).date().isoformat()

    def purge(self):
        with self.db:
            self.db.execute("DELETE FROM today WHERE day<>?", (self.date(),))
            self.db.execute("DELETE FROM suggestions WHERE day<>?", (self.date(),))
            self.db.execute("DELETE FROM seen WHERE ts < ?", (now() - 7 * 86400,))

    def clear(self):
        with self.db:
            self.db.execute("DELETE FROM today")
            self.db.execute("DELETE FROM suggestions")

    def suggestions(self):
        return dict(self.db.execute("SELECT id,text FROM suggestions WHERE day=?", (self.date(),)))

    def suggest(self, key, text):
        with self.db:
            if text:
                self.db.execute(
                    "INSERT OR REPLACE INTO suggestions VALUES(?,?,?)",
                    (key, self.date(), text),
                )
            else:
                self.db.execute("DELETE FROM suggestions WHERE id=?", (key,))

    def claim(self, key):
        with self.db:
            return (
                self.db.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (key, now())).rowcount
                == 1
            )

    def get(self, name):
        row = self.db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, name, value):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO settings VALUES (?,?)",
                (name, json.dumps(value)),
            )

    def log(self, kind, text):
        skip = kind != "ambient" or not self.get("ambient")
        with self.db:
            seq = self.db.execute(
                "INSERT INTO today(day,ts,kind,text,analysed) VALUES (?,?,?,?,?)",
                (self.date(), now(), kind, text, skip),
            ).lastrowid
        return dict(seq=seq, kind=kind, text=text, ts=now())

    def history(self, before=2**63 - 1, limit=80):
        rows = self.db.execute(
            """SELECT seq,ts,kind,text FROM today
               WHERE day=? AND seq<? ORDER BY seq DESC LIMIT ?""",
            (self.date(), before, limit),
        )
        return [dict(r) for r in rows][::-1]

    def unprocessed(self):
        return list(
            self.db.execute(
                """SELECT seq,text FROM today WHERE day=? AND
            kind='ambient' AND analysed=0 ORDER BY seq LIMIT 40""",
                (self.date(),),
            )
        )

    def recall(self, query, budget=8000):
        """Rank across the whole local day, then send bounded chronological excerpts."""
        rows = list(
            self.db.execute(
                """SELECT seq,ts,text FROM today
            WHERE day=? AND kind='ambient' ORDER BY seq""",
                (self.date(),),
            )
        )
        terms = set(re.findall(r"[a-z0-9]+", query.casefold()))
        terms.update(re.findall(r"(?=([一-鿿]{2}))", query))

        def score(i):
            return sum(t in rows[i]["text"].casefold() for t in terms), i

        chosen = {}
        for i in sorted(range(len(rows)), key=score, reverse=True):
            for j in (i, i - 1, i + 1):
                if j < 0 or j >= len(rows) or j in chosen or budget < 30:
                    continue
                row = rows[j]
                text = row["text"][:budget]
                chosen[j] = dict(
                    time=datetime.fromtimestamp(row["ts"], self.zone).strftime("%H:%M:%S"),
                    text=text,
                )
                budget -= len(text) + 30
            if budget < 30:
                break
        return [chosen[j] for j in sorted(chosen)]

    def mark_disconnected(self):
        with self.db:
            changed = self.db.execute(
                "UPDATE jobs SET status='unknown' WHERE status IN ('running','stopping') RETURNING *"
            )
            return [dict(row) for row in changed]

    def analysed(self, end):
        with self.db:
            self.db.execute("UPDATE today SET analysed=1 WHERE seq<=?", (end,))

    def jobs(self):
        return [
            dict(r) for r in self.db.execute("SELECT * FROM jobs ORDER BY updated DESC,rowid DESC")
        ]

    def job(self, ident):
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (ident,)).fetchone()
        return dict(row) if row else None

    def create(self, ident, text):
        with self.db:
            self.db.execute(
                "INSERT INTO jobs(id,title,rev,status,updated) VALUES(?,?,1,'running',?)",
                (ident, text, now()),
            )
        return self.job(ident)

    def change(self, ident, **fields):
        if not fields.keys() <= {"status", "rev", "result", "pending", "unread"}:
            raise ValueError("unknown job field")
        fields["updated"] = now()
        with self.db:
            self.db.execute(
                "UPDATE jobs SET " + ",".join(f"{k}=?" for k in fields) + " WHERE id=?",
                (*fields.values(), ident),
            )
        return self.job(ident)
