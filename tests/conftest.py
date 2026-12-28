import json
from datetime import date
from pathlib import Path

import pytest

from flight_monitor import google_flights, notifier
from flight_monitor.config import load_baselines
from flight_monitor.models import Route, WatchItem

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected external call")
    monkeypatch.setattr(google_flights, "fetch_flights_html", forbidden)
    monkeypatch.setattr(notifier.httpx, "post", forbidden)
    monkeypatch.setattr(notifier.subprocess, "run", forbidden)
    for key in ("FLIGHT_MONITOR_BARK_URL", "FLIGHT_MONITOR_WEBHOOK_URL"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def watch():
    day = date(2027, 1, 20)
    return WatchItem("winter", "哈尔滨", ["SZX", "HKG"], ["HRB"], day, day,
                     target_price_cny=1400, airport_transfer_cost_cny={"HKG": 120})


@pytest.fixture
def route():
    return Route("SZX", "HRB", "2027-01-20")


@pytest.fixture
def bands():
    return load_baselines(ROOT / "baselines.yaml")


@pytest.fixture
def leg():
    sf = [None] * 23
    sf[3:7] = ["SZX", "深圳宝安", "哈尔滨太平", "HRB"]
    sf[8], sf[10], sf[11], sf[17] = [8], [12, 31], 271, "A320"
    sf[20:23] = [[2027, 1, 20], [2027, 1, 20], ["CZ", "0123", None, "南方航空"]]
    return sf


@pytest.fixture
def entry(leg):
    def make(price, legs=None, duration=271):
        flight = [None] * 10
        flight[1], flight[2], flight[9] = ["南方航空"], legs if legs is not None else [leg], duration
        return [flight, [[None, price]] if price is not None else [[]]]
    return make


@pytest.fixture
def page():
    def build(best=None, others=None, insights=None):
        data = [None, None, [best], [others], None, insights]
        return """<html><script class="ds:1">AF_initDataCallback({
            key: 'ds:1', data: %s ,  sideChannel: {}});</script></html>""" % json.dumps(data)
    return build


@pytest.fixture
def snapshot(page, entry, route):
    return google_flights.parse_html(page([entry(1350), entry(1700)]), route)
