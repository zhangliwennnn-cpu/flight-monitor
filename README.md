# 机票价格监测 · flight-monitor

面向 **哈尔滨（HRB）↔ 深圳（SZX）/ 香港（HKG）** 及深港出发旅行航线的轻量免登录机票监控工具。基于 Google Flights 实时票价与 60 天历史价格走势，内置深港接驳成本换算、红眼航班降权与半价神价豁免、中转顺玩识别、8 大航司/机场免费中转食宿权益匹配，以及可离线打开的现代中文 Web 仪表盘。

## 核心能力（v1.1）

- **深港两地联合比价**：自动叠加深圳/香港机场接驳费（默认 `SZX: ¥0 / HKG: ¥120`），按真实到手总成本横向对比。
- **往年 / 同期与 60 天历史对比**：提取 Google Flights 同期典型区间与 60 天真实历史走势，叠加本地季节基准（`baselines.yaml`）与 SQLite 持续追踪快照。
- **红眼时段降权 + 半价豁免**：默认对起飞或落地落在 `00:00–05:00` 的红眼航班降权（不抢占首选推荐、不触发弹窗提醒）；仅当票价低于同日正常时段最低价或目标价的 **55%**（可配）时触发 `⚡ 红眼神价豁免`。
- **中转城市展开 + 顺玩推荐（`🏙️ 中转可逛`）**：完整展示中转城市与停留时长（如 `青岛 TAO · 10.5h`），自动识别 6–24 小时适合出机场逛吃或过夜的中转方案，并在面板顶部单独列出「最佳中转顺玩方案」。
- **航司 / 机场免费中转食宿库（`transit_perks.yaml`）**：覆盖山航（SC）、南航（CZ）、国航（CA）、东航（MU）、海航（HU）、厦航（MF）、川航（3U）、深航（ZH）及「中转旅客服务通」枢纽机场补贴，自动标注 `🏨 免费中转住宿` / `🍽️ 免费餐食` / `🛋️ 贵宾室` 及预约提醒。
- **现代交互式中文 Web 仪表盘 + 离线静态报告**：
  - `./run_web.sh`（默认 `http://127.0.0.1:8766`）提供明暗主题、逐日价格对比图、60 天历史走势图、筛选条（隐藏红眼 / 仅直飞 / 中转顺玩 / 免费食宿）、卡片/表格切换，以及网页内直接编辑航线与一键巡检；
  - 每次巡检同步导出 `reports/latest.md` 与独立离线静态页面 `reports/dashboard.html`（零外部 CDN，双击即可看图表）。
- **第三方平台核价直达**：附带 **携程 / 飞猪 / Google Flights** 同日比价链接（注：去哪儿 PC/H5 网页版已于 2026 年 10–11 月停服，目前仅支持去哪儿 App 查价）。

## 快速开始

需要 Python 3.11+。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

如已建好 `.venv`，可直接运行脚本：

```sh
# 完整巡检并更新 reports/latest.md 与 reports/dashboard.html
./run_monitor.sh

# 仅先试跑首日 2 个出发地（不弹通知）
./run_monitor.sh --max-dates 1 --no-notify

# 启动本地交互式 Web 控制台（默认 http://127.0.0.1:8766）
./run_web.sh
```

## 常用命令

```sh
export PYTHONPATH="$PWD/src"
.venv/bin/python -m flight_monitor list
.venv/bin/python -m flight_monitor check --watch-id hkg-szx-to-hrb-2027-01-late
.venv/bin/python -m flight_monitor serve --port 8766
.venv/bin/python -m flight_monitor add --id tokyo-may --name 五一深港往返东京 \
  --origins SZX,HKG --destinations TYO --date-start 2027-05-01 --date-end 2027-05-03 \
  --trip-type round-trip --stay-days 5,7 --target-price 2600 --max-stops 1
.venv/bin/python -m flight_monitor history --watch-id hkg-szx-to-hrb-2027-01-late --limit 20
.venv/bin/python -m flight_monitor report
```

## 配置文件说明

- `watchlist.yaml`：监控航线清单，支持 `avoid_redeye`、`redeye_start_hour`、`redeye_end_hour`、`redeye_override_ratio`、`layover_play_min_hours`、`layover_play_max_hours`、`preferred_layover_cities`、`airport_transfer_cost_cny` 等参数。
- `baselines.yaml`：经济舱单程季节参考价（可按实际观测微调）。
- `transit_perks.yaml`：航司与枢纽机场免费中转食宿规则库（仅作初筛提示，出票与预约前请以航司官方 App / 客服确认为准）。

## 通知渠道

- **macOS 桌面通知**：默认在触发新的 `🔥 BUY` / `👀 WATCH` 买点时通过 `osascript` 发送，同航线同价位 24 小时内去重冷却（降价 ≥¥50 或升档至 `BUY` 会立即重推）。
- **可选手机推送**：在运行环境中注入 `FLIGHT_MONITOR_BARK_URL` 或 `FLIGHT_MONITOR_WEBHOOK_URL` 即可启用，未设置时自动跳过。

## 测试

```sh
.venv/bin/pytest -q
```
