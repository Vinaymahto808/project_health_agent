#!/usr/bin/env python3
"""Zycus Health Agent — CLI entry point.

Usage:
  python main.py backend          # Start FastAPI backend on :8000
  python main.py frontend         # Start Streamlit frontend on :8501
  python main.py all              # Start both
  python main.py weekly [--csv ..]
  python main.py monthly [--weekly-dir ..]
  python main.py run [--csv ..]
"""
import json
import sys
import os
import argparse
import subprocess
import time
from pathlib import Path
from datetime import datetime


# ── Existing headless commands ──────────────────────────────────────────────

def _load_projects(csv_paths: list[str]) -> list:
    from src.csv_parser import parse_projects
    all_projects = []
    for path in csv_paths:
        all_projects.extend(parse_projects(path))
    return all_projects


def cmd_weekly(args):
    from config.settings import PROJECTS_CSV, OUTPUT_DIR
    from src.weekly_rag_agent import run_batch_analysis
    from src.report_generator import ReportGenerator
    paths = args.csv or [str(PROJECTS_CSV)]
    projects = _load_projects(paths)

    if args.project:
        filtered = [p for p in projects if p.project_name.lower() == args.project.lower()]
        if not filtered:
            print(f"No project found matching '{args.project}'")
            sys.exit(1)
        projects = filtered

    gen = ReportGenerator()
    report = gen.generate_weekly_report(projects)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_file = OUTPUT_DIR / f"weekly_{timestamp}.json"
    out_file.write_text(json.dumps(report, indent=2))
    print(f"Weekly report saved to {out_file}")

    for p in report.get("projects", []):
        name = p.get("project_name", "Unknown")
        rag = p.get("overall_rag", "?")
        score = p.get("overall_score", "?")
        change = p.get("weekly_change", 0)
        change_str = f" ({change:+.1f})" if change != 0 else ""
        print(f"  {name:30s} -> {rag} ({score}){change_str}")

    print("\n--- Email Body ---")
    print(gen.generate_weekly_email_body(report))


def _load_weekly_data(weekly_dir: Path, max_weeks: int = 4) -> tuple[list[Path], list[dict]]:
    json_files = sorted(weekly_dir.glob("weekly_*.json"))
    if not json_files:
        return [], []

    json_files = json_files[-max_weeks:]

    all_weekly = []
    for f in json_files:
        try:
            data = json.loads(f.read_text())
        except json.JSONDecodeError:
            print(f"  Skipping unparseable file: {f.name}")
            continue
        if isinstance(data, dict) and "projects" in data:
            all_weekly.append(data)
        elif isinstance(data, list):
            valid = [d for d in data if isinstance(d, dict)]
            if len(valid) != len(data):
                print(f"  Skipped {len(data) - len(valid)} non-dict entries in {f.name}")
            all_weekly.append({"projects": valid})
        elif isinstance(data, dict):
            all_weekly.append(data)
    return json_files, all_weekly


def _build_week_labels(files: list[Path]) -> list[str]:
    labels = []
    for f in files:
        stem = f.stem.replace("weekly_", "")
        date_part = stem[:8]
        try:
            dt = datetime.strptime(date_part, "%Y%m%d")
            labels.append(dt.strftime("%b %d"))
        except ValueError:
            labels.append(date_part)
    return labels


def _build_trajectory_data(projects: list[dict], files: list[Path]) -> dict[str, list[str]]:
    proj_statuses: dict[str, list[str]] = {}
    for r in projects:
        name = r.get("project_name", "Unknown")
        proj_statuses.setdefault(name, []).append(r.get("overall_status", "AMBER"))
    return proj_statuses


def cmd_monthly(args):
    from config.settings import OUTPUT_DIR
    from src.report_generator import ReportGenerator
    weekly_dir = Path(args.weekly_dir or OUTPUT_DIR)
    json_files, all_weekly = _load_weekly_data(weekly_dir)

    if not all_weekly:
        print("No valid project data found in weekly files.")
        sys.exit(1)

    month_label = args.month or datetime.now().strftime("%B %Y")

    gen = ReportGenerator()
    ppt_path = gen.generate_monthly_slides(all_weekly, month_label=month_label)
    print(f"Monthly presentation saved to {ppt_path}")


