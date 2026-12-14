#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    printf 'EMBER requires Python 3.10 or newer.\n' >&2
    exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
    printf 'Creating the EMBER Python environment...\n'
    if ! python3 -m venv .venv; then
        printf 'Could not create the virtual environment. On Ubuntu/Debian install python3-venv, then retry.\n' >&2
        exit 1
    fi
fi
if ! .venv/bin/python -c 'from importlib.metadata import version; from pathlib import Path; assert all(version(n)==v for n,v in (line.strip().split("==",1) for line in Path("requirements.txt").read_text().splitlines() if line.strip() and not line.lstrip().startswith("#")))' 2>/dev/null || ! .venv/bin/python -m pip check >/dev/null 2>&1; then
    printf 'Installing EMBER dependencies...\n'
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m pip check
fi
printf '\nASH // EMBER\nOpen http://127.0.0.1:8765\nPress Ctrl+C to stop.\n\n'
exec .venv/bin/python -m uvicorn ember.app:app --host 127.0.0.1 --port 8765
