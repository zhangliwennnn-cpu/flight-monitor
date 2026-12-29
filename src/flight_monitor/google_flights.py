import json
import math
import random
import re
import time
from datetime import date, datetime
from statistics import fmean
from typing import Any

from fast_flights import FlightQuery, Passengers, Query, create_query, fetch_flights_html
from selectolax.lexbor import LexborHTMLParser

from .models import FlightLeg, FlightOffer, PriceInsights, Route, RouteSnapshot, WatchItem


class FlightError(Exception):
    """A single Google Flights query failed."""


def _at(value: Any, *indices: int) -> Any:
    for i in indices:
        if not isinstance(value, list) or len(value) <= i:
            return None
        value = value[i]
    return value


def _price(value: Any) -> float | None:
    if type(value) in (int, float) and 0 < value <= 1e308 and math.isfinite(value):
        return value
    return None


def _parse_time(raw: Any) -> tuple[int, int]:
    if raw is None or raw == []:
        return (0, 0)
    hour, minute = _at(raw, 0), _at(raw, 1)
    hour = 0 if hour is None else hour
    minute = 0 if minute is None else minute
    if (not isinstance(raw, list) or not raw or type(hour) is not int or type(minute) is not int
            or not 0 <= hour < 24 or not 0 <= minute < 60):
        raise ValueError("无效时间")
    return hour, minute


def _date(raw: Any) -> str:
    return date(*(_at(raw, i) for i in range(3))).isoformat()


def _leg(sf: Any) -> FlightLeg:
    info = _at(sf, 22)
    carrier, num = _at(info, 0), _at(info, 1)
    number = f"{carrier}{num}" if carrier and num is not None else ""
    duration = _at(sf, 11)
    if not all(isinstance(_at(sf, i), str) and _at(sf, i) for i in (3, 6)):
        raise ValueError("机场缺失")
    return FlightLeg(
        _at(sf, 3), str(_at(sf, 4) or ""), _at(sf, 6), str(_at(sf, 5) or ""),
        _date(_at(sf, 20)), _parse_time(_at(sf, 8)),
        _date(_at(sf, 21)), _parse_time(_at(sf, 10)),
        duration if type(duration) is int and duration > 0 else 0,
        str(_at(sf, 17) or ""), str(carrier or ""), number, str(_at(info, 3) or ""),
    )


