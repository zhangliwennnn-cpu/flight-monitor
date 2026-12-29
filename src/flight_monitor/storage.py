import json
import sqlite3
from dataclasses import asdict, astuple
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import FlightOffer, FlightLeg, PriceInsights, Alert, EvaluationResult, Route, RouteSnapshot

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
        additions = {
            "offers": {"layovers_json": "TEXT", "is_redeye": "INTEGER", "perks_json": "TEXT", "legs_json": "TEXT"},
            "insights": {"history_json": "TEXT", "prior_average": "REAL", "prior_minimum": "REAL"},
        }
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for table, fields in additions.items():
                existing = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
                for name, kind in fields.items():
                    if name not in existing:
                        self.db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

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

    def record(self, run: int, watch: str, snapshot: RouteSnapshot, now: datetime | None = None,
               *, average: float | None = None, minimum: float | None = None) -> None:
        key = (run, watch, *astuple(snapshot.route))
        ts = _stamp(now)
        i = snapshot.insights
        with self.db:
            self.db.executemany(
                """INSERT INTO offers(run_id,watch_id,origin,destination,depart_date,return_date,
                airlines,flight_numbers,stops,duration_minutes,departure_time,arrival_time,price_cny,
                currency,is_best,fetched_at,layovers_json,is_redeye,perks_json,legs_json)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [(*key, json.dumps(o.airlines, ensure_ascii=False), json.dumps(o.flight_numbers),
                  o.stops, o.total_duration_minutes, o.legs[0].departure, o.legs[-1].arrival,
                  o.price_cny, "CNY", o.is_best, ts,
                  json.dumps([asdict(x) for x in o.layovers], ensure_ascii=False), o.is_redeye,
                  json.dumps([asdict(x) for x in o.perks], ensure_ascii=False),
                  json.dumps([asdict(x) for x in o.legs], ensure_ascii=False)) for o in snapshot.offers],
            )
            self.db.execute(
                """INSERT INTO insights(run_id,watch_id,origin,destination,depart_date,return_date,
                typical_low_cny,typical_high_cny,history_min_cny,history_max_cny,history_avg_cny,
                history_count,price_level,fetched_at,history_json,prior_average,prior_minimum)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*key, i.typical_low, i.typical_high, i.history_min, i.history_max,
                 i.history_avg, i.history_count, i.google_price_level, ts,
                 json.dumps(i.history_points), average, minimum),
            )

    def snapshots(self, run: int, watch: str):
        for row in self.db.execute("SELECT * FROM insights WHERE run_id=? AND watch_id=?", (run, watch)):
            route = Route(row["origin"], row["destination"], row["depart_date"], row["return_date"])
            info = PriceInsights(row["typical_low_cny"], row["typical_high_cny"],
                                 [tuple(p) for p in json.loads(row["history_json"] or "[]")],
                                 row["history_min_cny"], row["history_max_cny"], row["history_avg_cny"],
                                 row["history_count"], row["price_level"])
            offers = [_restore(o) for o in self.db.execute(
                f"SELECT * FROM offers WHERE run_id=? AND {MATCH}", (run, watch, *astuple(route)))]
            yield RouteSnapshot(route, offers, info), row["prior_average"], row["prior_minimum"]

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


def _restore(row: sqlite3.Row) -> FlightOffer:
    offer = FlightOffer(json.loads(row["airlines"]), [], row["price_cny"],
                        row["duration_minutes"], bool(row["is_best"]))
    if row["legs_json"]:
        for raw in json.loads(row["legs_json"]):
            for field in ("dep_time", "arr_time"):
                raw[field] = tuple(raw[field])
            offer.legs.append(FlightLeg(**raw))
    else:
        dep, arr = map(datetime.fromisoformat, (row["departure_time"], row["arrival_time"]))
        offer.legacy_numbers = json.loads(row["flight_numbers"])
        offer.legacy_stops = row["stops"]
        offer.legs.append(FlightLeg(row["origin"], "", row["destination"], "",
                                    dep.date().isoformat(), (dep.hour, dep.minute),
                                    arr.date().isoformat(), (arr.hour, arr.minute),
                                    row["duration_minutes"], "", "", "", ""))
    return offer
