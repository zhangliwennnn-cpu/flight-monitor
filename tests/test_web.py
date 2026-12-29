import json
import re
import threading
import time
import urllib.error
import urllib.request
from argparse import Namespace
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from flight_monitor.config import save_baselines, save_watchlist
from flight_monitor.evaluator import evaluate, summarize
from flight_monitor.storage import Storage
from flight_monitor.web import build_dashboard, make_server, render_html


def _request(url: str, method: str = "GET", body: dict | None = None, origin: str | None = None, headers=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = dict(headers or {})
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
    assert "想去哪玩？直接搜机票" in html and "新加坡樟宜" in html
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


@contextmanager
def _server(tmp_path, watch, bands, public=False, share=False):
    args = Namespace(host="127.0.0.1", port=0, config=tmp_path / "watchlist.yaml",
                     baselines=tmp_path / "baselines.yaml", db=tmp_path / "data/prices.db",
                     perks=Path(__file__).resolve().parents[1] / "transit_perks.yaml",
                     reports_dir=tmp_path / "reports", no_notify=True, watch_id=None)
    if public:
        args.public_search_only = True
        args.share_watchlist = share
    save_watchlist(args.config, [watch, replace(watch, id="second")])
    save_baselines(args.baselines, bands)
    with make_server(args) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()

        def api(path, method="GET", body=None, origin=None, headers=None):
            code, text = _request(f"http://127.0.0.1:{server.server_port}/api/{path}", method, body, origin, headers)
            return code, json.loads(text)

        try:
            yield args, api
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def local_api(tmp_path, watch, bands):
    with _server(tmp_path, watch, bands) as server:
        yield server


@pytest.fixture
def guest_api(tmp_path, watch, bands, monkeypatch, snapshot):
    calls = []

    def fetch(self, route, item):
        calls.append(route)
        return replace(snapshot, route=route)

    monkeypatch.setattr("flight_monitor.web.Fetcher.fetch", fetch)
    with _server(tmp_path, watch, bands, public=True) as (args, api):
        yield args, api, calls


def _submit(api, body, total=1, **kwargs):
    code, response = api("search", "POST", body, **kwargs)
    assert code == 202
    job_id = response.pop("job_id")
    assert re.fullmatch("[0-9a-f]{32}", job_id)
    assert response == {"running": True, "total": total}
    return "search/status?job_id=" + job_id


def _finished(api, path):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        code, state = api(path)
        assert code == 200
        if not state["running"]:
            assert not state["error"]
            return state
        time.sleep(.01)
    pytest.fail("worker did not finish")


def test_airports(local_api):
    from flight_monitor.airports import city_label
    _, api = local_api
    code, catalog = api("airports")
    assert code == 200
    codes = {a["code"] for a in catalog}
    assert len(codes) == len(catalog) >= 65
    assert {"TYO", "NRT", "KIX", "SIN", "SZX", "HKG", "HRB"} <= codes
    assert city_label("SIN") == "新加坡 SIN" and city_label("ZZZ") == "ZZZ"
    assert api("dashboard")[1]["airports"] == build_dashboard([])["airports"] == catalog


SEARCH = dict(origins=["HKG", "SZX"], destinations=["SIN", "TYO"], trip_type="round-trip",
              stay_days=[5], date_start="2027-01-20", target_price_cny=2600)


def test_instant_search(local_api, monkeypatch, snapshot, connection):
    args, api = local_api
    Storage(args.db).close()
    files = [args.config, args.db]
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]
    started, release = threading.Event(), threading.Event()

    class FakeFetcher:
        def __init__(self, delay):
            assert delay == 0.4

        def fetch(self, route, item):
            assert item.id == "__instant__"
            if route.origin == "HKG" and route.destination == "TYO":
                started.set()
                assert release.wait(5)
                raise ValueError("模拟无响应")
            offer = connection(origin=route.origin)
            offer.legs[-1] = replace(offer.legs[-1], dest_code=route.destination)
            return replace(snapshot, route=route, offers=[offer])

    monkeypatch.setattr("flight_monitor.web.Fetcher", FakeFetcher)
    try:
        path = _submit(api, SEARCH, total=4)
        assert started.wait(3)
        state = api("search/status")[1]
        assert state["running"] and state["completed"] == 1 and state["total"] == 4
        assert "香港 HKG → 东京 TYO" in state["current"]
        assert api("search", "POST", SEARCH)[0] == 409
    finally:
        release.set()
    state = _finished(api, "search/status")
    assert api(path)[1] == state
    result = state["result"]
    assert state["completed"] == 4 and result["last_check"]
    assert result["issues"] == state["issues"] and len(state["issues"]) == 1
    assert result["watch"]["date_end"] == SEARCH["date_start"]
    offers = {(r["origin"], r["destination"]): o for o in result["offers"]
              for r in [result["routes"][o["route"]]]}
    assert offers["HKG", "SIN"]["total"] == 1420
    assert offers["SZX", "TYO"]["total"] == 1300
    assert all(o["stopover_playable"] and o["perks"] and o["reasons"] for o in offers.values())
    assert all(r["return_date"] == "2027-01-25" for r in result["routes"])
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in files] == before


