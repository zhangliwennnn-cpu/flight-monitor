"""One presentation model for the offline export and local HTTP server."""
import json
import sqlite3
import threading
import webbrowser
from argparse import Namespace
from contextlib import closing
from dataclasses import asdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml

from .config import _watch, add_watch, load_baselines, load_watchlist, save_watchlist
from .deeplinks import links
from .evaluator import evaluate, summarize
from .models import WatchSummary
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
    return dict(last_check=stamp, issues=issues or [], watches=[_panel(s) for s in summaries])


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, default=str, allow_nan=False, separators=(",", ":"))


def render_html(payload: dict | None = None) -> str:
    def read(name):
        return (ASSETS / name).read_text(encoding="utf-8")
    return (read("index.html").replace("/*STYLE*/", read("style.css"))
            .replace("/*SCRIPT*/", read("app.js")).replace("/*DATA*/", _json(payload).replace("<", r"\u003c")))


def dashboard(args) -> dict:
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
                    if (r.origin in w.origins and r.destination in w.destinations
                            and w.date_start.isoformat() <= r.depart_date <= w.date_end.isoformat()
                            and bool(r.return_date) == (w.trip_type == "round-trip")):
                        results.extend(evaluate(w, snap, bands, avg, low, rules))
            panel = _panel(summarize(w, results))
            panel.update(last_check=run["finished_at"] if run else None,
                         issues=[s for s in issues if s.startswith(w.id + " ")])
            panels.append(panel)
    return dict(watches=panels, last_check=max((p["last_check"] or "" for p in panels), default=""), issues=[])


def make_server(args) -> ThreadingHTTPServer:
    lock = threading.Lock()
    status = {"running": False, "error": None}

    def check():
        from .cli import _check
        error = None
        try:
            options = Namespace(**vars(args), delay=0.8, max_dates=None, json=False)
            with closing(Storage(args.db)) as db:
                if _check(options, db):
                    error = "巡检失败，请查看查询记录"
        except Exception as exc:
            error = str(exc)
        finally:
            with lock:
                status.update(running=False, error=error)

    class Handler(BaseHTTPRequestHandler):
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
            path = urlsplit(self.path).path
            method = self.command
            host = self.headers.get("Host", "")
            allowed = {args.host, self.server.server_address[0], "localhost", "127.0.0.1"}
            if host.split(":")[0] not in allowed and args.host != "0.0.0.0":
                return self.reply(403, {"error": "无效主机"})
            if method == "GET":
                if path == "/":
                    return self.reply(200, render_html(), True)
                if path == "/api/dashboard":
                    return self.reply(200, dashboard(args))
                if path == "/api/watches":
                    return self.reply(200, [asdict(w) for w in load_watchlist(args.config)])
                if path == "/api/status":
                    with lock:
                        return self.reply(200, status.copy())
            else:
                if self.headers.get("Origin", "http://" + host) != "http://" + host:
                    return self.reply(403, {"error": "仅允许同源请求"})
                with lock:
                    if status["running"]:
                        return self.reply(409, {"error": "巡检中，请稍后再试"})
                    if path == "/api/check" and method == "POST":
                        status.update(running=True, error=None)
                        threading.Thread(target=check, daemon=True).start()
                        return self.reply(202, {"running": True})
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 65536 or self.headers.get_content_type() != "application/json":
                        raise ValueError("请提交 JSON 对象（最多 64 KB）")
                    raw = json.loads(self.rfile.read(size))
                    if not isinstance(raw, dict):
                        raise ValueError("请求格式无效")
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
            except (ValueError, yaml.YAMLError, OSError, sqlite3.Error) as exc:
                self.reply(400, {"error": str(exc)})

        do_PUT = do_POST = do_GET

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
