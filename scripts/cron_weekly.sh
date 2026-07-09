#!/usr/bin/env bash
# ── Weekly Health Agent Cron Script ──
# Add to crontab: crontab -e
# 0 9 * * 1 /path/to/Health_agent/scripts/cron_weekly.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

source .venv/bin/activate

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
XLSX="data/weekly_outputs/report_${TIMESTAMP}.xlsx"

CSV_PATH=$(python3 -c "from config.settings import BASE_DIR; p = BASE_DIR / 'data/sample_projects.csv'; print(p)")

echo "[$(date)] Running weekly analysis..."
python main.py weekly --csv "$CSV_PATH"

python3 -c "
import json
from pathlib import Path
from src.xlsx_writer import write as xl_write

files = sorted(Path('data/weekly_outputs').glob('weekly_*.json'))
if files:
    results = json.loads(files[-1].read_text())
    xl_write(results, '$XLSX')
    print(f'Excel saved: $XLSX')
"

python3 -c "
import json
from pathlib import Path
from src.delivery import deliver_report

files = sorted(Path('data/weekly_outputs').glob('weekly_*.json'))
if files:
    results = json.loads(files[-1].read_text())
    result = deliver_report(results, xlsx_path='$XLSX')
    print(result)
"

echo "[$(date)] Done."
