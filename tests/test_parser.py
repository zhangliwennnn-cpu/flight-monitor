from copy import deepcopy
from dataclasses import replace

import pytest

from flight_monitor import google_flights as gf
from flight_monitor.models import Route


@pytest.mark.parametrize("raw,expected", [([8], (8, 0)), ([None, 31], (0, 31)), ([6, 55], (6, 55))])
def test_time(raw, expected):
    assert gf._parse_time(raw) == expected


@pytest.mark.parametrize("price,level", [(900, "low"), (1100, "typical"), (1800, "high")])
def test_groups_and_insights(price, level, entry, page, route):
    raw = [None] * 11
    raw[4], raw[5] = [None, 900], [None, 1800]
    raw[10] = [[1700000000000, 800], [1700086400000, 1200], None, [], [1, "bad"]]
    html = page([entry(price), entry(None)], [entry(price), entry(2000)], raw)
    snap = gf.parse_html(html, route)
    best, other = snap.offers
    assert best.is_best and not other.is_best
    assert [best.price_cny, other.price_cny] == [price, 2000]
    assert best.flight_numbers == ["CZ0123"]
    leg = best.legs[0]
    assert (leg.origin_name, leg.dest_name, leg.dest_code) == ("深圳宝安", "哈尔滨太平", "HRB")
    assert (leg.airline_name, leg.aircraft, leg.duration_minutes) == ("南方航空", "A320", 271)
    assert (leg.departure, leg.arrival) == ("2027-01-20T08:00", "2027-01-20T12:31")
    i = snap.insights
    assert (i.typical_low, i.typical_high, i.google_price_level) == (900, 1800, level)
    assert i.history_points == [tuple(point) for point in raw[10][:2]]
    assert (i.history_min, i.history_max, i.history_avg, i.history_count) == (800, 1200, 1000, 2)


def test_malformed_items(page, entry, route, leg):
    bad = [None, 1, [], [0], [[], []], [[], [None]], entry(500, [leg, []])]
    bad.extend(entry(price) for price in [None, -1, 0, True, "850", [], float("nan")])
    snap = gf.parse_html(page(bad, [entry(899)], [None] * 10 + [[1]]), route)
    assert [o.price_cny for o in snap.offers] == [899]
    assert snap.insights.google_price_level == "unknown"


def test_connections_and_missing_optional_fields(leg, page, entry, route):
    second = deepcopy(leg)
    leg[6], second[3] = "PEK", "PEK"
    second[8], second[10], second[22] = [13], [15, 10], ["CA", 23]
    second[17] = None
    snap = gf.parse_html(page(None, [entry(999, [leg, second], None)]), route)
    offer, = snap.offers
    assert offer.stops == 1 and offer.flight_numbers == ["CZ0123", "CA23"]
    assert offer.legs[-1].aircraft == offer.legs[-1].airline_name == ""
    assert offer.total_duration_minutes == 542
    second[11] = 130
    assert gf.parse_html(page([entry(999, [leg, second], None)]), route).offers[0].total_duration_minutes == 430


@pytest.mark.parametrize("body", ["", "errorHasStatus: true", "data: nope, sideChannel: {}", "data: {}"])
def test_domain_errors(body, route):
    html = f'<script class="ds:1">{body}</script>' if body else "<html></html>"
    with pytest.raises(gf.FlightError):
        gf.parse_html(html, route)


def test_roundtrip_and_retry(monkeypatch, page, entry, watch):
    calls, sleeps = [], []

    def fetch(query):
        calls.append(query)
        if len(calls) < 3:
            raise TimeoutError
        return page([entry(1000)])

    monkeypatch.setattr(gf, "fetch_flights_html", fetch)
    monkeypatch.setattr(gf.time, "sleep", sleeps.append)
    route = Route("HRB", "SZX", "2027-01-20", "2027-01-25")
    result = gf.Fetcher().fetch(route, replace(watch, trip_type="round-trip"))
    q = calls[-1]
    assert q.get_trip_type() == "round-trip"
    assert q.language == "zh-CN" and q.currency == "CNY"
    assert [f.date for f in q.flight_data] == [route.depart_date, route.return_date]
    assert q.flight_data[1].from_airport.airport == "SZX"
    assert q.flight_data[1].to_airport.airport == "HRB"
    assert len(calls) == 3 and result.offers
    assert 1 <= sleeps[0] < 2 <= sleeps[2] and 0.8 <= sleeps[1] <= 1


def test_best_only_short_payload(entry, route):
    import json

    data = json.dumps([None, None, [[entry(1000)]]])
    html = '<script class="ds:1">callback({data:' + data + ',sideChannel:{}})</script>'
    snap = gf.parse_html(html, route)
    assert snap.offers[0].is_best and snap.insights.history_count == 0


def test_departure_distinguishes_offers(leg, entry, page, route):
    later = deepcopy(leg)
    later[8] = [9]
    snap = gf.parse_html(page([entry(1200)], [entry(1200, [later])]), route)
    assert len(snap.offers) == 2


def test_nested_history_series(page, entry, route):
    series = [[1793203200000 + day * 86400000, 2090 - day] for day in range(61)]
    raw = [None] * 11
    raw[10] = [series]
    insights = gf.parse_html(page([entry(2050)], None, raw), route).insights
    assert insights.history_points == [tuple(pair) for pair in series]
    assert insights.history_count == 61
    assert (insights.history_min, insights.history_max, insights.history_avg) == (2030, 2090, 2060)


def test_overnight_layover(page, entry, leg, route):
    second = deepcopy(leg)
    leg[5:7], leg[10] = ["青岛胶东", "TAO"], [22]
    second[3], second[8] = "TAO", [8, 30]
    second[20] = second[21] = [2027, 1, 21]
    stop, = gf.parse_html(page([entry(880, [leg, second])]), route).offers[0].layovers
    assert stop.label == "青岛(TAO) 10.5h" and stop.airport_name == "青岛胶东"
    assert stop.is_overnight and stop.duration_minutes == 630
    assert (stop.arrival, stop.departure) == ("2027-01-20T22:00", "2027-01-21T08:30")
