from urllib.parse import parse_qs, unquote_plus, urlsplit

import pytest

from flight_monitor.deeplinks import links
from flight_monitor.models import Route


@pytest.mark.parametrize("back", [None, "2027-01-25"])
def test_links(back):
    urls = links(Route("SZX", "HRB", "2027-01-20", back))
    assert set(urls) == {"去哪儿", "携程", "飞猪", "Google Flights"}
    for url in urls.values():
        assert url.isascii() and " " not in url and url.startswith("https://")
        assert "2027-01-20" in url
        assert ("2027-01-25" in unquote_plus(url)) == bool(back)
    assert "哈尔滨" in unquote_plus(urls["飞猪"])
    assert ("round-" if back else "oneway-") + "szx-hrb" in urls["携程"]
    assert "SZX" in urls["Google Flights"] and "HRB" in urls["Google Flights"]


@pytest.mark.parametrize("src,dst,departure,arrival,suffix", [
    ("SZX", "HRB", "深圳", "哈尔滨", ""),
    ("HKG", "HRB", "香港", "哈尔滨", "_inter"),
    ("SZX", "MFM", "深圳", "澳门", "_inter"),
    ("SZX", "TSA", "深圳", "台北", "_inter"),
    ("SZX", "TYO", "深圳", "东京", "_inter"),
])
@pytest.mark.parametrize("back,page", [(None, "oneway_list"), ("2027-01-25", "roundtrip_list")])
def test_qunar(src, dst, departure, arrival, suffix, back, page):
    url = urlsplit(links(Route(src, dst, "2027-01-20", back))["去哪儿"])
    assert url.netloc == "flight.qunar.com"
    assert url.path == f"/site/{page}{suffix}.htm"
    expected = {
        "searchDepartureAirport": [departure],
        "searchArrivalAirport": [arrival],
        "searchDepartureTime": ["2027-01-20"],
        "fromCode": [src],
        "toCode": [dst],
    }
    if back:
        expected["searchReturnTime"] = [back]
    assert parse_qs(url.query, keep_blank_values=True) == expected
