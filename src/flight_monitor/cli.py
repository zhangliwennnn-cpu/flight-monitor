import argparse
import json
import math
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict
from datetime import date
from pathlib import Path

import yaml

from . import notifier
from .config import add_watch, load_baselines, load_watchlist
from .evaluator import evaluate, should_notify, summarize
from .google_flights import Fetcher, FlightError
from .models import LABELS, WatchItem
from .perks import load_perks
from .storage import Storage


def _positive(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("须为正整数")
    return n


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="flight-monitor", description="机票价格监测")
    commands = root.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="查询并生成报告")
    show = commands.add_parser("list", help="查看监控配置")
    add = commands.add_parser("add", help="添加监控")
    history = commands.add_parser("history", help="查看历史最低报价")
    report = commands.add_parser("report", help="输出最近报告")
    serve = commands.add_parser("serve", help="启动本地监控台")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8766)
    serve.add_argument("--no-open", action="store_true")
    serve.add_argument("--public-search-only", action="store_true", help="访客仅可实时查价，默认隐藏监控清单")
    serve.add_argument("--share-watchlist", action="store_true", help="在访客模式公开只读监控标签（含日期和配置）")
    for cmd in (serve, check):
        cmd.add_argument("--perks", type=Path, default=Path("transit_perks.yaml"))
        cmd.add_argument("--baselines", type=Path, default=Path("baselines.yaml"))
        cmd.add_argument("--no-notify", action="store_true")
    for cmd in (serve, check, show, add):
        cmd.add_argument("--config", type=Path, default=Path("watchlist.yaml"))
    for cmd in (serve, check, history):
        cmd.add_argument("--db", type=Path, default=Path("data/prices.db"))
        cmd.add_argument("--watch-id", required=cmd is history)
    for cmd in (serve, check, report):
        cmd.add_argument("--reports-dir", type=Path, default=Path("reports"))

    check.add_argument("--max-dates", type=_positive)
    check.add_argument("--delay", type=float, default=0.8)

    check.add_argument("--json", action="store_true")
    history.add_argument("--limit", type=_positive, default=20)
    for field in ("id", "name", "origins", "destinations"):
        add.add_argument("--" + field, required=True)
    add.add_argument("--date-start", type=date.fromisoformat, required=True)
    add.add_argument("--date-end", type=date.fromisoformat)
    add.add_argument("--trip-type", choices=("one-way", "round-trip"), default="one-way")
    add.add_argument("--stay-days")
    add.add_argument("--target-price", type=float)
    add.add_argument("--max-stops", type=int, default=1)
    add.add_argument("--nonstop-only", action="store_true")
    return root


def _add(args: argparse.Namespace) -> None:
    def codes(raw: str) -> list[str]:
        return [part.strip().upper() for part in raw.split(",")]

    item = WatchItem(
        args.id, args.name, codes(args.origins), codes(args.destinations),
        args.date_start, args.date_end or args.date_start, trip_type=args.trip_type,
        stay_days=[int(n) for n in args.stay_days.split(",")] if args.stay_days else [],
        target_price_cny=args.target_price, max_stops=args.max_stops, nonstop_only=args.nonstop_only,
    )
    add_watch(args.config, item)
    print(f"已添加 {item.id}")


def _check(args: argparse.Namespace, db: Storage) -> int:
    watches = [w for w in load_watchlist(args.config) if w.enabled and (not args.watch_id or w.id == args.watch_id)]
    if not watches:
        raise ValueError("没有匹配的已启用监控")
    if not math.isfinite(args.delay) or args.delay < 0:
        raise ValueError("--delay 必须为非负有限数")
    baselines = load_baselines(args.baselines)
    rules = load_perks(args.perks)
    fetcher = Fetcher(args.delay)
    run = db.start_run()
    summaries, issues, alerts = [], [], []
    successful = failed = count = 0
    try:
        for watch in watches:
            results = []
            for route in watch.routes(args.max_dates):
                try:
                    snapshot = fetcher.fetch(route, watch)
                except Exception as exc:
                    error = str(exc) if isinstance(exc, FlightError) else type(exc).__name__
                    issues.append(f"{watch.id} {route} · {error}")
                    failed += 1
                    continue
                successful += 1
                average, minimum = db.average_7d(watch.id, route), db.tracked_min(watch.id, route)
                rows = evaluate(watch, snapshot, baselines, average, minimum, rules)
                snapshot.offers = [row.offer for row in rows]
                db.record(run, watch.id, snapshot, average=average, minimum=minimum)
                if not rows:
                    issues.append(f"{watch.id} {route} · 无匹配报价")
                    continue
                count += len(rows)
                results.extend(rows)
                candidate = next((r for r in rows if r.tier != "WAIT"), None)
                if not args.no_notify and candidate and should_notify(candidate, db.last_alert(watch.id, route)):
                    alerts.append((watch, candidate))
            summaries.append(summarize(watch, results))
        report = notifier.save_report(args.reports_dir, summaries, issues)
        delivered = 0
        if alerts:
            alerts.sort(key=lambda pair: (list(LABELS).index(pair[1].tier), pair[1].effective_price_cny))
            title = f"机票提醒 · {len(alerts)} 条 · {LABELS[alerts[0][1].tier]}"
            messages = [f"{w.name} {LABELS[r.tier]} {notifier.pick(r)}" for w, r in alerts]
            if notifier.notify(title, "\n".join(messages)):
                for (w, r), message in zip(alerts, messages):
                    db.record_alert(w.id, r, message)
                delivered = len(alerts)
        status = "success" if not failed else "partial" if successful else "failed"
        summary = dict(run_id=run, status=status, successful_queries=successful, failed_queries=failed,
                       watch_ids=[w.id for w in watches], offers=count, alerts=delivered, report=str(report), issues=issues)
        db.finish_run(run, status, json.dumps(summary, ensure_ascii=False))
    except BaseException as exc:
        db.finish_run(run, "failed", type(exc).__name__)
        raise
    if args.json:
        print(json.dumps(dict(summary, watches=[dict(id=s.watch.id, results=[asdict(r) for r in s.results])
                                                for s in summaries]), ensure_ascii=False))
    else:
        print(f"查询成功 {successful}，失败 {failed}，报价 {count}，提醒 {delivered} · {report}")
        for s in summaries:
            if s.comparison:
                winner = s.comparison.winner
                print(s.watch.name, LABELS[winner.tier], notifier.pick(winner))
        for issue in issues:
            print(issue, file=sys.stderr)
    return int(status == "failed")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "serve":
            from .web import serve
            serve(args)
        elif args.command == "list":
            for w in load_watchlist(args.config):
                print(w.id, "启用" if w.enabled else "停用", w.name, w.date_start, w.date_end)
        elif args.command == "add":
            _add(args)
        elif args.command == "report":
            print((args.reports_dir / "latest.md").read_text(encoding="utf-8"), end="")
        else:
            with closing(Storage(args.db)) as db:
                if args.command == "check":
                    return _check(args, db)
                for row in db.history(args.watch_id, args.limit):
                    print(row["fetched_at"], row["origin"], row["destination"], row["depart_date"],
                          row["return_date"] or "", f"¥{row['price']:g}")
    except (OSError, ValueError, sqlite3.Error, yaml.YAMLError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    return 0
