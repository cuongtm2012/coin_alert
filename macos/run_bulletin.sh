#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
LOG_DIR="$HOME/Library/Logs"
LOG_FILE="$LOG_DIR/coin_alert.log"

mkdir -p "$LOG_DIR"
cd "$PROJECT_DIR"

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Running coin alert bulletin..."
  "$PYTHON_BIN" "macos/builtin_job.py"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Done."
} >>"$LOG_FILE" 2>&1
