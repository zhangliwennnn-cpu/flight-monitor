from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from flight_monitor.evaluator import evaluate
from flight_monitor.models import PriceInsights
from flight_monitor.storage import Storage


def test_roundtrip(tmp_path, watch, snapshot, bands):
    now = datetime.now(UTC)
    path = tmp_path / "data" / "prices.db"
    snapshot.insights = PriceInsights(1500, 2000, history_min=1200, history_max=2200,
                                      history_avg=1650, history_count=60, google_price_level="low")
    with closing(Storage(path)) as db:
        assert db.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.average_7d(watch.id, snapshot.route) is None
        for age, price in [(8, 900), (7, 1500), (1, 1350)]:
            run = db.start_run()
            snapshot.offers[0].price_cny = price
            db.record(run, watch.id, snapshot, now - timedelta(days=age))
            db.finish_run(run, "success", "ok")
        result = evaluate(watch, snapshot, bands)[0]
        db.record_alert(watch.id, result, "提醒", now)
    with closing(Storage(path)) as db:
        assert db.db.execute("SELECT count(*) FROM runs WHERE finished_at IS NOT NULL").fetchone()[0] == 3
        assert db.db.execute("SELECT count(*) FROM offers").fetchone()[0] == 6
        row = db.db.execute("SELECT * FROM insights").fetchone()
        assert row["history_count"] == 60 and row["price_level"] == "low" and row["typical_low_cny"] == 1500
        assert db.average_7d(watch.id, snapshot.route, now) == 1425
        assert db.tracked_min(watch.id, snapshot.route) == 900
        assert db.tracked_min("different", snapshot.route) is None
        assert db.last_alert(watch.id, snapshot.route).alerted_at == now
        back = replace(snapshot.route, return_date="2027-01-27")
        assert db.last_alert(watch.id, back) is None
        assert db.tracked_min(watch.id, back) is None
        assert db.history(watch.id, 1)[0]["price"] == 1350
