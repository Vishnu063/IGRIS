#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
    echo 'IGRIS needs Python 3.11 or newer. No installation was started.'
    exit 2
fi
exec python3 start.py "$@"
