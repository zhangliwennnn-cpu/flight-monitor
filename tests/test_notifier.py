import subprocess
from dataclasses import replace

import httpx
import pytest

from flight_monitor.evaluator import evaluate

from flight_monitor import notifier


def test_notification_arguments(monkeypatch):
    calls = []
    monkeypatch.setattr(notifier.sys, "platform", "darwin")
    monkeypatch.setattr(notifier.shutil, "which", lambda _: "/usr/bin/osascript")
    monkeypatch.setattr(subprocess, "run", lambda argv, **kwargs: calls.append(argv))
    body = '引号 " 和换行\n第二行'
    assert notifier.notify("机票", body)
    assert calls[0][-2:] == ["机票", body]
    assert body not in calls[0][2]


def test_failure_is_nonfatal(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(notifier.sys, "platform", "darwin")
    monkeypatch.setattr(notifier.shutil, "which", lambda _: "/usr/bin/osascript")
    monkeypatch.setattr(subprocess, "run", fail)
    monkeypatch.setenv("FLIGHT_MONITOR_WEBHOOK_URL", "https://example.invalid")
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: httpx.Response(503, request=httpx.Request("POST", a[0])))
    assert not notifier.notify("title", "body")
    assert "example.invalid" not in capsys.readouterr().err


def test_optional_channels(monkeypatch):
    calls = []

    def post(url, json, timeout):
        calls.append((url, json))
        return httpx.Response(200, request=httpx.Request("POST", url), json={"code": 200})

    monkeypatch.setattr(notifier.sys, "platform", "linux")
    assert not notifier.notify("title", "body")
    monkeypatch.setattr(httpx, "post", post)
    for name in ("BARK", "WEBHOOK"):
        monkeypatch.setenv(f"FLIGHT_MONITOR_{name}_URL", "https://example.invalid/" + name)
    assert notifier.notify("title", "body")
    assert len(calls) == 2 and calls[0][1] == {"title": "title", "body": "body"}


@pytest.mark.parametrize("arrival,expected", [
    ("2027-01-31", "08:00–12:31"),
    ("2027-02-01", "08:00–+1天 00:20"),
    ("2027-02-02", "08:00–+2天 00:20"),
])
def test_report_arrival_offset(watch, snapshot, bands, arrival, expected):
    snapshot.offers = snapshot.offers[:1]
    leg = snapshot.offers[0].legs[0]
    snapshot.offers[0].legs[0] = replace(
        leg, dep_date="2027-01-31", arr_date=arrival,
        arr_time=leg.arr_time if arrival == "2027-01-31" else (0, 20),
    )
    assert f"|{expected}|" in notifier._detail(evaluate(watch, snapshot, bands)[0])


def test_report_tags(tmp_path, watch, snapshot, connection, bands):
    from flight_monitor.evaluator import summarize
    snapshot.offers = [connection()]
    r, = evaluate(watch, snapshot, bands)
    report = notifier.save_report(tmp_path, [summarize(watch, [r])], []).read_text()
    for token in ("最佳中转顺玩方案", "青岛(TAO) 10.5h", "中转可逛", "山航免费中转住宿", "机场中转补贴"):
        assert token in report
    assert "qunar.com" not in report and (tmp_path / "dashboard.html").exists()
    assert "红眼降权" in notifier.pick(replace(r, is_redeye=True, redeye_penalized=True))