def test_search_limits(local_api):
    args, api = local_api
    code, data = api("search", "POST", dict(SEARCH, date_end="2027-01-23"))
    assert code == 400 and "最多查询 12 组（当前 16 组）" in data["error"]
    for change in [dict(origins=[]), dict(destinations=["SIN", "BKK", "TYO", "KIX"]),
                   dict(stay_days=[]), dict(target_price_cny=-1), dict(nonstop_only=1)]:
        assert api("search", "POST", {**SEARCH, **change})[0] == 400
    assert api("search", "POST", SEARCH, "https://evil.example")[0] == 403
    assert not args.db.exists()


def test_delete_watch(local_api):
    _, api = local_api
    assert api("watches/winter", "DELETE", origin="https://evil.example")[0] == 403
    assert api("watches/winter", "DELETE") == (200, {"deleted": "winter"})
    assert api("watches/winter", "DELETE")[0] == 404
    assert [w["id"] for w in api("watches")[1]] == ["second"]
    assert api("watches/second", "DELETE")[0] == 200
    assert api("watches") == (200, [])


def test_single_watch_check(local_api, monkeypatch, snapshot):
    _, api = local_api
    calls = []

    def fetch(self, route, item):
        calls.append(item.id)
        return replace(snapshot, route=route)

    monkeypatch.setattr("flight_monitor.cli.Fetcher.fetch", fetch)
    assert api("check", "POST", {"watch_id": "second"})[0] == 202
    _finished(api, "status")
    assert calls == ["second", "second"]
    first, second = api("dashboard")[1]["watches"]
    assert first["last_check"] is None and second["offers"]
    assert api("check", "POST", {"watch_id": "unknown"})[0] == 404
    assert api("check", "POST")[0] == 202
    _finished(api, "status")
    assert calls[-4:] == ["winter", "winter", "second", "second"]


def test_one_way_search_without_storage(local_api, monkeypatch, snapshot):
    args, api = local_api
    args.config.unlink()
    monkeypatch.setattr("flight_monitor.web.Fetcher.fetch",
                        lambda self, route, item: replace(snapshot, route=route))
    body = dict(origins=["HKG"], destinations=["SIN"], date_start="2027-01-20", trip_type="one-way")
    _submit(api, body, total=1)
    result = _finished(api, "search/status")["result"]
    assert result["watch"]["airport_transfer_cost_cny"] == {}
    assert result["routes"][0]["return_date"] is None
    assert result["watch"]["name"] == "香港 → 新加坡 (01/20)"
    assert not args.db.exists() and not args.config.exists()


SINGLE = dict(SEARCH, origins=["HKG"], destinations=["SIN"])
TUNNEL = "friend-demo.trycloudflare.com"


def test_serve_flags():
    from flight_monitor.cli import parser
    defaults = parser().parse_args(["serve"])
    assert not defaults.public_search_only and not defaults.share_watchlist
    args = parser().parse_args(["serve", "--public-search-only", "--share-watchlist"])
    assert args.public_search_only and args.share_watchlist


def test_guest_private_dashboard(guest_api):
    args, api, _ = guest_api
    args.config.unlink()
    code, data = api("dashboard")
    assert code == 200
    assert (data["mode"], data["max_search_queries"]) == ("public-search", 8)
    assert (data["watches"], data["last_check"], data["issues"]) == ([], "", [])
    assert not args.db.exists()


@pytest.mark.parametrize("share", [False, True])
def test_guest_lockdown(tmp_path, watch, bands, share):
    with _server(tmp_path, watch, bands, public=True, share=share) as (args, api):
        before = args.config.read_bytes()
        data = api("dashboard")[1]
        assert data["mode"] == "public-search"
        assert [p["watch"]["id"] for p in data["watches"]] == ([watch.id, "second"] if share else [])
        for method, path in [("GET", "watches"), ("POST", "watches"), ("PUT", "watches/second"),
                             ("DELETE", "watches/second"), ("POST", "check")]:
            assert api(path, method) == (403, {"error": "访客模式下已禁用航线管理"})
        assert args.config.read_bytes() == before


def test_guest_tunnel_and_limits(guest_api):
    _, api, calls = guest_api
    headers = {"Host": TUNNEL}
    assert api("search", "POST", SINGLE, "https://evil.example", headers) == (403, {"error": "仅允许同源请求"})
    assert api("dashboard", headers={"Host": ""})[0] == 403
    assert api("dashboard", headers={"Host": "example.com/path"})[0] == 403
    assert api("search", "POST", dict(SEARCH, date_end="2027-01-22")) == (
        400, {"error": "访客模式单次最多查询 8 组（当前 12 组），请缩短日期范围（如选 1–3 天）"})
    path = _submit(api, dict(SEARCH, date_end="2027-01-21"), total=8,
                   headers=headers, origin="https://" + TUNNEL)
    assert _finished(api, path)["completed"] == len(calls) == 8
    for scheme in ("HTTP", "HTTPS"):
        _finished(api, _submit(api, SINGLE, headers=headers, origin=scheme + "://" + TUNNEL.upper()))


