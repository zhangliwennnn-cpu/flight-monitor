# 机票价格监测 · flight-monitor

面向 **哈尔滨（HRB）↔ 深圳（SZX）/ 香港（HKG）** 及深港出发旅行航线的轻量免登录机票监控工具。基于 Google Flights 实时票价与 60 天历史价格走势，内置深港接驳成本换算、红眼航班降权与半价神价豁免、中转顺玩识别、8 大航司/机场免费中转食宿权益匹配，以及可离线打开的现代中文 Web 仪表盘。

## 核心能力（v1.3）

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

## 实时搜任意航线（日本/新加坡等）

1. 运行 `./run_web.sh`，打开 [机票雷达](http://127.0.0.1:8766)。默认同时查深圳和香港，也可以点选单个出发地，或删掉标签后输入城市名、拼音或机场代码。
2. 想去日本，输入「日本」选择东京全部机场、成田、羽田或大阪关西。去新加坡参赛，点「🇸🇬 新加坡」，选出发日期，把默认的 5 天改成实际停留天数。结束日期指可选的**最后出发日**，返程日由每个出发日加停留天数计算。
3. 可填目标价、限定直飞或调整红眼偏好。点「立即查价」看实时进度。每端可选 1–3 个机场，出发机场数 × 目的机场数 × 出发天数 × 停留选项数（单程按 1）最多 12 组。例如深港两地查东京和大阪，可同时比较 3 个出发日。
4. 即时查询只在本地服务内存保留最近 32 个任务，不写入监控清单或价格库。搜索卡的「加入长期监控」保存当前表单，也可在结果页点「把这次搜索加入长期监控」保存那次查询。系统自动生成名称和 ID。较长日期范围可直接保存。
5. 选中监控标签后点「刷新此航线」获取并记录报价，或用「全部巡检」更新所有启用项。编辑抽屉可调整接驳费、红眼和顺玩规则。删除仅移除监控配置，保留历史价格。

## 分享给朋友实时查票（`./share_with_friends.sh` / `./stop_share.sh`）

首次使用可用 `brew install cloudflared` 安装隧道工具。保持 Mac 联网且不休眠，在项目目录运行以下命令之一。

- `./share_with_friends.sh` 前台分享。把终端打印的 HTTPS 链接发给朋友，按 Ctrl+C 停止。
- `./share_with_friends.sh --background` 后台分享。等待约 15 秒获取链接，用 `./stop_share.sh` 关闭。启动失败可查看 `/tmp/flight-monitor-share-tunnel.log`。

[Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) 提供免费临时网址。**任何拿到链接的人都能查票**，请只发给信任的人，用完关闭。脚本只转发到独立的 `127.0.0.1:8767` 访客服务。**不要把管理端口 8766 暴露到公网**。

访客默认看不到监控清单和巡检记录，不能保存、修改、删除航线或发起巡检。手动启动 `./run_web.sh --port 8767 --public-search-only` 时，只有明确愿意公开已启用航线的日期、预算、备注和报价时才加 `--share-watchlist`。该参数只开放看板，管理接口仍禁用。

每次最多 8 组，全站同时最多 2 个任务，每个 IP 每 10 分钟最多 10 次。请保持回环地址绑定，限流依赖代理提供的 IP。相同航线、日期、舱位和经停条件共享 15 分钟报价缓存。查询结果凭随机任务 ID 读取，请勿转发状态链接。刷新访客页面会回到初始界面。

## GitHub Pages 免费公网看板部署说明

1. 将项目推到已启用 Actions 和 Pages 的 GitHub 仓库。**发布前检查隐私**，公开仓库和静态报告会暴露路线、日期、预算、备注等信息。只提交适合公开的配置，不要提交数据库、令牌或通知地址。
2. 在仓库 **Settings → Pages → Build and deployment** 中，把 **Source** 选为 **GitHub Actions**。确保默认分支包含 `.github/workflows/pages.yml` 和三个 YAML 配置文件。
3. 到 **Actions → Flight monitor Pages → Run workflow** 手动运行。部署成功后从 deploy 任务打开站点，Markdown 报告在站点的 `latest.md`。自动任务计划在北京时间每天 09:00 和 21:00 运行，实际开始时间可能延迟。
4. 云端只巡检仓库里的监控清单，不发送通知。跨次运行用 Actions 缓存恢复 SQLite 历史，缓存失效后会重新积累。站点只上传静态看板与报告，不能实时查价或改配置。本地更改需提交到仓库才能影响后续云端巡检。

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
