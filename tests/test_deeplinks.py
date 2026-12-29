from urllib.parse import parse_qs, unquote_plus, urlsplit

import pytest

from flight_monitor.deeplinks import links
from flight_monitor.models import Route


@pytest.mark.parametrize("back", [None, "2027-01-25"])
def test_links(back):
    urls = links(Route("SZX", "HRB", "2027-01-20", back))
    assert set(urls) == {"携程", "飞猪", "Google Flights"}
    for url in urls.values():
        assert url.isascii() and " " not in url and url.startswith("https://")
        assert "2027-01-20" in url
        assert ("2027-01-25" in unquote_plus(url)) == bool(back)
    assert "哈尔滨" in unquote_plus(urls["飞猪"])
    assert ("round-" if back else "oneway-") + "szx-hrb" in urls["携程"]
    assert "SZX" in urls["Google Flights"] and "HRB" in urls["Google Flights"]


@pytest.mark.parametrize("src,dst,departure,arrival", [
    ("SZX", "HRB", "深圳", "哈尔滨"), ("HKG", "HRB", "香港", "哈尔滨"),
    ("SZX", "MFM", "深圳", "澳门"), ("SZX", "TSA", "深圳", "台北"),
    ("SZX", "TYO", "深圳", "东京"), ("JJN", "TNA", "泉州", "济南"),
])
@pytest.mark.parametrize("back", [None, "2027-01-25"])
def test_fliggy(src, dst, departure, arrival, back):
    urls = links(Route(src, dst, "2027-01-20", back))
    assert all("qunar" not in u for u in urls.values())
    args = parse_qs(urlsplit(urls["飞猪"]).query)
    assert args["depCityName"] == [departure] and args["arrCityName"] == [arrival]
    assert args.get("returnDate") == ([back] if back else None)
