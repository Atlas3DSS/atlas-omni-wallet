#!/bin/sh
# usage: FOUNDRY_BIN=/path/to/foundry VENV=/path/to/venv ./run.sh
exec "${VENV:?set VENV}/bin/python" "$(dirname "$0")/run_onchain_verify.py" "$@"
