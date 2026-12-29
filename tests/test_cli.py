import json
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from flight_monitor import google_flights as gf, notifier
from flight_monitor.cli import main
from flight_monitor.config import load_baselines, load_watchlist, save_baselines, save_watchlist
from flight_monitor.storage import Storage

ROOT = Path(__file__).resolve().parents[1]


def test_add_list(tmp_path, capsys):
    config = ["--config", str(tmp_path / "w.yaml")]
    add = ["add", *config, "--id", "new", "--name", "东京", "--origins", "szx,hkg",
           "--destinations", "TYO", "--date-start", "2027-01-20", "--trip-type", "round-trip",
           "--stay-days", "5,7", "--nonstop-only", "--target-price", "2500"]
    assert main(add) == 0
    assert main(["list", *config]) == 0
    assert "东京" in capsys.readouterr().out
    watch, = load_watchlist(Path(config[1]))
    assert watch.origins == ["SZX", "HKG"] and watch.nonstop_only
    assert [r.return_date for r in watch.routes()] == ["2027-01-25", "2027-01-27"] * 2
    assert main(add) == 1
    assert len(load_watchlist(Path(config[1]))) == 1


@pytest.fixture
def args(tmp_path, watch):
    save_watchlist(tmp_path / "w.yaml", [watch])
    return ["check", "--config", str(tmp_path / "w.yaml"), "--db", str(tmp_path / "test.db"),
            "--baselines", str(ROOT / "baselines.yaml"), "--reports-dir", str(tmp_path / "reports"),
            "--delay", "0", "--max-dates", "1", "--json"]


def test_check(args, tmp_path, monkeypatch, page, entry, capsys):
    monkeypatch.setattr(gf, "fetch_flights_html", lambda q: page([entry(1300)]))
    assert main([*args, "--no-notify"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["offers"] == 2 and summary["status"] == "success"
    assert summary["watches"][0]["results"][1]["effective_price_cny"] == 1420
    latest = tmp_path / "reports/latest.md"
    report = latest.read_text()
    assert report == Path(summary["report"]).read_text()
    assert all(key in report for key in ("SZX", "HKG", "立即核价", "去哪儿", "Google Flights", "CZ0123", "1420"))
    assert main(["report", "--reports-dir", str(latest.parent)]) == 0
    assert capsys.readouterr().out == report
    db_path = tmp_path / "test.db"
    assert main(["history", "--watch-id", "winter", "--db", str(db_path), "--limit", "1"]) == 0
    assert "¥1300" in capsys.readouterr().out
    with closing(Storage(db_path)) as db:
        assert db.db.execute("SELECT COUNT(*) FROM insights").fetchone()[0] == 2
        assert db.db.execute("SELECT COUNT(*) FROM alert_history").fetchone()[0] == 0


def test_isolation(args, monkeypatch, page, entry, capsys):
    def fetch(query):
        if query.flight_data[0].from_airport.airport == "SZX":
            raise TimeoutError
        return page([entry(1600)])

    monkeypatch.setattr(gf.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(gf, "fetch_flights_html", fetch)
    assert main([*args, "--no-notify"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "partial" and summary["offers"] == 1
    assert "SZX" in summary["issues"][0]
    monkeypatch.setattr(gf, "fetch_flights_html", lambda q: "<html></html>")
    assert main([*args, "--no-notify"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "failed"


def test_delivery_cooldown(args, monkeypatch, page, entry):
    deliveries = []
    monkeypatch.setattr(gf, "fetch_flights_html", lambda q: page([entry(1300)]))
    monkeypatch.setattr(notifier, "notify", lambda title, body: deliveries.append(body) or len(deliveries) > 1)
    for _ in range(3):
        assert main(args) == 0
    assert len(deliveries) == 2
    assert "HKG" in deliveries[0] and "SZX" in deliveries[0]
    monkeypatch.setattr(gf, "fetch_flights_html", lambda q: page([entry(1250)]))
    assert main(args) == 0
    assert len(deliveries) == 3


@pytest.mark.parametrize("changes", [
    {"currency": "USD"}, {"max_stops": -1}, {"trip_type": "round-trip"},
    {"origins": ["bad"]}, {"ota_buffer_ratio": 0}, {"target_price_cny": -120},
    {"airport_transfer_cost_cny": {"SZX": -1}}, {"enabled": "false"},
])
def test_validation(tmp_path, watch, changes):
    with pytest.raises(ValueError):
        save_watchlist(tmp_path / "test.yaml", [replace(watch, **changes)])


def test_baseline_validation(tmp_path, bands):
    path = tmp_path / "b.yaml"
    save_baselines(path, bands)
    assert load_baselines(path) == bands
    path.write_text("regions: {east_asia: {low_cny: 50, typical_low_cny: 10, typical_high_cny: 30}}")
    with pytest.raises(ValueError):
        load_baselines(path)


def test_seed():
    w, a, b = load_watchlist(ROOT / "watchlist.yaml")
    assert len(list(w.routes())) == 24 and not a.enabled and not b.enabled


def test_add_preserves_templates(tmp_path):
    config = tmp_path / "watchlist.yaml"
    seed = (ROOT / "watchlist.yaml").read_text()
    config.write_text(seed)
    assert main(["add", "--config", str(config), "--id", "airport", "--name", "新航线",
                 "--origins", "SZX", "--destinations", "CAN", "--date-start", "2027-01-01"]) == 0
    assert config.read_text().startswith(seed)
    assert len(load_watchlist(config)) == 4


def test_no_matches(args, monkeypatch, page, entry, capsys):
    monkeypatch.setattr(gf, "fetch_flights_html", lambda query: page([entry(None)]))
    assert main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["offers"] == 0 and summary["alerts"] == 0
    assert "暂无可用报价" in Path(summary["report"]).read_text()


@pytest.mark.parametrize("changes", [
    {"redeye_start_hour": 24}, {"redeye_end_hour": -1}, {"redeye_override_ratio": 0},
    {"redeye_override_ratio": 1.1}, {"avoid_redeye": 1}, {"preferred_layover_cities": "青岛"},
    {"layover_play_min_hours": 25},
])
def test_night_validation(tmp_path, watch, changes):
    with pytest.raises(ValueError):
        save_watchlist(tmp_path / "test.yaml", [replace(watch, **changes)])


def test_alert_ignores_night(args, monkeypatch, leg, page, entry, tmp_path):
    from copy import deepcopy
    night = deepcopy(leg)
    night[8] = [1]
    deliveries = []
    monkeypatch.setattr(notifier, "notify", lambda title, body: deliveries.append(body) or True)
    monkeypatch.setattr(gf, "fetch_flights_html", lambda q: page([entry(999, [night]), entry(1350)]))
    assert main(args) == 0
    assert len(deliveries) == 1 and "1350" in deliveries[0] and "999" not in deliveries[0]
    assert (tmp_path / "reports/dashboard.html").exists()
    monkeypatch.setattr(gf, "fetch_flights_html", lambda q: page([entry(800, [night])]))
    assert main(args) == 0 and len(deliveries) == 1
