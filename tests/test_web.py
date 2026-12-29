import json
import threading
import urllib.error
import urllib.request
from argparse import Namespace
from datetime import date
from pathlib import Path

from flight_monitor.config import save_baselines, save_watchlist
from flight_monitor.evaluator import evaluate, summarize
from flight_monitor.models import Band, WatchItem
from flight_monitor.storage import Storage
from flight_monitor.web import build_dashboard, make_server, render_html


def _request(url: str, method: str = "GET", body: dict | None = None, origin: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if origin is not None:
        headers["Origin"] = origin
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_render_html_embeds_payload_safely(watch, snapshot, bands):
    summary = summarize(watch, evaluate(watch, snapshot, bands))
    payload = build_dashboard([summary], "2026-12-28T17:00:00+08:00", [])
    html = render_html(payload)
    assert "<!doctype html>" in html
    assert "机票价格监控台" in html
    assert "/*DATA*/" not in html
    assert "/*STYLE*/" not in html
    assert "/*SCRIPT*/" not in html
    assert watch.id in html


def test_http_server_endpoints(tmp_path: Path, watch, snapshot, bands):
    cfg = tmp_path / "watchlist.yaml"
    base = tmp_path / "baselines.yaml"
    db_path = tmp_path / "data" / "prices.db"
    reports = tmp_path / "reports"
    perks_path = Path(__file__).resolve().parents[1] / "transit_perks.yaml"

    save_watchlist(cfg, [watch])
    save_baselines(base, bands)
    db = Storage(db_path)
    run_id = db.start_run()
    db.record(run_id, watch.id, snapshot)
    db.finish_run(run_id, "success", json.dumps({"watch_ids": [watch.id], "issues": []}))
    db.close()

    args = Namespace(
        host="127.0.0.1", port=0, no_open=True, config=cfg, baselines=base,
        perks=perks_path, db=db_path, reports_dir=reports, no_notify=True, watch_id=None,
    )
    server = make_server(args)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        code, body = _request(base_url + "/")
        assert code == 200 and "机票价格监控台" in body

        code, body = _request(base_url + "/api/dashboard")
        assert code == 200
        dash = json.loads(body)
        assert len(dash["watches"]) == 1
        assert dash["watches"][0]["watch"]["id"] == watch.id
        assert len(dash["watches"][0]["offers"]) >= 1

        code, body = _request(base_url + "/api/watches")
        assert code == 200 and json.loads(body)[0]["id"] == watch.id

        code, body = _request(base_url + "/api/status")
        assert code == 200 and json.loads(body)["running"] is False

        # Cross-origin POST rejected
        code, _ = _request(base_url + "/api/watches", "POST", {"id": "bad"}, origin="http://evil.example")
        assert code == 403

        # Same-origin POST adds watch
        new_watch = {
            "id": "tokyo-may",
            "name": "五一东京",
            "origins": ["SZX", "HKG"],
            "destinations": ["TYO"],
            "date_start": "2027-05-01",
            "date_end": "2027-05-03",
            "trip_type": "round-trip",
            "stay_days": [5],
            "target_price_cny": 2600,
        }
        code, body = _request(base_url + "/api/watches", "POST", new_watch, origin=base_url)
        assert code == 201 and json.loads(body)["id"] == "tokyo-may"

        # Same-origin PUT updates watch
        code, body = _request(base_url + "/api/watches/tokyo-may", "PUT", {"target_price_cny": 2400}, origin=base_url)
        assert code == 200 and json.loads(body)["target_price_cny"] == 2400
    finally:
        server.shutdown()
        server.server_close()
