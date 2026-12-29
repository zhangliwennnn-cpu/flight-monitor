from functools import cache
from pathlib import Path

import yaml

from .airports import MAINLAND_CITIES
from .models import FlightOffer, TransitPerk


def is_intl_or_hm_tw(origin: str, destination: str) -> bool:
    return origin not in MAINLAND_CITIES or destination not in MAINLAND_CITIES


def load_perks(path: Path = Path("transit_perks.yaml")) -> list[dict]:
    rules = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(rules, list):
        raise ValueError("中转权益配置须为规则列表")
    for r in rules:
        if (not isinstance(r, dict) or not isinstance(r.get("hubs"), list) or not r.get("title")
                or r.get("kind") not in ("hotel", "meal", "lounge", "bus", "airport")
                or (r["kind"] != "airport" and not r.get("carrier"))):
            raise ValueError(f"无效的中转权益规则 {r}")
        for key in ("hours", "intl_hours", "domestic_night"):
            if key in r and (not isinstance(r[key], list) or len(r[key]) != 2
                             or not all(type(n) in (int, float) and n >= 0 for n in r[key])):
                raise ValueError(f"无效的中转时段 {key}")
    return rules


@cache
def _defaults():
    return load_perks(Path(__file__).resolve().parents[2] / "transit_perks.yaml")


def match_perks(offer: FlightOffer, rules: list[dict] | None = None) -> list[TransitPerk]:
    matches = []
    for a, b, stop in zip(offer.legs, offer.legs[1:], offer.layovers):
        hub = stop.airport_code
        if hub != b.origin_code or stop.duration_minutes <= 0:
            continue
        intl = is_intl_or_hm_tw(a.origin_code, b.dest_code)
        for r in rules if rules is not None else _defaults():
            carrier = r.get("carrier")
            if hub not in r["hubs"] or (carrier and not a.carrier_code == b.carrier_code == carrier):
                continue
            if (r.get("intl_only") and not intl or r.get("overnight") and not stop.is_overnight
                    or r.get("same_day") and stop.is_overnight):
                continue
            if not intl and "domestic_night" in r:
                start, end = r["domestic_night"]
                if not stop.is_overnight or a.arr_time[0] < start or b.dep_time[0] < end:
                    continue
            bounds = r.get("intl_hours") if intl else None
            low, high = bounds or r.get("hours", (0, float("inf")))
            if low <= stop.duration_minutes / 60 <= high:
                tip = r.get("booking_tip", "请在航司App或微信「中转旅客服务通」查询领取条件")
                matches.append(TransitPerk(carrier or hub, r["kind"], r["title"],
                                           f"{stop.city} {hub} " + r.get("detail", ""), tip))
    return matches
