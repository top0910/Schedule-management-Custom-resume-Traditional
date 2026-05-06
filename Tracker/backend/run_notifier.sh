#!/bin/bash

### 📌 CONFIG ####
BASE_DIR="$(dirname "$(readlink -f "$0")")"
VENV_DIR="$BASE_DIR/venv"
SCRIPT="$BASE_DIR/schedule_notifier.py"
LOGFILE="$BASE_DIR/notifier.log"

### 🧠 Ensure venv exists
if [ ! -d "$VENV_DIR" ]; then
  echo "❌ Virtual env not found at: $VENV_DIR"
  echo "➡ Create it with: python3 -m venv venv"
  exit 1
fi

### 🟢 ACTIVATE VENV
source "$VENV_DIR/bin/activate"

### ▶ RUN SCRIPT
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Running schedule notifier..." >> "$LOGFILE"

python3 "$SCRIPT" >> "$LOGFILE" 2>&1

### 🔴 DEACTIVATE
deactivate
