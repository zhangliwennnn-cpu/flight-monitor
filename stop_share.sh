#!/bin/bash
set -eu
stop_process() {
    local file="/tmp/flight-monitor-share-$1.pid" pid command
    [[ -e $file || -L $file ]] || return 0
    if [[ ! -f $file || -L $file || ! -O $file ]]; then
        echo "无法验证 $file 的所有者，已跳过。" >&2
        return 1
    fi
    pid=$(cat "$file")
    if [[ ! $pid =~ ^[1-9][0-9]+$ ]]; then echo "无效 PID: $file" >&2; return 1; fi
    if kill -0 "$pid" 2>/dev/null; then
        command=$(ps -ww -p "$pid" -o command=)
        if [[ $command != *"$2"* ]]; then
            echo "PID $pid 与分享进程不符，未终止该进程。" >&2
        else
            kill "$pid"
        fi
    fi
    rm -f "$file"
}
stop_process tunnel 'cloudflared tunnel --no-autoupdate'
stop_process web 'flight_monitor serve --host 127.0.0.1 --port 8767 --public-search-only --no-open'
if command -v tailscale >/dev/null 2>&1; then
    tailscale funnel --bg=false 8767 off >/dev/null 2>&1 || true
fi
echo "分享进程检查完毕。"
