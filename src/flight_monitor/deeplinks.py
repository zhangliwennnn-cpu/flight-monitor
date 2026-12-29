from urllib.parse import urlencode

from .models import Route

from .airports import CITIES


def links(route: Route) -> dict[str, str]:
    src, dst, day, back = route.origin, route.destination, route.depart_date, route.return_date
    a, b = CITIES.get(src, src), CITIES.get(dst, dst)
    fliggy = dict(depCityName=a, arrCityName=b, depCity=src, arrCity=dst, depDate=day,
                  tripType="1" if back else "0")
    if back:
        fliggy["returnDate"] = back
    trip = "round" if back else "oneway"
    dates = f"{day},{back}" if back else day
    query = f"Flights from {src} to {dst} on {day}" + (f" returning {back}" if back else " one way")
    return {
        "携程": f"https://flights.ctrip.com/online/list/{trip}-{src.lower()}-{dst.lower()}?"
                + urlencode(dict(depdate=dates, cabin="y_s_c_f", adult=1, child=0, infant=0)),
        "飞猪": "https://sjipiao.fliggy.com/flight_search_result.htm?" + urlencode(fliggy),
        "Google Flights": "https://www.google.com/travel/flights?" + urlencode(dict(q=query, hl="zh-CN", curr="CNY")),
    }
