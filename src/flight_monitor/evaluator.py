from datetime import UTC, datetime, timedelta

from .perks import match_perks
from .config import Baselines
from .models import (AirportComparison, Alert, Band, EvaluationResult, FlightOffer,
                     Route, RouteSnapshot, Tier, WatchItem, WatchSummary)


def eligible(watch: WatchItem, offer: FlightOffer) -> bool:
    names = set(offer.airlines)
    for leg in offer.legs:
        names.update((leg.carrier_code, leg.airline_name))
    return (offer.stops <= (0 if watch.nonstop_only else watch.max_stops)
            and not names.intersection(watch.excluded_airlines)
            and (not watch.preferred_airlines or bool(names.intersection(watch.preferred_airlines))))


def reference(route: Route, baselines: Baselines) -> Band | None:
    out = baselines.lookup(route.origin, route.destination, route.depart_date)
    if not route.return_date or not out:
        return out
    back = baselines.lookup(route.destination, route.origin, route.return_date) or out
    return Band(out.low_cny + back.low_cny, out.typical_low_cny + back.typical_low_cny,
                out.typical_high_cny + back.typical_high_cny)


def redeye_reason(watch: WatchItem, offer: FlightOffer) -> str:
    start, end = watch.redeye_start_hour, watch.redeye_end_hour
    reasons = []
    for (hour, minute), action in ((offer.legs[0].dep_time, "起飞"), (offer.legs[-1].arr_time, "到达")):
        if (hour - start) % 24 < (end - start) % 24:
            period = "凌晨" if hour < 6 else "深夜" if hour >= 22 else ""
            reasons.append(f"{hour:02}:{minute:02} {period}{action}")
    return "、".join(reasons)


def stopover_play(watch: WatchItem, offer: FlightOffer) -> tuple[str, bool]:
    choices = []
    for stop in offer.layovers:
        if not watch.layover_play_min_hours <= stop.duration_minutes / 60 <= watch.layover_play_max_hours:
            continue
        arr, dep = map(datetime.fromisoformat, (stop.arrival, stop.departure))
        overnight = stop.is_overnight and arr.hour <= 22 and dep.hour >= 6
        daylight = timedelta()
        for n in range((dep.date() - arr.date()).days + 1):
            day = arr.replace(hour=8, minute=0) + timedelta(days=n)
            daylight += max(timedelta(), min(day + timedelta(hours=14), dep) - max(day, arr))
        if overnight or daylight >= timedelta(minutes=360):
            label = f"🏙️ {stop.label} 可顺玩" + ("（过夜逛吃）" if overnight else "")
            choices.append((label, stop.city in watch.preferred_layover_cities))
    return max(choices, key=lambda pair: pair[1], default=("", False))


def evaluate(watch: WatchItem, snapshot: RouteSnapshot, baselines: Baselines,
             average: float | None = None, minimum: float | None = None,
             rules: list[dict] | None = None) -> list[EvaluationResult]:
    route, i = snapshot.route, snapshot.insights
    costs = watch.airport_transfer_cost_cny
    transfer = costs.get(route.origin, 0) + costs.get(route.destination, 0)
    band = reference(route, baselines) if watch.cabin == "economy" else None
    results = []
    candidates = [(o, redeye_reason(watch, o)) for o in snapshot.offers if eligible(watch, o)]
    normal = min((o.price_cny for o, reason in candidates if not reason), default=None)
    for offer, reason in candidates:
        p = offer.price_cny
        reasons = []
        score = 0
        target = watch.target_price_cny
        if target and p <= target:
            score += 5
            reasons.append(f"达到目标价 ¥{target:g}")
        elif target and p <= target * watch.ota_buffer_ratio:
            score += 2
            reasons.append("进入 OTA 缓冲区，去哪儿或携程可能已低于目标价")
        if i.typical_low and p <= i.typical_low:
            score += 2
            reasons.append(f"不高于 Google 典型下限 ¥{i.typical_low:g}")
        elif i.typical_high and p >= i.typical_high:
            reasons.append("达到或超过 Google 典型上限")
        if i.history_min and p <= 1.05 * i.history_min:
            score += 2
            reasons.append(f"接近或低于 60 天最低价 ¥{i.history_min:g}")
        elif i.history_avg and p < i.history_avg:
            score += 1
            reasons.append(f"低于 60 天均价 ¥{i.history_avg:.0f}")
        if band and p <= band.typical_low_cny:
            score += 2 if p <= band.low_cny else 1
            reasons.append("达到季节低价" if p <= band.low_cny else "不高于季节典型下限")
        if minimum and p < minimum:
            score += 2
            reasons.append(f"创本地跟踪新低，前低 ¥{minimum:g}")
        if average and p <= average * 0.9:
            score += 2
            reasons.append(f"较本地 7 天均价下跌 {1-p/average:.0%}")
        tier: Tier = "BUY" if score >= 5 else "WATCH" if score >= 2 else "WAIT"
        reasons = reasons or ["尚无明显低价信号"]
        offer.is_redeye = bool(reason)
        offer.perks = match_perks(offer, rules)
        override = penalized = False
        if watch.avoid_redeye and reason:
            ratio = watch.redeye_override_ratio
            override = any(base is not None and p <= base * ratio for base in (normal, target))
            penalized = not override
            if override:
                reasons.insert(0, f"⚡ 红眼神价豁免（低于正常/目标价{ratio * 100:g}%）")
            else:
                tier = "WAIT"
                reasons.insert(0, f"🌙 红眼降权（{reason}，未达半价豁免）")
        label, preferred = stopover_play(watch, offer)
        results.append(EvaluationResult(route, offer, i, p + transfer, band, tier, reasons, score,
                                        offer.is_redeye, reason, penalized, override,
                                        bool(label), label, preferred, offer.perks))
    return sorted(results, key=lambda r: (r.redeye_penalized, r.offer.price_cny))


def summarize(watch: WatchItem, results: list[EvaluationResult]) -> WatchSummary:
    ranked = sorted(results, key=lambda r: (r.redeye_penalized, r.effective_price_cny, r.offer.stops, r.offer.total_duration_minutes))
    dates, airports = {}, {}
    for r in ranked:
        dates.setdefault(r.route.depart_date, r)
        airports.setdefault((r.route.origin, r.route.destination), r)
    nonstop = next((r for r in ranked if not r.offer.stops), None)
    comparison = AirportComparison(list(airports.values()), ranked[0]) if ranked else None
    playable = [r for r in ranked if r.stopover_playable and not r.redeye_penalized]
    best = next((r for r in playable if r.preferred_stopover
                 and r.effective_price_cny <= playable[0].effective_price_cny + 150),
                playable[0] if playable else None)
    return WatchSummary(watch, results, list(dates.values())[:3], nonstop, comparison, best)


def should_notify(result: EvaluationResult, last: Alert | None, now: datetime | None = None) -> bool:
    if result.tier == "WAIT":
        return False
    return (last is None or (now or datetime.now(UTC)) - last.alerted_at >= timedelta(hours=24)
            or last.price_cny - result.offer.price_cny >= 50
            or (last.tier == "WATCH" and result.tier == "BUY"))
