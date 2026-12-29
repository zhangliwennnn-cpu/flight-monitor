"""One presentation model for the offline export and local HTTP server."""
import json
import re
import secrets
import sqlite3
import threading
import webbrowser
from argparse import Namespace
from collections import OrderedDict, deque
from concurrent.futures import Future
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, unquote, urlsplit

import yaml

from .airports import AIRPORT_CATALOG, CITIES, city_label
from .config import _watch, add_watch, delete_watch, load_baselines, load_watchlist, save_watchlist
from .deeplinks import links
from .evaluator import evaluate, summarize
from .google_flights import Fetcher
from .models import WatchItem, WatchSummary
from .perks import load_perks
from .storage import Storage

ASSETS = Path(__file__).with_name("web_assets")


def _panel(summary: WatchSummary) -> dict:
    rows, routes = [], {}
    indices = {}
    ordered = sorted(summary.results, key=lambda r: (
        r.redeye_penalized, r.effective_price_cny, r.offer.stops, r.offer.total_duration_minutes))
    for r in ordered:
        o = r.offer
        first, last = o.legs[0], o.legs[-1]
        indices[id(r)] = len(rows)
        if r.route not in routes:
            routes[r.route] = dict(**asdict(r.route), insights=asdict(r.insights), links=links(r.route),
                                   index=len(routes), current=o.price_cny)
        item = routes[r.route]
        item["current"] = min(item["current"], o.price_cny)
        rows.append(dict(
            route=item["index"], airlines=o.airlines or sorted({leg.airline_name or leg.carrier_code for leg in o.legs}),
            numbers=o.flight_numbers, price=o.price_cny, total=r.effective_price_cny,
            duration=o.total_duration_minutes, stops=o.stops, departure=first.departure, arrival=last.arrival,
            offset=(date.fromisoformat(last.arr_date) - date.fromisoformat(first.dep_date)).days,
            layovers=[asdict(x) for x in o.layovers], perks=[asdict(x) for x in r.perks],
            tier=r.tier, reasons=r.reasons, is_redeye=r.is_redeye, redeye_reason=r.redeye_reason,
            redeye_override=r.redeye_override, redeye_penalized=r.redeye_penalized,
            stopover_playable=r.stopover_playable, stopover_summary=r.stopover_summary,
            preferred_stopover=r.preferred_stopover))
    return dict(watch=asdict(summary.watch), offers=rows, routes=list(routes.values()),
                nonstop=indices.get(id(summary.nonstop)), best_stopover=indices.get(id(summary.best_stopover)),
                comparison=[indices[id(r)] for r in summary.comparison.options] if summary.comparison else [])


def build_dashboard(summaries: list[WatchSummary], stamp=None, issues=None) -> dict:
    return dict(airports=AIRPORT_CATALOG, last_check=stamp, issues=issues or [], watches=[_panel(s) for s in summaries])


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, default=str, allow_nan=False, separators=(",", ":"))


def render_html(payload: dict | None = None) -> str:
    def read(name):
        return (ASSETS / name).read_text(encoding="utf-8")
    return (read("index.html").replace("/*STYLE*/", read("style.css"))
            .replace("/*SCRIPT*/", read("app.js")).replace("/*DATA*/", _json(payload).replace("<", r"\u003c")))


