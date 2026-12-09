#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
[[ $EUID -ne 0 ]] || { echo 'Run as a regular user, without sudo.' >&2; exit 1; }
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { echo 'Supported installer: Debian 13 x86_64.' >&2; exit 1; }
for cmd in python3 curl ip; do command -v "$cmd" >/dev/null || { echo "Missing $cmd. See README prerequisites." >&2; exit 1; }; done
python3 -c 'import sys; assert sys.version_info[:2] == (3,13), "Use Debian 13 Python 3.13"'
ROOT="$HOME/.local/share/finsec-assistant-dev1"
mkdir -p "$ROOT"
python3 -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/python" -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -r requirements-dev.txt
"$ROOT/.venv/bin/python" -m pip check
"$ROOT/.venv/bin/python" scripts/setup_debian.py --root "$ROOT"
echo 'Setup complete. Disconnect network in VirtualBox before starting. Run: bash run.sh'
