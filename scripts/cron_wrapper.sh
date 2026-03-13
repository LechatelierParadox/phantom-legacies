#!/bin/bash
# Cron wrapper — loads .env and runs a pipeline script with proper Python venv
set -a
source "${ENV_FILE:-.env}"
set +a
cd "$(dirname "$0")/.." 
exec ./venv/bin/python3 scripts/"$@"
