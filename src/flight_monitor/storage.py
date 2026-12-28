import json
import sqlite3
from dataclasses import astuple
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import Alert, EvaluationResult, Route, RouteSnapshot

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS runs(
 id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT, status TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS offers(
 id INTEGER PRIMARY KEY, run_id INTEGER REFERENCES runs(id), watch_id TEXT,
 origin TEXT, destination TEXT, depart_date TEXT, return_date TEXT,
 airlines TEXT, flight_numbers TEXT, stops INTEGER, duration_minutes INTEGER,
 departure_time TEXT, arrival_time TEXT, price_cny REAL, currency TEXT,
 is_best INTEGER, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS insights(
 id INTEGER PRIMARY KEY, run_id INTEGER REFERENCES runs(id), watch_id TEXT,
 origin TEXT, destination TEXT, depart_date TEXT, return_date TEXT,
 typical_low_cny REAL, typical_high_cny REAL, history_min_cny REAL, history_max_cny REAL,
 history_avg_cny REAL, history_count INTEGER, price_level TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS alert_history(
 id INTEGER PRIMARY KEY, watch_id TEXT, origin TEXT, destination TEXT, depart_date TEXT,
 return_date TEXT, tier TEXT, price_cny REAL, message TEXT, alerted_at TEXT);
CREATE INDEX IF NOT EXISTS route_prices ON offers(
 watch_id, origin, destination, depart_date, return_date, fetched_at, price_cny);
CREATE INDEX IF NOT EXISTS latest_alert ON alert_history(
 watch_id, origin, destination, depart_date, return_date, alerted_at);
"""
MATCH = "watch_id=? AND origin=? AND destination=? AND depart_date=? AND return_date IS ?"


def _stamp(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(UTC).isoformat()


class Storage:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def start_run(self) -> int:
        with self.db:
            cursor = self.db.execute("INSERT INTO runs(started_at,status) VALUES (?, 'running')", (_stamp(),))
            assert cursor.lastrowid is not None
            return cursor.lastrowid

    def finish_run(self, run: int, status: str, summary: str) -> None:
        with self.db:
            self.db.execute("UPDATE runs SET finished_at=?,status=?,summary=? WHERE id=?",
                            (_stamp(), status, summary, run))

    def record(self, run: int, watch: str, snapshot: RouteSnapshot, now: datetime | None = None) -> None:
        key = (run, watch, *astuple(snapshot.route))
        ts = _stamp(now)
        i = snapshot.insights
        with self.db:
            self.db.executemany(
                "INSERT INTO offers VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [(*key, json.dumps(o.airlines, ensure_ascii=False), json.dumps(o.flight_numbers),
                  o.stops, o.total_duration_minutes, o.legs[0].departure, o.legs[-1].arrival,
                  o.price_cny, "CNY", o.is_best, ts) for o in snapshot.offers],
            )
            self.db.execute(
                "INSERT INTO insights VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (*key, i.typical_low, i.typical_high, i.history_min, i.history_max,
                 i.history_avg, i.history_count, i.google_price_level, ts),
            )

    def average_7d(self, watch: str, route: Route, now: datetime | None = None) -> float | None:
        end = now or datetime.now(UTC)
        return self.db.execute(
            f"""SELECT AVG(fare) FROM (SELECT MIN(price_cny) AS fare FROM offers
                WHERE {MATCH} AND fetched_at BETWEEN ? AND ? GROUP BY run_id)""",
            (watch, *astuple(route), _stamp(end - timedelta(days=7)), _stamp(end)),
        ).fetchone()[0]

    def tracked_min(self, watch: str, route: Route) -> float | None:
        return self.db.execute(f"SELECT MIN(price_cny) FROM offers WHERE {MATCH}",
                               (watch, *astuple(route))).fetchone()[0]

    def last_alert(self, watch: str, route: Route) -> Alert | None:
        row = self.db.execute(
            f"SELECT * FROM alert_history WHERE {MATCH} ORDER BY alerted_at DESC,id DESC LIMIT 1",
            (watch, *astuple(route)),
        ).fetchone()
        return Alert(row["tier"], row["price_cny"], datetime.fromisoformat(row["alerted_at"])) if row else None

    def record_alert(self, watch: str, result: EvaluationResult, message: str,
                     now: datetime | None = None) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO alert_history VALUES(NULL,?,?,?,?,?,?,?,?,?)",
                (watch, *astuple(result.route), result.tier, result.offer.price_cny, message, _stamp(now)),
            )

    def history(self, watch: str, limit: int) -> list[sqlite3.Row]:
        return self.db.execute(
            """SELECT fetched_at,origin,destination,depart_date,return_date,MIN(price_cny) AS price
               FROM offers WHERE watch_id=? GROUP BY run_id,origin,destination,depart_date,return_date
               ORDER BY fetched_at DESC,price LIMIT ?""", (watch, limit),
        ).fetchall()
