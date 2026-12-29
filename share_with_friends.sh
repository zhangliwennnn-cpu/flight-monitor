#!/bin/bash
set -euC
cd "$(dirname "$0")"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/bin"
umask 077
bg=0
mode=cloudflare
for arg in "$@"; do
    case "$arg" in
        --background) bg=1 ;;
        --tailscale) mode=tailscale ;;
        *)
            echo "用法: ./share_with_friends.sh [--background] [--tailscale]" >&2
            exit 2
            ;;
    esac
done
if [[ $mode == cloudflare ]] && ! command -v cloudflared >/dev/null; then
    echo "未找到 cloudflared，请先运行 brew install cloudflared 再试。" >&2
    exit 1
fi
if [[ $mode == tailscale ]] && ! command -v tailscale >/dev/null; then
    echo "未找到 tailscale，请先安装并开启 Tailscale。" >&2
    exit 1
fi

base=/tmp/flight-monitor-share
log=$base-tunnel.log
web_log=$(mktemp "$base-web.XXXXXXXX")
web=
tunnel=
cleanup() {
    if [[ -n $tunnel ]]; then
        kill "$tunnel" 2>/dev/null || true
        if [[ $(cat "$base-tunnel.pid" 2>/dev/null) == "$tunnel" ]]; then rm -f "$base-tunnel.pid"; fi
    fi
    if [[ -n $web ]]; then
        kill "$web" 2>/dev/null || true
        if [[ $(cat "$base-web.pid" 2>/dev/null) == "$web" ]]; then rm -f "$base-web.pid"; fi
    fi
    rm -f "$web_log"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
for file in "$base-web.pid" "$base-tunnel.pid"; do
    if [[ -e $file || -L $file ]]; then
        echo "已有分享记录，请先运行 ./stop_share.sh。" >&2
        exit 1
    fi
done

# Only an instance which successfully bound 8767 prints this startup line.
nohup ./run_web.sh --host 127.0.0.1 --port 8767 --public-search-only --no-open >| "$web_log" 2>&1 </dev/null &
web=$!
for ((i=0; i<100; i++)); do
    if grep -q '^机票价格监控台 http://127.0.0.1:8767/' "$web_log"; then break; fi
    kill -0 "$web" 2>/dev/null || break
    sleep 0.1
done
if ! grep -q '^机票价格监控台 http://127.0.0.1:8767/' "$web_log" || ! kill -0 "$web" 2>/dev/null; then
    cat "$web_log" >&2
    echo "访客服务启动失败，请检查 8767 端口。未开启隧道。" >&2
    exit 1
fi
echo "$web" > "$base-web.pid"
rm -f "$web_log"
if [[ $mode == tailscale ]]; then
    if ! tailscale status >/dev/null 2>&1; then
        echo "Tailscale 当前未启动，请先在菜单栏打开 Tailscale 后重试。" >&2
        exit 1
    fi
    if [[ $bg -eq 1 ]]; then
        tailscale funnel --bg 8767
        trap - EXIT
        exit 0
    fi
    echo "正在通过 Tailscale Funnel 暴露访客查票页（按 Ctrl+C 停止分享）…" >&2
    tailscale funnel 8767
    exit 0
fi
# Create a new private log without following an existing /tmp symlink.
if [[ -f $log && -O $log && ! -L $log ]]; then rm -f "$log"; fi
if [[ -e $log || -L $log ]]; then echo "无法安全创建 $log" >&2; exit 1; fi
exec 3> "$log"
nohup cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8767 >&3 2>&1 </dev/null &
tunnel=$!
exec 3>&-
echo "$tunnel" > "$base-tunnel.pid"
for ((i=0; i<150; i++)); do
    kill -0 "$web" 2>/dev/null && kill -0 "$tunnel" 2>/dev/null || break
    url=$(grep -Eo 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' "$log" | head -1)
    if [[ -n $url ]]; then
        echo "$url"
        if [[ $bg -eq 1 ]]; then
            trap - EXIT
            exit 0
        fi
        echo "按 Ctrl+C 停止分享。" >&2
        while kill -0 "$web" 2>/dev/null && kill -0 "$tunnel" 2>/dev/null; do sleep 1; done
        exit 0
    fi
    sleep 0.1
done
if grep -q 'status 429' "$log" 2>/dev/null; then
    echo "Cloudflare 临时隧道当前出口 IP 被限流 (429)：请切换代理节点或短暂直连后重试，或打开 Tailscale 运行 ./share_with_friends.sh --tailscale。" >&2
else
    echo "未获取到分享链接，已停止分享。请检查 $log" >&2
fi
exit 1
