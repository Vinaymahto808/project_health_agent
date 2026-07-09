#!/usr/bin/env python3
"""Weekly scheduler for Zycus Health Agent. Designed for cron or daemon mode."""

import argparse
import subprocess
import sys
import time
from datetime import datetime, time as dt_time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MAIN_SCRIPT = BASE / "main.py"
VENV_PYTHON = BASE / ".venv" / "bin" / "python"


def run_weekly():
    python = VENV_PYTHON if VENV_PYTHON.exists() else "python3"
    subprocess.run([str(python), str(MAIN_SCRIPT), "weekly"], cwd=BASE, check=True)


def next_monday() -> datetime:
    today = datetime.now()
    days_ahead = 0 - today.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    next_run = today.replace(hour=9, minute=0, second=0, microsecond=0)
    next_run = next_run.replace(day=next_run.day + days_ahead)
    return next_run


def cmd_dry_run():
    nxt = next_monday()
    print(f"Next scheduled run: {nxt.strftime('%A, %d %B %Y at %H:%M')}")
    print(f"Command: python3 main.py weekly")
    print(f"Cron expression: 0 9 * * 1 {sys.executable} {MAIN_SCRIPT} weekly")


def cmd_daemon():
    print("Daemon mode — will run at 9 AM every Monday.")
    while True:
        now = datetime.now()
        target = next_monday()
        sleep_seconds = (target - now).total_seconds()
        if sleep_seconds > 0:
            print(f"Sleeping {sleep_seconds / 3600:.1f}h until {target}")
            time.sleep(min(sleep_seconds, 3600))
        now = datetime.now()
        if now.weekday() == 0 and now.hour == 9:
            print(f"[{now.isoformat()}] Running weekly analysis...")
            run_weekly()
            print("Done. Sleeping until next Monday.")
            time.sleep(3600)


def cmd_run_once():
    print(f"[{datetime.now().isoformat()}] Running weekly analysis...")
    run_weekly()
    print("Done.")


def main():
    parser = argparse.ArgumentParser(description="Zycus Health Agent Scheduler")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("dry-run", help="Print next scheduled run time and exit")
    sub.add_parser("daemon", help="Run in a loop, executing weekly on Monday 9 AM")
    sub.add_parser("run-now", help="Execute the weekly analysis immediately")

    args = parser.parse_args()

    if args.command == "dry-run":
        cmd_dry_run()
    elif args.command == "daemon":
        cmd_daemon()
    elif args.command == "run-now":
        cmd_run_once()


if __name__ == "__main__":
    main()