def test_admin_mode(local_api):
    _, api = local_api
    data = api("dashboard")[1]
    assert (data["mode"], data["max_search_queries"]) == ("admin", 12)
    assert api("dashboard", headers={"Host": TUNNEL})[0] == 403


def test_guest_jobs_and_cache(guest_api, monkeypatch):
    _, api, calls = guest_api
    now = 0
    monkeypatch.setattr("flight_monitor.web.monotonic", lambda: now)
    first = _submit(api, SINGLE)
    original = _finished(api, first)
    assert original["result"]["offers"] and len(calls) == 1
    now = 899
    second = _submit(api, dict(SINGLE, airport_transfer_cost_cny={"HKG": 200}))
    changed = _finished(api, second)
    assert first != second and len(calls) == 1
    assert changed["result"]["offers"][0]["total"] == original["result"]["offers"][0]["total"] + 200
    assert api(first)[1] == original
    assert api("search/status") == (200, dict(running=False, completed=0, total=0, current="",
                                               error=None, issues=[], result=None))
    for key in ("unknown", ""):
        assert api("search/status?job_id=" + key) == (404, {"error": "未找到查询任务"})
    now = 900
    _finished(api, _submit(api, SINGLE))
    assert len(calls) == 2
    for change in [dict(cabin="first"), dict(max_stops=2), dict(nonstop_only=True), dict(stay_days=[6])]:
        _finished(api, _submit(api, dict(SINGLE, **change)))
    assert len(calls) == 6


def test_guest_concurrency(guest_api, monkeypatch, snapshot):
    _, api, _ = guest_api
    release = threading.Event()
    calls = []

    def fetch(self, route, item):
        calls.append(route)
        assert release.wait(5)
        return replace(snapshot, route=route)

    monkeypatch.setattr("flight_monitor.web.Fetcher.fetch", fetch)
    try:
        paths = [_submit(api, SINGLE) for _ in range(2)]
        assert all(api(path)[1]["running"] for path in paths)
        assert not api("search/status")[1]["running"]
        assert api("search", "POST", SINGLE) == (429, {"error": "当前查票人数较多，请几秒后再试"})
    finally:
        release.set()
    for path in paths:
        assert _finished(api, path)["result"]["offers"]
    assert len(calls) == 1


def test_guest_rate_limit_and_job_eviction(guest_api, monkeypatch):
    _, api, _ = guest_api
    now = 0
    monkeypatch.setattr("flight_monitor.web.monotonic", lambda: now)
    paths = []
    for ip in range(1, 4):
        for n in range(10):
            headers = {"CF-Connecting-IP": f"192.0.2.{ip}", "X-Forwarded-For": f"192.0.2.{n + 10}"}
            paths.append(_submit(api, SINGLE, headers=headers))
            _finished(api, paths[-1])
        assert api("search", "POST", SINGLE, headers=headers) == (429, {"error": "查询过于频繁，请稍后再试"})
    now = 599
    forwarded = {"X-Forwarded-For": "192.0.2.1, 192.0.2.10"}
    assert api("search", "POST", SINGLE, headers=forwarded)[0] == 429
    now = 600
    for _ in range(3):
        _finished(api, _submit(api, SINGLE, headers=forwarded))
    assert api(paths[0])[0] == 404 and api(paths[1])[0] == 200


def test_guest_fetch_failure_is_private_and_retriable(guest_api, monkeypatch, snapshot):
    _, api, _ = guest_api
    calls = []

    def fetch(self, route, item):
        calls.append(route)
        if len(calls) == 1:
            raise OSError("/private/example")
        return replace(snapshot, route=route)

    monkeypatch.setattr("flight_monitor.web.Fetcher.fetch", fetch)
    state = _finished(api, _submit(api, SINGLE))
    assert state["issues"] and "/private/example" not in str(state)
    assert _finished(api, _submit(api, SINGLE))["result"]["offers"]
    assert len(calls) == 2


def test_route_cache_capacity(watch, snapshot):
    from unittest.mock import Mock
    from flight_monitor.web import _RouteCache

    cache = _RouteCache()
    fetcher = Mock()
    fetcher.fetch.return_value = snapshot
    routes = [replace(snapshot.route, depart_date=f"2027-{i // 28 + 1:02}-{i % 28 + 1:02}") for i in range(201)]
    for route in routes:
        cache.fetch(fetcher, route, watch)
    cache.fetch(fetcher, routes[1], watch)
    assert fetcher.fetch.call_count == 201
    cache.fetch(fetcher, routes[0], watch)
    assert fetcher.fetch.call_count == 202