def dashboard(args) -> dict:
    public_only = bool(getattr(args, "public_search_only", False))
    share_watchlist = bool(getattr(args, "share_watchlist", False))
    data = dict(airports=AIRPORT_CATALOG, mode="public-search" if public_only else "admin",
                max_search_queries=8 if public_only else 12, watches=[], last_check="", issues=[])
    if public_only and not share_watchlist:
        return data
    watches = load_watchlist(args.config)
    bands, rules = load_baselines(args.baselines), load_perks(args.perks)
    panels = []
    with closing(Storage(args.db)) as db:
        runs = db.db.execute("SELECT * FROM runs WHERE finished_at IS NOT NULL ORDER BY id DESC")
        recent = {}
        for run in runs:
            try:
                info = json.loads(run["summary"] or "{}")
            except ValueError:
                info = {}
            ids = info.get("watch_ids") if isinstance(info, dict) else None
            if not ids:
                ids = [r[0] for r in db.db.execute("SELECT DISTINCT watch_id FROM insights WHERE run_id=?", (run["id"],))]
            for key in ids:
                recent.setdefault(key, (run, info.get("issues", []) if isinstance(info, dict) else []))
            if all(w.id in recent for w in watches if w.enabled):
                break
        for w in watches:
            if not w.enabled:
                continue
            run, issues = recent.get(w.id, (None, []))
            results = []
            if run:
                for snap, avg, low in db.snapshots(run["id"], w.id):
                    r = snap.route
                    departure = date.fromisoformat(r.depart_date)
                    stay = (date.fromisoformat(r.return_date) - departure).days if r.return_date else None
                    if (r.origin in w.origins and r.destination in w.destinations
                            and w.date_start <= departure <= w.date_end and stay in (w.stay_days or [None])):
                        results.extend(evaluate(w, snap, bands, avg, low, rules))
            panel = _panel(summarize(w, results))
            panel.update(last_check=run["finished_at"] if run else None,
                         issues=[s for s in issues if s.startswith(w.id + " ")])
            panels.append(panel)
    data.update(watches=panels, last_check=max((p["last_check"] or "" for p in panels), default=""))
    return data


def _instant(raw: dict, public_only=False) -> WatchItem:
    for key in ("origins", "destinations"):
        if not isinstance(raw.get(key), list) or not 1 <= len(raw[key]) <= 3:
            raise ValueError("出发地和目的地各选 1–3 个机场")
    for key in ("date_start", "date_end"):
        if key in raw and (not isinstance(raw[key], str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw[key])):
            raise ValueError("日期格式应为 YYYY-MM-DD")
    if raw.get("trip_type") not in ("one-way", "round-trip"):
        raise ValueError("请选择单程或往返")
    item = _watch({**raw, "id": "__instant__", "name": "实时搜索"})
    hubs = {"SZX", "HKG"}
    if "airport_transfer_cost_cny" not in raw and hubs <= set(item.origins + item.destinations):
        item.airport_transfer_cost_cny = {"SZX": 0, "HKG": 120}

    def cities(codes):
        return "深港" if set(codes) == hubs else "/".join(CITIES.get(c, c) for c in codes)

    arrow = "⇄" if item.stay_days else "→"
    dates = item.date_start.strftime("%m/%d")
    if item.date_end != item.date_start:
        dates += item.date_end.strftime("–%m/%d")
    item.name = f"{cities(item.origins)} {arrow} {cities(item.destinations)} ({dates})"
    days = (item.date_end - item.date_start).days + 1
    count = days * len(item.origins) * len(item.destinations) * (len(item.stay_days) or 1)
    if public_only and count > 8:
        raise ValueError(f"访客模式单次最多查询 8 组（当前 {count} 组），请缩短日期范围（如选 1–3 天）")
    if count > 12:
        raise ValueError(f"即时查价单次最多查询 12 组（当前 {count} 组），请缩短日期范围（如选 1–4 天）或先加入长期监控")
    return item


def _idle():
    return dict(running=False, completed=0, total=0, current="", error=None, issues=[], result=None)


def _client_ip(headers, fallback):
    for value in (headers.get("CF-Connecting-IP", ""), headers.get("X-Forwarded-For", "").split(",")[0]):
        try:
            return str(ip_address(value.strip()))
        except ValueError:
            continue
    return fallback


class _RouteCache:
    """Share in-flight fetches without blocking unrelated routes."""
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = OrderedDict()
        self.pending = {}

    def fetch(self, fetcher, route, item):
        key = (route.origin, route.destination, route.depart_date, route.return_date,
               item.trip_type, item.cabin, item.max_stops, item.nonstop_only)
        with self.lock:
            if key in self.entries:
                stamp, snapshot = self.entries[key]
                if monotonic() - stamp < 900:
                    self.entries.move_to_end(key)
                    return snapshot
            pending = self.pending.get(key)
            if pending is None:
                future = self.pending[key] = Future()
        if pending is not None:
            return pending.result()
        try:
            snapshot = fetcher.fetch(route, item)
            with self.lock:
                self.entries[key] = monotonic(), snapshot
                self.entries.move_to_end(key)
                if len(self.entries) > 200:
                    self.entries.popitem(last=False)
            future.set_result(snapshot)
            return snapshot
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                del self.pending[key]


