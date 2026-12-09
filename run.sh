#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
export FINSEC_APP_ROOT="$PWD"
export FINSEC_PILOT_ROOT="$HOME/.local/share/finsec-assistant-dev1"
export FINSEC_LOG_ROOT="$FINSEC_PILOT_ROOT/logs"
PY="$FINSEC_PILOT_ROOT/.venv/bin/python"
[[ -x "$PY" ]] || { echo 'First run bash setup.sh with Internet available.' >&2; exit 1; }
if [[ $# -gt 0 ]]; then
  case "$1" in local|model|local-web|smoke|evaluate|tunnel|tunnel-web) ;; *) echo "Supported: local, model, local-web, smoke, evaluate, tunnel, tunnel-web" >&2; exit 1;; esac
fi
exec "$PY" scripts/launcher/LAUNCH.PY "$@"
