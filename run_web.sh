#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src"
exec "$PWD/.venv/bin/python" -m flight_monitor serve "$@"
