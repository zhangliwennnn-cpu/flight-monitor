from copy import deepcopy
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from flight_monitor.config import Baselines, season
from flight_monitor.evaluator import eligible, evaluate, reference, should_notify, summarize
from flight_monitor.models import Alert, PriceInsights, Route

EMPTY = Baselines({}, {})


@pytest.mark.parametrize("p,tier,reason", [(1400, "BUY", "目标价"), (1568, "WATCH", "去哪儿"), (1569, "WAIT", "尚无")])
def test_target_and_buffer(watch, snapshot, p, tier, reason):
    snapshot.offers[0].price_cny = p
    r = evaluate(watch, snapshot, EMPTY)[0]
    assert r.tier == tier and reason in r.reasons[0]


def test_google_and_local_signals(watch, snapshot):
    watch.target_price_cny = None
    snapshot.insights = PriceInsights(1400, 2000, history_min=1300, history_avg=1600)
    r = evaluate(watch, snapshot, EMPTY)[0]
    assert r.tier == "WATCH" and "Google" in r.reasons[0] and "最低价" in r.reasons[1]
    r = evaluate(watch, snapshot, EMPTY, average=1500, minimum=1400)[0]
    assert r.tier == "BUY"
    assert "新低" in r.reasons[-2] and "10%" in r.reasons[-1]
    snapshot.insights = PriceInsights(history_avg=1500)
    assert "均价" in evaluate(watch, snapshot, EMPTY)[0].reasons[0]


@pytest.mark.parametrize("day,expected", [("01-19", "peak_winter"), ("01-20", "spring_festival"),
    ("02-20", "spring_festival"), ("02-21", "peak_winter"), ("05-05", "holiday"),
    ("10-07", "holiday"), ("10-08", "off_season"), ("08-31", "summer")])
def test_calendar(day, expected):
    assert season(date.fromisoformat("2027-" + day)) == expected


def test_band_and_return(bands, watch, snapshot):
    assert reference(snapshot.route, bands).low_cny == 1200
    assert "季节" in evaluate(watch, snapshot, bands)[0].reasons[-1]
    assert reference(replace(snapshot.route, return_date="2027-02-05"), bands).low_cny == 2300
    for dst, key in [("TYO", "east_asia"), ("SIN", "southeast_asia"), ("LHR", "europe_oceania"), ("CAN", "domestic_default")]:
        assert bands.lookup("HKG", dst, "2027-03-01") == bands.regions[key]


def test_cost_winner_and_nonstop(watch, snapshot):
    szx = evaluate(watch, deepcopy(snapshot), EMPTY)
    snapshot.route = Route("HKG", "HRB", "2027-01-20")
    snapshot.offers[0].price_cny = 1250
    snapshot.offers[0].legs *= 2
    hkg = evaluate(watch, snapshot, EMPTY)
    assert hkg[0].effective_price_cny == 1370
    direct = szx[0]
    summary = summarize(watch, [direct, *hkg])
    assert summary.comparison.winner == direct == summary.nonstop
    assert summary.top_dates == [direct]
    assert not eligible(replace(watch, nonstop_only=True), hkg[0].offer)
    assert not eligible(replace(watch, excluded_airlines=["CZ"]), direct.offer)
    assert eligible(replace(watch, preferred_airlines=["南方航空"]), direct.offer)


def test_cooldown(watch, snapshot):
    now = datetime.now(UTC)
    buy = evaluate(watch, snapshot, EMPTY)[0]
    old = Alert("BUY", 1399, now - timedelta(hours=23))
    assert should_notify(buy, None, now)
    assert not should_notify(buy, old, now)
    assert should_notify(buy, replace(old, price_cny=1400), now)
    assert should_notify(buy, replace(old, tier="WATCH"), now)
    assert should_notify(buy, replace(old, alerted_at=now-timedelta(hours=24)), now)
    assert not should_notify(replace(buy, tier="WAIT"), None, now)


def test_destination_cost_and_distinct_top_dates(watch, snapshot):
    results = []
    for day, fare in [(20, 1300), (21, 1400), (22, 1100), (23, 1200)]:
        daily = deepcopy(snapshot)
        daily.route = Route("HRB", "HKG", f"2027-01-{day}")
        daily.offers[0].price_cny = fare
        results.extend(evaluate(watch, daily, EMPTY))
    summary = summarize(watch, results)
    assert [r.effective_price_cny for r in summary.top_dates] == [1220, 1320, 1420]
    assert summary.comparison.winner.route.depart_date == "2027-01-22"


@pytest.mark.parametrize("departure,arrival,start,reason", [
    ((2, 10), (9, 0), 0, "02:10 凌晨起飞"), ((17, 0), (0, 15), 0, "00:15 凌晨到达"),
    ((23, 0), (5, 0), 23, "23:00 深夜起飞"), ((5, 0), (22, 59), 23, ""),
])
def test_night(watch, snapshot, departure, arrival, start, reason):
    watch.redeye_start_hour = start
    cheap = snapshot.offers[0]
    cheap.legs[0] = replace(cheap.legs[0], dep_time=departure, arr_time=arrival)
    rows = evaluate(watch, snapshot, EMPTY)
    r = next(x for x in rows if x.offer is cheap)
    assert r.redeye_reason == reason
    assert r.is_redeye == r.redeye_penalized == bool(reason)
    if reason:
        assert r.tier == "WAIT" and "红眼降权" in r.reasons[0] and not should_notify(r, None)
        s = summarize(watch, rows)
        assert s.nonstop == s.top_dates[0] == s.comparison.winner == rows[0] != r
        assert summarize(watch, [r]).comparison.winner == r
        assert evaluate(replace(watch, avoid_redeye=False), snapshot, EMPTY)[0].tier == "BUY"


@pytest.mark.parametrize("target,normal,fare,override", [
    (1400, None, 770, True), (1400, None, 771, False), (1400, 2000, 1100, True),
    (1400, 2000, 1101, False), (None, None, 100, False), (None, 2000, 1100, True),
])
def test_override(watch, snapshot, target, normal, fare, override):
    watch.target_price_cny = target
    cheap, other = snapshot.offers
    cheap.legs[0] = replace(cheap.legs[0], dep_time=(0, 0))
    cheap.price_cny = fare
    if normal:
        other.price_cny = normal
    else:
        watch.excluded_airlines = ["XX"]
        other.legs[0] = replace(other.legs[0], carrier_code="XX")
    r = next(x for x in evaluate(watch, snapshot, EMPTY) if x.is_redeye)
    assert r.redeye_override == override and r.redeye_penalized != override
    if override:
        assert "神价豁免" in r.reasons[0]
    assert r.tier == ("BUY" if target and override else "WAIT")


def test_playable(watch, snapshot, connection):
    watch.preferred_layover_cities = ["青岛"]
    snapshot.offers = [connection(hub="PEK", start=10, hours=8, price=1000), connection(price=1150),
                       connection(start=23, hours=7, price=900)]
    rows = evaluate(watch, snapshot, EMPTY)
    assert not rows[0].stopover_playable and rows[1].stopover_playable
    assert rows[2].preferred_stopover and "过夜逛吃" in rows[2].stopover_summary
    assert summarize(watch, rows).best_stopover == rows[2]
    assert summarize(watch, [*rows[:2], replace(rows[2], effective_price_cny=1151)]).best_stopover == rows[1]
    assert summarize(watch, [replace(rows[2], redeye_penalized=True)]).best_stopover is None
