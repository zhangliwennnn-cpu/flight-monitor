import math
import re
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import indent

import yaml

from .models import Band, WatchItem

SEASONS = {"spring_festival", "peak_winter", "summer", "holiday", "off_season"}
REGIONS = {
    "east_asia": "TYO HND NRT KIX OSA NGO FUK CTS OKA CJU ICN GMP SEL PUS TPE TSA KHH".split(),
    "southeast_asia": "SIN BKK DMK KUL PEN HKT CNX SGN HAN DAD DPS CGK MNL CEB".split(),
    "europe_oceania": "LHR LON LGW CDG PAR FRA AMS FCO MAD MUC ZRH SYD MEL BNE AKL PER".split(),
}


def season(day: date) -> str:
    if date(2027, 1, 20) <= day <= date(2027, 2, 20):
        return "spring_festival"
    if day.month in (12, 1, 2):
        return "peak_winter"
    if day.month in (7, 8):
        return "summer"
    if (day.month == 5 and day.day <= 5) or (day.month == 10 and day.day <= 7):
        return "holiday"
    return "off_season"


@dataclass
class Baselines:
    routes: dict[str, dict[str, Band]]
    regions: dict[str, Band]

    def lookup(self, src: str, dst: str, day: str) -> Band | None:
        band = self.routes.get(f"{src}-{dst}", {}).get(season(date.fromisoformat(day)))
        if band or src not in ("SZX", "HKG"):
            return band
        region = next((k for k, codes in REGIONS.items() if dst in codes), "domestic_default")
        return self.regions.get(region)


