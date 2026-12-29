import pytest

from flight_monitor.perks import is_intl_or_hm_tw, match_perks


def test_sc(connection):
    assert is_intl_or_hm_tw("HKG", "HRB") and not is_intl_or_hm_tw("JJN", "HRB")
    hotel, airport = match_perks(connection())
    assert hotel.provider == "SC" and hotel.kind == "hotel" and "324" in hotel.booking_tip
    assert airport.kind == "airport" and "中转旅客服务通" in airport.booking_tip
    assert not match_perks(connection(hours=2))
    assert [p.kind for p in match_perks(connection(second="CA"))] == ["airport"]
    assert {p.kind for p in match_perks(connection(hub="TNA"))} == {"hotel", "bus", "meal", "airport"}


@pytest.mark.parametrize("carrier,hub,origin,start,hours,hotel", [
    ("SC", "TAO", "HKG", 20, 30, True), ("SC", "TAO", "SZX", 20, 30, False),
    ("SC", "TAO", "HKG", 9, 10, False), ("CZ", "CAN", "HKG", 9, 8, True),
    ("CZ", "CAN", "SZX", 22, 10, False), ("CZ", "CAN", "SZX", 23, 7, True),
    ("CZ", "WUH", "SZX", 23, 6, False), ("CA", "PEK", "SZX", 8, 6, True),
    ("CA", "PEK", "SZX", 8, 5.99, False), ("MU", "PVG", "SZX", 21, 48, True),
    ("HU", "HAK", "HKG", 8, 4, True), ("HU", "CKG", "SZX", 21, 11, False),
    ("MF", "JJN", "TPE", 21, 10, True), ("MF", "XMN", "SZX", 21, 10, False),
    ("3U", "TFU", "SZX", 22, 6, True), ("ZH", "SZX", "NRT", 12, 36, True),
    ("ZH", "SZX", "NRT", 12, 37, False),
])
def test_hotel_windows(connection, carrier, hub, origin, start, hours, hotel):
    matches = match_perks(connection(carrier, hub, origin, start, hours))
    assert any(p.kind == "hotel" for p in matches) == hotel


def test_non_hotel(connection):
    for code, airport, kind in [("3U", "TFU", "lounge"), ("MU", "PVG", "lounge"),
                                ("CZ", "WUH", "meal"), ("HU", "HAK", "meal")]:
        matches = match_perks(connection(code, airport, start=8, hours=2))
        assert [p.kind for p in matches] == [kind]