def _offer(entry: Any, best: bool) -> FlightOffer | None:
    price = _price(_at(entry, 1, 0, 1))
    flight = _at(entry, 0)
    raw = _at(flight, 2)
    if price is None or not isinstance(raw, list) or not raw:
        return None
    try:
        legs = [_leg(sf) for sf in raw]
    except (ValueError, TypeError, OverflowError):
        return None  # Never silently turn a broken connection into a nonstop.
    names = _at(flight, 1)
    airlines = list(map(str, names)) if isinstance(names, list) else []
    duration = _at(flight, 9)
    if type(duration) is not int:
        elapsed = datetime.fromisoformat(legs[-1].arrival) - datetime.fromisoformat(legs[0].departure)
        duration = max(int(elapsed.total_seconds() // 60), sum(leg.duration_minutes for leg in legs))
    return FlightOffer(airlines, legs, price, duration, best)


def _insights(raw: Any, lowest: float | None) -> PriceInsights:
    low, high = _price(_at(raw, 4, 1)), _price(_at(raw, 5, 1))
    result = PriceInsights(low, high)
    points = _at(raw, 10)
    # Google wraps the time series in an outer list. Also accept flat pairs.
    if isinstance(_at(points, 0, 0), list):
        points = _at(raw, 10, 0)
    if isinstance(_at(points, 0), list):
        for point in points:
            ts, value = _at(point, 0), _price(_at(point, 1))
            if type(ts) in (int, float) and 0 <= ts < 1e16 and value is not None:
                result.history_points.append((int(ts), value))
    values = [p for _, p in result.history_points]
    if values:
        result.history_min, result.history_max = min(values), max(values)
        result.history_avg, result.history_count = fmean(values), len(values)
    if lowest is not None:
        if low and lowest <= low:
            result.google_price_level = "low"
        elif high and lowest >= high:
            result.google_price_level = "high"
        elif low and high:
            result.google_price_level = "typical"
    return result


def _extract_ds_data(text: str) -> Any:
    if re.search(r"\berrorHasStatus['\"]?\s*:\s*true", text):
        raise FlightError("Google Flights 返回错误状态")
    match = re.search(r"\bdata\s*:", text)
    end = text.rfind("sideChannel:")
    if not match or end <= match.end():
        raise FlightError("ds:1 数据边界缺失")
    try:
        return json.loads(text[match.end():end].strip().removesuffix(","))
    except ValueError as exc:
        raise FlightError("ds:1 JSON 无法解析") from exc


def parse_html(html: str, route: Route) -> RouteSnapshot:
    tree = LexborHTMLParser(html)
    script = tree.css_first(r"script.ds\:1")
    data = None
    first_err: FlightError | None = None
    if script is not None:
        try:
            cand = _extract_ds_data(script.text())
            if isinstance(cand, list) and len(cand) >= 3:
                data = cand
        except FlightError as exc:
            first_err = exc
    if data is None:
        # Fallback: scan other ds:* scripts in case Google shifted the script index.
        ds_summary = []
        for s in tree.css("script"):
            cls = s.attributes.get("class", "")
            if not cls.startswith("ds:"):
                continue
            ds_summary.append(f"{cls}:{len(s.text())}")
            if cls == "ds:1":
                continue
            try:
                cand = _extract_ds_data(s.text())
            except FlightError:
                continue
            if isinstance(cand, list) and len(cand) >= 6 and (
                isinstance(_at(cand, 2, 0), list) or isinstance(_at(cand, 3, 0), list)
            ):
                data = cand
                break
        if data is None:
            if first_err is not None:
                raise first_err
            title_el = tree.css_first("title")
            title = (title_el.text().strip() if title_el else "")[:60]
            detail = f" (title={title!r}, ds={','.join(ds_summary[:6])})" if (title or ds_summary) else ""
            if script is None:
                raise FlightError("缺少 ds:1 脚本" + detail)
            raise FlightError("ds:1 数据结构异常" + detail)
    unique = {}
    for index in (2, 3):
        entries = _at(data, index, 0)
        if isinstance(entries, list):
            for entry in entries:
                offer = _offer(entry, index == 2)
                if offer:
                    key = tuple(offer.flight_numbers), offer.legs[0].departure, offer.price_cny
                    unique.setdefault(key, offer)
    offers = sorted(unique.values(), key=lambda o: o.price_cny)
    return RouteSnapshot(route, offers, _insights(_at(data, 5), offers[0].price_cny if offers else None))


def build_query(route: Route, watch: WatchItem) -> Query:
    flights = [FlightQuery(route.depart_date, route.origin, route.destination)]
    if route.return_date:
        flights.append(FlightQuery(route.return_date, route.destination, route.origin))
    return create_query(flights=flights, trip=watch.trip_type, seat=watch.cabin,
                        passengers=Passengers(adults=1), currency="CNY", language="zh-CN",
                        max_stops=0 if watch.nonstop_only else watch.max_stops)


class Fetcher:
    def __init__(self, delay: float = 0.8, retries: int = 2):
        self.delay = delay
        self.retries = retries
        self.started = False

    def fetch(self, route: Route, watch: WatchItem) -> RouteSnapshot:
        query = build_query(route, watch)
        for attempt in range(self.retries + 1):
            if self.started:
                time.sleep(self.delay * random.uniform(1, 1.25))
            self.started = True
            try:
                html = fetch_flights_html(query)
                return parse_html(html, route)
            except Exception as exc:
                # The transport uses primp and can also return an HTML error page.
                if attempt == self.retries:
                    if isinstance(exc, FlightError):
                        raise
                    raise FlightError(f"查询失败 ({type(exc).__name__})") from exc
                time.sleep(2 ** attempt + random.uniform(0, 0.5))
        raise FlightError("重试次数无效")
