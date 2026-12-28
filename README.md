# 机票价格监测 · flight-monitor

用 Google Flights 跟踪一名成人的人民币报价，在本地保存历史，生成中文 Markdown 报告。默认监测 **2027 年 1 月 20–31 日深圳、香港出发至哈尔滨** 的单程票，最多一次经停。每次完整检查发起 24 个查询，重试另计。

## 快速开始

需要 Python 3.11+。已在 Python 3.13.13 和 fast-flights 3.1.0 上做离线测试。新环境可在项目根目录安装：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/flight-monitor list
```

如果已有包含依赖的 `.venv`，可以直接运行，无需安装项目：

```sh
export PYTHONPATH="$PWD/src"
.venv/bin/python -m flight_monitor list
./run_monitor.sh --max-dates 1 --no-notify
.venv/bin/python -m flight_monitor report
```

`check` 会联网。先用上述命令检查首日两个出发地，再打开 `reports/latest.md` 核对。用 `./run_monitor.sh` 执行完整检查。脚本自动进入项目目录，可在 cron 中直接使用脚本的绝对路径。建议错开运行时间，避免多个进程同时发送提醒。

## 常用命令

安装后可用 `flight-monitor` 入口。以下命令假设已激活虚拟环境。

```sh
flight-monitor list --config watchlist.yaml
flight-monitor check --watch-id hkg-szx-to-hrb-2027-01-late --delay 1.2 --json
flight-monitor check --config watchlist.yaml --baselines baselines.yaml \
  --db data/prices.db --reports-dir reports --max-dates 2 --no-notify
flight-monitor add --config watchlist.yaml --id tokyo-april --name 四月东京 \
  --origins SZX,HKG --destinations TYO --date-start 2027-04-10 --date-end 2027-04-12 \
  --trip-type round-trip --stay-days 5,7 --target-price 2500 --max-stops 1
flight-monitor history --watch-id hkg-szx-to-hrb-2027-01-late --limit 20
flight-monitor report --reports-dir reports
```

- `add` 默认单程，省略 `--date-end` 只查一天，`--nonstop-only` 只看直飞。重复 ID 会被拒绝。
- `--max-dates` 限制每个监控项的去程日期数，保留所有机场组合和停留天数。默认间隔 0.8 秒加随机延迟，单次查询失败最多重试两次。
- `--json` 输出运行状态、报价、评分和报告路径。部分查询失败时状态为 `partial`，其余日期继续执行。全部查询失败或配置出错返回非零退出码。无匹配报价会写入报告。
- 报告按北京时间写入 `reports/YYYY-MM-DD_HHMM.md` 并更新 `latest.md`。同一分钟再次运行会覆盖该分钟的报告。SQLite 时间为 UTC。

## 配置与比价

`watchlist.yaml` 中的 `watches` 是列表。仓库包含一个已启用的单程监控和两个停用的往返模板。最小单程示例：

```yaml
watches:
  - id: winter
    name: 深港飞哈尔滨
    origins: [SZX, HKG]
    destinations: [HRB]
    date_start: "2027-01-20"
    date_end: "2027-01-31"
    target_price_cny: 1400
    ota_buffer_ratio: 1.12
    airport_transfer_cost_cny: {SZX: 0, HKG: 120}
```

- 起止日期均包含在内。往返设置 `trip_type: round-trip` 和 `stay_days: [5, 7]`，分别查询停留 5 天与 7 天。目标价按往返总价填写。往返搜索页通常只显示去程航段，需另行核实返程时刻与经停。
- `cabin` 可选 `economy`、`premium-economy`、`business`、`first`。仅支持 `currency: CNY`。非空 `preferred_airlines` 要求至少匹配一家，`excluded_airlines` 匹配任一即排除。使用航司代码或页面航司全名。更改舱位或主要筛选条件时建议换 ID，以免混用历史。
- 按票价加起点和终点各自的接驳费排序，每端只计一次。香港票价 1,300 元加接驳 120 元，实际比深圳 1,350 元贵 70 元。报告列出各机场最低总成本、三个最低价出发日及最便宜的直飞选项。
- **去哪儿核价**。目标 1,400 元时，Google 报价不超过 1,568 元即进入 1.12 倍缓冲区。点击报告中的去哪儿、携程、飞猪和 Google Flights 链接，核对机场、日期、航班号、含税总价、行李和退改条件。系统未抓取 OTA 实价，不自动下单。第三方网站可能重定向或忽略预填参数。

## 评分和提醒

每条报价独立评分，使用原始票价。5 分起为 🔥 BUY，2–4 分为 👀 WATCH，低于 2 分为 ⏳ WAIT。多个信号叠加也能在目标价以上触发 BUY，请自行核实预算。

|依据|分值|
|---|---|
|达到目标价，或仅进入 OTA 缓冲区|5 或 2|
|不高于 Google 典型下限|2|
|不超过 Google 近 60 天最低价的 105%，或仅低于均价|2 或 1|
|达到季节低价，或仅达到季节典型下限|2 或 1|
|刷新本地历史最低价|2|
|比本地过去 7 天均价至少低 10%|2|

Google 典型价和历史点取自搜索页，可能缺失或不足 60 天。本地历史按监控 ID、起终点、去返日期隔离，取此前每次运行的最低合格票价求均值。首次查询不计新低。

`baselines.yaml` 是**待校准的经济舱单程估算值**。优先查航线与季节，2027 年 1 月 20 日至 2 月 20 日优先匹配春节，其次按冬季、暑期、五一、国庆和淡季划分。深港出发且无专属航线时按目的地区域匹配，未收录的代码使用国内默认档。往返相加，缺返程参考时使用去程档估算返程。请按实际观测调整价格和后续年份的春节窗口。

每个行程只提醒最低合格票价，BUY 和 WATCH 合并推送。24 小时内仅在较上次提醒降价至少 50 元或 WATCH 升至 BUY 时再提醒。至少一个渠道成功后记录冷却。`--no-notify` 关闭所有渠道，仍保存报价和报告。

- macOS 使用 `osascript`，需要允许桌面通知。
- 手机推送可在运行进程的环境中设置 `FLIGHT_MONITOR_BARK_URL` 为支持 JSON POST 的完整设备推送地址，或设置 `FLIGHT_MONITOR_WEBHOOK_URL` 为接收 `title` 和 `body` 的 HTTPS 地址。两者可同时启用。未设置时跳过。请通过系统环境安全注入地址，程序不自动加载 .env。通知包含行程和价格。

## 实现与测试

`config` 校验配置，`google_flights` 用 fast-flights 构造查询和获取 HTML，自行解析 ds:1 的最佳航班、其他航班与价格洞察。`evaluator` 负责筛选评分和比价，`storage` 以 SQLite WAL 保存运行、报价、洞察和提醒记录。`notifier` 和 `deeplinks` 生成报告、核价链接和通知，`cli` 串联流程。

Google 页面结构可能变化。连续无报价或缺失脚本时查看报告中的异常记录，降低查询频率并检查页面结构。离线测试使用合成 HTML 和临时数据库，禁止真实抓取和推送。

```sh
.venv/bin/pytest -q
```