def make_server(args) -> ThreadingHTTPServer:
    public_only = bool(getattr(args, "public_search_only", False))
    lock = threading.Lock()
    status = {"running": False, "error": None}

    search_lock = threading.Lock()
    jobs = OrderedDict()
    latest_job_id = None
    attempts = OrderedDict()
    cache = _RouteCache()

    def start_search(item, routes, client):
        nonlocal latest_job_id
        with search_lock:
            running = sum(job["running"] for job in jobs.values())
            if public_only:
                if running >= 2:
                    return 429, {"error": "当前查票人数较多，请几秒后再试"}
                now = monotonic()
                cutoff = now - 600
                # Ordered by last accepted request, so inactive clients expire first.
                while attempts and next(iter(attempts.values()))[-1] <= cutoff:
                    attempts.popitem(last=False)
                times = attempts.setdefault(client, deque())
                while times and times[0] <= cutoff:
                    times.popleft()
                if len(times) >= 10:
                    return 429, {"error": "查询过于频繁，请稍后再试"}
                times.append(now)
                attempts.move_to_end(client)
            elif running:
                return 409, {"error": "即时查询中，请稍后再试"}
            if len(jobs) >= 32:
                oldest = next(key for key, job in jobs.items() if not job["running"])
                del jobs[oldest]
            latest_job_id = secrets.token_hex(16)
            state = jobs[latest_job_id] = _idle()
            state.update(running=True, total=len(routes))
            threading.Thread(target=search, args=(item, routes, state), daemon=True).start()
            return 202, {"running": True, "total": len(routes), "job_id": latest_job_id}

    def search(item, routes, search_state):
        results, issues = [], []
        result = error = None
        try:
            bands, rules = load_baselines(args.baselines), load_perks(args.perks)
            fetcher = Fetcher(delay=0.4)
            for n, route in enumerate(routes, 1):
                current = f"{city_label(route.origin)} → {city_label(route.destination)} {route.depart_date}"
                if route.return_date:
                    current += " / " + route.return_date
                with search_lock:
                    search_state.update(current=current)
                try:
                    snapshot = cache.fetch(fetcher, route, item) if public_only else fetcher.fetch(route, item)
                    results.extend(evaluate(item, snapshot, bands, rules=rules))
                except Exception as exc:
                    message = "查询失败，请稍后再试" if public_only else str(exc)
                    issues.append(f"{current} · {message}")
                with search_lock:
                    search_state.update(completed=n, issues=issues.copy())
            result = _panel(summarize(item, results))
            result.update(last_check=datetime.now().astimezone().isoformat(), issues=issues)
        except Exception as exc:
            error = "查询失败，请稍后再试" if public_only else str(exc)
        finally:
            with search_lock:
                search_state.update(running=False, current="", error=error, result=result)

    def check(watch_id):
        from .cli import _check
        error = None
        try:
            options = Namespace(**dict(vars(args), watch_id=watch_id, delay=0.8, max_dates=None, json=False))
            with closing(Storage(args.db)) as db:
                if _check(options, db):
                    error = "巡检失败，请查看查询记录"
        except Exception as exc:
            error = str(exc)
        finally:
            with lock:
                status.update(running=False, error=error)

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_request(self, code="-", size="-"):
            # Job IDs grant access to results. Keep query strings out of access logs.
            if not public_only:
                self.log_message("%s %s %s", self.command, getattr(self, "path", "").partition("?")[0], code)

        def reply(self, code, data, html=False):
            body = (data if html else _json(data)).encode()
            self.send_response(code)
            self.send_header("Content-Type", ("text/html" if html else "application/json") + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def handle_request(self):
            url = urlsplit(self.path)
            path = url.path
            method = self.command
            host = self.headers.get("Host", "").lower()
            if len(self.headers.get_all("Host", [])) != 1 or not re.fullmatch(
                    r"(?:[a-z0-9_-]+(?:[.][a-z0-9_-]+)*[.]?|\[[a-f0-9:.]+\])(?::[0-9]{1,5})?", host):
                return self.reply(403, {"error": "无效主机"})
            try:
                authority = urlsplit("//" + host)
                # urllib validates the numeric port range on access.
                _ = authority.port
            except ValueError:
                return self.reply(403, {"error": "无效主机"})
            allowed = {args.host.lower(), self.server.server_address[0], "localhost", "127.0.0.1"}
            if not public_only and authority.hostname not in allowed and args.host != "0.0.0.0":
                return self.reply(403, {"error": "无效主机"})
            if method != "GET":
                origins = self.headers.get_all("Origin", [])
                if origins and (len(origins) != 1 or origins[0].lower() not in {"http://" + host, "https://" + host}):
                    return self.reply(403, {"error": "仅允许同源请求"})
            if public_only and (path in {"/api/watches", "/api/check"} or path.startswith("/api/watches/")):
                return self.reply(403, {"error": "访客模式下已禁用航线管理"})
            if method == "GET":
                if path == "/":
                    return self.reply(200, render_html(), True)
                if path == "/api/airports":
                    return self.reply(200, AIRPORT_CATALOG)
                if path == "/api/search/status":
                    query = parse_qs(url.query, keep_blank_values=True)
                    with search_lock:
                        default_id = None if public_only else latest_job_id
                        job_id = query.get("job_id", [default_id])[0]
                        state = _idle() if job_id is None else jobs.get(job_id)
                        if state is not None:
                            state = state.copy()
                    if state is None:
                        return self.reply(404, {"error": "未找到查询任务"})
                    return self.reply(200, state)
                if path == "/api/dashboard":
                    return self.reply(200, dashboard(args))
                if path == "/api/watches":
                    return self.reply(200, [asdict(w) for w in load_watchlist(args.config)])
                if path == "/api/status":
                    with lock:
                        return self.reply(200, status.copy())
            else:
                size = int(self.headers.get("Content-Length", "0"))
                raw = {}
                if method != "DELETE" and (size or path != "/api/check"):
                    if not 0 < size <= 65536 or self.headers.get_content_type() != "application/json":
                        raise ValueError("请提交 JSON 对象（最多 64 KB）")
                    raw = json.loads(self.rfile.read(size))
                    if not isinstance(raw, dict):
                        raise ValueError("请求格式无效")
                if path == "/api/search" and method == "POST":
                    item = _instant(raw, public_only)
                    client = _client_ip(self.headers, self.client_address[0]) if public_only else None
                    return self.reply(*start_search(item, list(item.routes()), client))
                with lock:
                    if status["running"]:
                        return self.reply(409, {"error": "巡检中，请稍后再试"})
                    if path == "/api/check" and method == "POST":
                        watch_id = raw.get("watch_id", getattr(args, "watch_id", None))
                        if watch_id is not None and not any(
                                w.enabled and w.id == watch_id for w in load_watchlist(args.config)):
                            return self.reply(404, {"error": "未找到已启用航线"})
                        status.update(running=True, error=None, watch_id=watch_id)
                        threading.Thread(target=check, args=(watch_id,), daemon=True).start()
                        return self.reply(202, {"running": True})
                    if path.startswith("/api/watches/") and method == "DELETE":
                        key = unquote(path.removeprefix("/api/watches/"))
                        if delete_watch(args.config, key):
                            return self.reply(200, {"deleted": key})
                    if path == "/api/watches" and method == "POST":
                        w = _watch(raw)
                        add_watch(args.config, w)
                        return self.reply(201, asdict(w))
                    if path.startswith("/api/watches/") and method == "PUT":
                        key = unquote(path.removeprefix("/api/watches/"))
                        watches = load_watchlist(args.config)
                        for n, w in enumerate(watches):
                            if w.id == key:
                                if raw.get("id", key) != key:
                                    raise ValueError("不能更改航线 ID")
                                watches[n] = _watch({**asdict(w), **raw})
                                save_watchlist(args.config, watches)
                                return self.reply(200, asdict(watches[n]))
            self.reply(404, {"error": "未找到资源"})

        def do_GET(self):
            try:
                self.handle_request()
            except (yaml.YAMLError, OSError, sqlite3.Error) as exc:
                self.reply(400, {"error": "服务暂不可用" if public_only else str(exc)})
            except (ValueError, RecursionError) as exc:
                self.reply(400, {"error": str(exc)})

        do_DELETE = do_PUT = do_POST = do_GET

    return ThreadingHTTPServer((args.host, args.port), Handler)


def serve(args):
    with make_server(args) as server:
        url = f"http://{args.host}:{server.server_port}/"
        print(f"机票价格监控台 {url}  ·  Ctrl+C 退出", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
