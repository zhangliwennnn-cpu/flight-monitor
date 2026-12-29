import os
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import httpx

from .deeplinks import links
from .models import LABELS, EvaluationResult, WatchSummary


def tags(r: EvaluationResult) -> str:
    labels = []
    if r.is_redeye:
        labels.append("🌙 红眼降权" if r.redeye_penalized else "⚡ 红眼神价豁免" if r.redeye_override else "🌙 红眼")
    if r.stopover_playable:
        labels.append("🏙️ 中转可逛")
    icons = {"hotel": "🏨", "meal": "🍽️", "bus": "🚌", "airport": "🎫", "lounge": "🛋️"}
    labels.extend(f"{icons[p.kind]} {p.title}" for p in r.perks)
    return " · ".join(labels)


def connection(r: EvaluationResult) -> str:
    return " / ".join(s.label for s in r.offer.layovers) or (
        f"{r.offer.stops} 次经停" if r.offer.stops else "直飞")


def pick(r: EvaluationResult) -> str:
    numbers = "/".join(r.offer.flight_numbers) or "航班待核实"
    return f"{r.route} {numbers} ¥{r.offer.price_cny:g}（含接驳 ¥{r.effective_price_cny:g}）{connection(r)} {tags(r)}".rstrip()


def _range(low: float | None, high: float | None) -> str:
    return f"{low:g}–{high:g}" if low and high else "—"


def _cell(value: str) -> str:
    return " ".join(value.splitlines()).replace("|", r"\|")


def _detail(r: EvaluationResult) -> str:
    o, i, band, route = r.offer, r.insights, r.baseline, r.route
    days = route.depart_date + (f" / {route.return_date}" if route.return_date else "")
    first, last = o.legs[0], o.legs[-1]
    offset = (date.fromisoformat(last.arr_date) - date.fromisoformat(first.dep_date)).days
    day_marker = f"{offset:+d}天 " if offset else ""
    times = f"{first.departure[11:]}–{day_marker}{last.arrival[11:]}"
    names = o.airlines or [leg.airline_name or leg.carrier_code for leg in o.legs]
    columns = [
        days, f"{route.origin}→{route.destination}", "/".join(names), "/".join(o.flight_numbers),
        times, connection(r), tags(r), f"¥{o.price_cny:g}",
        _range(i.typical_low, i.typical_high), _range(i.history_min, i.history_max),
        _range(band.typical_low_cny, band.typical_high_cny) if band else "—",
        LABELS[r.tier] + " · " + "，".join(r.reasons),
    ]
    return "|" + "|".join(map(_cell, columns)) + "|"


def render(summaries: list[WatchSummary], issues: list[str], stamp: str) -> str:
    lines = [f"# 机票监测 · {stamp}", ""]
    all_results = [r for s in summaries for r in s.results]
    if all_results:
        best = min(all_results, key=lambda r: (r.redeye_penalized, list(LABELS).index(r.tier), r.effective_price_cny))
        lines += [f"> **{LABELS[best.tier]}** · {pick(best)}", "> " + "，".join(best.reasons)]
    else:
        lines.append("> 暂无可用报价，请查看查询记录。")
    lines += ["", "金额为人民币。往返显示总价，航班与经停信息以去程为准。季节参考为估算，最终含税价、行李额及中转权益资格请在下单前核实。去哪儿仅支持 App 查价。"]
    for s in summaries:
        lines += ["", f"## {s.watch.name}", ""]
        lines += ["**最佳中转顺玩方案** " + (pick(s.best_stopover) if s.best_stopover else "暂无"), ""]
        if not s.comparison:
            lines.append("暂无符合条件的航班。")
            continue
        lines.append("### 含接驳费最低的出发日期")
        for r in s.top_dates:
            lines.append(f"- **{LABELS[r.tier]}** {pick(r)}")
        lines += ["", "**最低直飞** " + (pick(s.nonstop) if s.nonstop else "暂无"),
                  "", "### 机场成本比较", "", "|日期与航线|含税票价|接驳费|合计|与推荐差价|",
                  "|---|---:|---:|---:|---:|"]
        for r in s.comparison.options:
            p, cost = r.offer.price_cny, r.effective_price_cny
            lines.append(f"|{r.route}|{p:g}|{cost-p:g}|**{cost:g}**|{cost-s.comparison.winner.effective_price_cny:g}|")
        lines += ["", "### 逐日航班", "",
                  "|日期|出发地→目的地|航司|航班号|起降时间|直飞/中转城市及时长|标签|含税价|Google 同期典型价|60天历史区间|季节参考|建议|",
                  "|---|---|---|---|---|---|---|---:|---|---|---|---|"]
        lines.extend(map(_detail, s.results))
        lines += ["", "### 同日核价", ""]
        for route in dict.fromkeys(r.route for r in s.results):
            urls = " · ".join(f"[{name}]({url})" for name, url in links(route).items())
            lines.append(f"- {route}　{urls}")
    if issues:
        lines += ["", "## 查询异常或无匹配结果", "", *(f"- {issue}" for issue in issues)]
    return "\n".join(lines) + "\n"


def save_report(directory: Path, summaries: list[WatchSummary], issues: list[str]) -> Path:
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    report = directory / now.strftime("%Y-%m-%d_%H%M.md")
    text = render(summaries, issues, now.strftime("%Y-%m-%d %H:%M 北京时间"))
    directory.mkdir(parents=True, exist_ok=True)
    for path in (report, directory / "latest.md"):
        with NamedTemporaryFile("w", dir=directory, encoding="utf-8", delete=False) as out:
            out.write(text)
        Path(out.name).replace(path)
    from .web import build_dashboard, render_html
    from .config import _save
    _save(directory / "dashboard.html", render_html(build_dashboard(summaries, now.isoformat(), issues)))
    return report


def notify(title: str, body: str) -> bool:
    """Pass text as argv, never interpolate it into AppleScript or log webhook URLs."""
    sent = False
    if sys.platform == "darwin" and shutil.which("osascript"):
        script = "on run argv\n display notification (item 2 of argv) with title (item 1 of argv)\nend run"
        try:
            subprocess.run(["osascript", "-e", script, "--", title, body],
                           capture_output=True, timeout=8, check=True)
            sent = True
        except (OSError, subprocess.SubprocessError):
            print("桌面通知失败", file=sys.stderr)
    for key in ("FLIGHT_MONITOR_BARK_URL", "FLIGHT_MONITOR_WEBHOOK_URL"):
        url = os.getenv(key)
        if url:
            try:
                response = httpx.post(url, json={"title": title, "body": body}, timeout=8)
                response.raise_for_status()
                if key.endswith("BARK_URL") and response.json().get("code") != 200:
                    raise ValueError("Bark rejected notification")
                sent = True
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, AttributeError):
                print(f"{key} 通知失败", file=sys.stderr)
    return sent