def cmd_both(args):
    from config.settings import PROJECTS_CSV, OUTPUT_DIR
    from src.report_generator import ReportGenerator
    paths = args.csv or [str(PROJECTS_CSV)]
    projects = _load_projects(paths)

    gen = ReportGenerator()
    weekly_report = gen.generate_weekly_report(projects)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    weekly_file = OUTPUT_DIR / f"weekly_{timestamp}.json"
    weekly_file.write_text(json.dumps(weekly_report, indent=2))
    print(f"Weekly report saved to {weekly_file}")

    for p in weekly_report.get("projects", []):
        name = p.get("project_name", "Unknown")
        rag = p.get("overall_rag", "?")
        score = p.get("overall_score", "?")
        change = p.get("weekly_change", 0)
        change_str = f" ({change:+.1f})" if change != 0 else ""
        print(f"  {name:30s} -> {rag} ({score}){change_str}")

    month_label = args.month or datetime.now().strftime("%B %Y")
    ppt_path = gen.generate_monthly_slides(
        [weekly_report],
        month_label=month_label,
    )
    print(f"Monthly presentation saved to {ppt_path}")


# ── New backend / frontend / all commands ───────────────────────────────────

def cmd_backend(args):
    port = args.api_port or 8000
    root = Path(__file__).resolve().parent
    os.chdir(root)
    sys.path.insert(0, str(root))

    from backend.server import app
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=port)


def cmd_frontend(args):
    port = args.streamlit_port or 8501
    root = Path(__file__).resolve().parent
    streamlit_bin = str(root / ".venv" / "bin" / "streamlit")
    cmd = [streamlit_bin, "run", str(root / "frontend" / "app.py"),
           "--server.port", str(port), "--server.headless", "true"]
    subprocess.run(cmd, cwd=str(root))


def cmd_all(args):
    root = Path(__file__).resolve().parent
    api_port = args.api_port or 8000
    ui_port = args.streamlit_port or 8501

    api_proc = subprocess.Popen(
        [sys.executable, str(root / "main.py"), "backend", "--api-port", str(api_port)],
        cwd=root,
    )
    print(f"Backend starting on :{api_port} (PID {api_proc.pid})...")
    time.sleep(3)

    ui_proc = subprocess.Popen(
        [sys.executable, str(root / "main.py"), "frontend", "--streamlit-port", str(ui_port)],
        cwd=root,
    )
    print(f"Frontend starting on :{ui_port} (PID {ui_proc.pid})...")

    print(f"\n  Backend API : http://localhost:{api_port}")
    print(f"  Frontend UI : http://localhost:{ui_port}")
    print("  Press Ctrl+C to stop both.\n")

    try:
        api_proc.wait()
        ui_proc.wait()
    except KeyboardInterrupt:
        print("\nShutting down...")
        api_proc.terminate()
        ui_proc.terminate()


# ── Entry point ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Zycus Health Agent")
    parser.add_argument("--host", default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port (default: 5000)")
    parser.add_argument("--api-port", type=int, default=8000, help="Backend API port (default: 8000)")
    parser.add_argument("--streamlit-port", type=int, default=8501, help="Frontend port (default: 8501)")
    parser.add_argument("command", nargs="?", choices=["backend", "frontend", "all", "weekly", "monthly", "run"],
                        help="Command to run")
    parser.add_argument("--csv", nargs="*", help="Path(s) to project CSV/Excel")
    parser.add_argument("--project", help="Analyze a single project (weekly only)")
    parser.add_argument("--weekly-dir", help="Directory with weekly_*.json files (monthly only)")
    parser.add_argument("--month", help="Month label")

    args = parser.parse_args()

    if args.command == "backend":
        cmd_backend(args)
    elif args.command == "frontend":
        cmd_frontend(args)
    elif args.command == "all":
        cmd_all(args)
    elif args.command == "weekly":
        cmd_weekly(args)
    elif args.command == "monthly":
        cmd_monthly(args)
    elif args.command == "run":
        cmd_both(args)
    else:
        # Default: interactive — start everything
        cmd_all(args)


if __name__ == "__main__":
    main()
