#!/usr/bin/env bash
# 本机运行一次 0-Token 巡检，并将最新静态看板同步发布到 GitHub Pages
set -euo pipefail
cd "$(dirname "$0")"

./run_monitor.sh "$@"

mkdir -p site
cp reports/dashboard.html site/index.html
cp reports/latest.md site/latest.md

git add site/index.html site/latest.md
if git diff --cached --quiet; then
  echo "看板内容无变化，跳过推送。"
  exit 0
fi

git commit -m "chore(pages): refresh flight dashboard $(date '+%Y-%m-%d %H:%M')"
git push origin main
echo "已推送更新，GitHub Pages 将在约 30 秒内自动刷新。"
