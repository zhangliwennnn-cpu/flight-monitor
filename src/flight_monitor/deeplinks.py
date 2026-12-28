from urllib.parse import urlencode

from .models import Route

MAINLAND_CITIES = {
    "HRB": "哈尔滨", "SZX": "深圳", "PEK": "北京", "PKX": "北京", "BJS": "北京",
    "PVG": "上海", "SHA": "上海", "CAN": "广州", "CTU": "成都", "TFU": "成都",
    "CKG": "重庆", "XIY": "西安", "HGH": "杭州", "NKG": "南京", "WUH": "武汉",
    "XMN": "厦门", "CSX": "长沙", "SYX": "三亚", "KMG": "昆明", "TAO": "青岛",
    "DLC": "大连", "SHE": "沈阳", "TSN": "天津", "HAK": "海口", "URC": "乌鲁木齐",
    "CGQ": "长春", "CGO": "郑州", "TNA": "济南", "FOC": "福州", "NGB": "宁波",
    "NNG": "南宁", "KWL": "桂林", "KWE": "贵阳", "KHN": "南昌", "HFE": "合肥",
    "SJW": "石家庄", "TYN": "太原", "HET": "呼和浩特", "LHW": "兰州", "INC": "银川",
    "XNN": "西宁", "LXA": "拉萨", "ZUH": "珠海", "SWA": "揭阳", "WUX": "无锡",
}

CITIES = {
    **MAINLAND_CITIES,
    "HKG": "香港", "MFM": "澳门", "TPE": "台北", "TSA": "台北", "KHH": "高雄",
    "NRT": "东京", "HND": "东京", "TYO": "东京", "KIX": "大阪", "ICN": "首尔",
    "SIN": "新加坡", "BKK": "曼谷", "KUL": "吉隆坡",
}


def links(route: Route) -> dict[str, str]:
    src, dst, day, back = route.origin, route.destination, route.depart_date, route.return_date
    a, b = CITIES.get(src, src), CITIES.get(dst, dst)
    qunar_page = "roundtrip_list" if back else "oneway_list"
    if src not in MAINLAND_CITIES or dst not in MAINLAND_CITIES:
        qunar_page += "_inter"
    qunar = {
        "searchDepartureAirport": a,
        "searchArrivalAirport": b,
        "searchDepartureTime": day,
        "fromCode": src,
        "toCode": dst,
    }
    fliggy = dict(depCityName=a, arrCityName=b, depCity=src, arrCity=dst, depDate=day,
                  tripType="1" if back else "0")
    if back:
        qunar["searchReturnTime"] = back
        fliggy["returnDate"] = back
    trip = "round" if back else "oneway"
    dates = f"{day},{back}" if back else day
    query = f"Flights from {src} to {dst} on {day}" + (f" returning {back}" if back else " one way")
    return {
        "去哪儿": f"https://flight.qunar.com/site/{qunar_page}.htm?{urlencode(qunar)}",
        "携程": f"https://flights.ctrip.com/online/list/{trip}-{src.lower()}-{dst.lower()}?"
                + urlencode(dict(depdate=dates, cabin="y_s_c_f", adult=1, child=0, infant=0)),
        "飞猪": "https://sjipiao.fliggy.com/flight_search_result.htm?" + urlencode(fliggy),
        "Google Flights": "https://www.google.com/travel/flights?" + urlencode(dict(q=query, hl="zh-CN", curr="CNY")),
    }
