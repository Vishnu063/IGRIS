#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
    echo 'IGRIS needs Python 3.11 or newer. No installation was started.'
    exit 2
fi
if [ "$#" -eq 0 ] && [ "$(uname -s)" = Darwin ]; then
    exec python3 scripts/easy_mac.py
fi
exec python3 start.py "$@"