def _number(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1e308 and math.isfinite(value)


def _codes(value: object) -> bool:
    return (isinstance(value, list) and bool(value)
            and all(isinstance(s, str) and re.fullmatch("[A-Z]{3}", s) for s in value)
            and len(set(value)) == len(value))


def _watch(row: dict) -> WatchItem:
    try:
        row = dict(row)
        row.setdefault("date_end", row["date_start"])
        for key in ("date_start", "date_end"):
            row[key] = date.fromisoformat(str(row[key]))
        w = WatchItem(**row)
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError(f"监控配置无效: {exc}") from exc
    if not all(isinstance(s, str) and s.strip() for s in (w.id, w.name)):
        raise ValueError("id 和 name 必须是非空字符串")
    if not _codes(w.origins) or not _codes(w.destinations) or set(w.origins) & set(w.destinations):
        raise ValueError(f"{w.id}: 请检查机场代码或重复航线")
    if w.date_end < w.date_start or w.trip_type not in ("one-way", "round-trip"):
        raise ValueError(f"{w.id}: 日期范围或行程类型无效")
    if (not isinstance(w.stay_days, list) or bool(w.stay_days) != (w.trip_type == "round-trip")
            or any(type(n) is not int or n <= 0 or n > (date.max - w.date_end).days for n in w.stay_days)
            or len(set(w.stay_days)) != len(w.stay_days)):
        raise ValueError(f"{w.id}: 往返须指定不重复的正整数 stay_days，单程请留空")
    if w.currency != "CNY" or w.cabin not in ("economy", "premium-economy", "business", "first"):
        raise ValueError(f"{w.id}: 仅支持人民币和标准舱位")
    if (type(w.max_stops) is not int or w.max_stops < 0 or type(w.enabled) is not bool
            or type(w.nonstop_only) is not bool or not isinstance(w.notes, str)):
        raise ValueError(f"{w.id}: 经停次数或配置类型错误")
    if (w.target_price_cny is not None and (not _number(w.target_price_cny) or not w.target_price_cny)
            or not _number(w.ota_buffer_ratio) or w.ota_buffer_ratio < 1):
        raise ValueError(f"{w.id}: 目标价须为正，缓冲倍率须至少为 1")
    if (type(w.avoid_redeye) is not bool
            or any(type(h) is not int or not 0 <= h <= 23 for h in (w.redeye_start_hour, w.redeye_end_hour))
            or not _number(w.redeye_override_ratio) or not 0 < w.redeye_override_ratio <= 1):
        raise ValueError("红眼时段须为 0–23 点，豁免比例须大于 0 且不超过 1")
    if (not _number(w.layover_play_min_hours) or not _number(w.layover_play_max_hours)
            or w.layover_play_max_hours < w.layover_play_min_hours):
        raise ValueError("中转时长范围无效")
    costs = w.airport_transfer_cost_cny
    if not isinstance(costs, dict) or (costs and not _codes(list(costs))) or not all(map(_number, costs.values())):
        raise ValueError(f"{w.id}: 接驳费配置无效")
    for names in (w.preferred_airlines, w.excluded_airlines, w.preferred_layover_cities):
        if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
            raise ValueError(f"{w.id}: 航司和城市须为字符串列表")
    return w


def _validate(rows: list) -> list[WatchItem]:
    if not isinstance(rows, list):
        raise ValueError("watches 必须是列表")
    watches = [_watch(row) for row in rows]
    if len({w.id for w in watches}) != len(watches):
        raise ValueError("监控 id 重复")
    return watches


def load_watchlist(path: Path) -> list[WatchItem]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    return _validate(doc.get("watches") if isinstance(doc, dict) else doc)


def _dump(data: dict | list) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as out:
        out.write(text)
    Path(out.name).replace(path)


def save_watchlist(path: Path, watches: list[WatchItem]) -> None:
    rows = [asdict(w) for w in watches]
    _validate(rows)
    _save(path, _dump({"watches": rows}))


def delete_watch(path: Path, watch_id: str) -> bool:
    if not path.exists():
        return False
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows = doc.get("watches") if isinstance(doc, dict) else doc
    watches = _validate(rows)
    for index, watch in enumerate(watches):
        if watch.id == watch_id:
            del rows[index]
            break
    else:
        return False
    _save(path, _dump(doc))
    return True


def add_watch(path: Path, item: WatchItem) -> None:
    if not path.exists():
        save_watchlist(path, [item])
        return
    original = path.read_text(encoding="utf-8")
    doc = yaml.safe_load(original)
    if doc is None:
        save_watchlist(path, [item])
        return
    rows = doc.get("watches") if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError("watches 必须是列表")
    new_row = asdict(item)
    _validate([*rows, new_row])

    # Keep comments and formatting for ordinary block sequences. Verify the
    # complete proposed document before replacing the original file.
    node = yaml.compose(original, Loader=yaml.SafeLoader)
    if isinstance(node, yaml.MappingNode):
        node = next((value for key, value in node.value if key.value == "watches"), None)
    if isinstance(node, yaml.SequenceNode) and not node.flow_style:
        text = original.rstrip() + "\n\n" + indent(_dump([new_row]), " " * node.start_mark.column)
        expected: list | dict = [*rows, new_row]
        if isinstance(doc, dict):
            expected = {**doc, "watches": expected}
        try:
            if yaml.safe_load(text) == expected:
                _save(path, text)
                return
        except yaml.YAMLError:
            pass
    updated = [*rows, new_row]
    _save(path, _dump({**doc, "watches": updated} if isinstance(doc, dict) else updated))


def _band(row: dict) -> Band:
    try:
        band = Band(**row)
    except TypeError as exc:
        raise ValueError("基准价格字段错误") from exc
    if not all(map(_number, row.values())) or not 0 < band.low_cny <= band.typical_low_cny <= band.typical_high_cny:
        raise ValueError("基准价格必须为正且递增")
    return band


def _baselines(doc: dict) -> Baselines:
    if not isinstance(doc, dict) or not doc or set(doc) - {"routes", "regions"}:
        raise ValueError("基准配置须包含 routes 或 regions")
    routes, regions = doc.get("routes", {}), doc.get("regions", {})
    if not isinstance(routes, dict) or not isinstance(regions, dict) or set(regions) - {*REGIONS, "domestic_default"}:
        raise ValueError("基准区域无效")
    for key, bands in routes.items():
        if not re.fullmatch("[A-Z]{3}-[A-Z]{3}", str(key)) or not isinstance(bands, dict) or set(bands) - SEASONS:
            raise ValueError(f"基准航线或季节错误: {key}")
    return Baselines({k: {s: _band(b) for s, b in v.items()} for k, v in routes.items()},
                     {k: _band(b) for k, b in regions.items()})


def load_baselines(path: Path) -> Baselines:
    return _baselines(yaml.safe_load(path.read_text(encoding="utf-8")))


def save_baselines(path: Path, baselines: Baselines) -> None:
    data = asdict(baselines)
    _baselines(data)
    _save(path, _dump(data))
