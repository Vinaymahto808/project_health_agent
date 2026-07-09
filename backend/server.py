#!/usr/bin/env python3
"""FastAPI backend — serves analysis endpoints for the Streamlit frontend."""
import json
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, UploadFile, File, Query, Body
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware

_ROOT = Path(__file__).resolve().parent.parent
os.chdir(_ROOT)

from config.settings import OUTPUT_DIR
from src.csv_parser import parse_projects
from src.weekly_rag_agent import run_batch_analysis
from src.xlsx_writer import write as write_xlsx
from src.monthly_synthesis import run_synthesis
from src.ppt_generator import build_presentation
from src.report_generator import ReportGenerator
from src.delivery import deliver_report

try:
    from src.rag_pipeline import index_all_projects
    _HAS_RAG = True
except ImportError:
    _HAS_RAG = False
    index_all_projects = None

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Health Agent API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok", "provider": os.getenv("LLM_PROVIDER", "local")}


@app.post("/analyze")
def analyze(file: UploadFile = File(...)):
    suffix = Path(file.filename or "upload.csv").suffix
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(file.file.read())
        tmp = f.name
    try:
        projects = parse_projects(tmp)
        vs = None
        if _HAS_RAG and suffix == ".csv":
            try:
                vs = index_all_projects([tmp])
            except Exception:
                pass
        results = run_batch_analysis(projects, vector_store=vs)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = OUTPUT_DIR / f"weekly_{ts}.json"
        out.write_text(json.dumps(results, indent=2))
        return {"results": results, "saved_to": str(out), "count": len(results)}
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        Path(tmp).unlink(missing_ok=True)


@app.get("/results")
def list_results(limit: int = Query(10, ge=1)):
    files = sorted(OUTPUT_DIR.glob("weekly_*.json"), reverse=True)[:limit]
    return {"files": [f.name for f in files]}


@app.get("/results/{filename}")
def get_result(filename: str):
    fp = OUTPUT_DIR / filename
    if not fp.exists():
        return JSONResponse({"error": "File not found"}, status_code=404)
    data = json.loads(fp.read_text())
    if isinstance(data, dict) and "projects" in data:
        return {"results": data["projects"]}
    return {"results": data if isinstance(data, list) else [data]}


# ── Report Download System ──────────────────────────────────────────

def _parse_report_date(filename: str) -> Optional[date]:
    stem = filename.replace("weekly_", "").split(".")[0]
    date_part = stem[:8]
    try:
        return datetime.strptime(date_part, "%Y%m%d").date()
    except ValueError:
        return None


def _load_report_data(filepath: Path) -> Optional[list[dict]]:
    try:
        data = json.loads(filepath.read_text())
    except (json.JSONDecodeError, OSError):
        return None
    if isinstance(data, dict) and "projects" in data:
        return data["projects"]
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    return None


def _is_weekday(d: date) -> bool:
    return d.weekday() < 5


@app.get("/reports/list")
def list_reports(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    filter_type: str = Query("all", pattern="^(all|weekly|weekly_weekday|monthly)$"),
):
    all_files = sorted(OUTPUT_DIR.glob("weekly_*.json"), reverse=True)
    parsed = []
    for f in all_files:
        d = _parse_report_date(f.name)
        if d is None:
            continue
        data = _load_report_data(f)
        project_count = len(data) if data else 0
        statuses = {}
        if data:
            for p in data:
                rag = p.get("overall_rag") or p.get("overall_status", "?")
                statuses[rag] = statuses.get(rag, 0) + 1
        parsed.append({
            "filename": f.name,
            "date": d.isoformat(),
            "day_name": d.strftime("%A"),
            "projects": project_count,
            "green": statuses.get("GREEN", 0),
            "amber": statuses.get("AMBER", 0),
            "red": statuses.get("RED", 0),
        })

    if start_date:
        try:
            sd = datetime.strptime(start_date, "%Y-%m-%d").date()
            parsed = [r for r in parsed if r["date"] >= sd.isoformat()]
        except ValueError:
            pass
    if end_date:
        try:
            ed = datetime.strptime(end_date, "%Y-%m-%d").date()
            parsed = [r for r in parsed if r["date"] <= ed.isoformat()]
        except ValueError:
            pass

    if filter_type == "weekly_weekday":
        parsed = [r for r in parsed if _is_weekday(date.fromisoformat(r["date"]))]

    return {"reports": parsed, "count": len(parsed)}


@app.post("/reports/download")
def download_report(
    start_date: str = Body(""),
    end_date: str = Body(""),
    filter_type: str = Body("monthly"),
    month_label: str = Body(""),
):
    all_files = sorted(OUTPUT_DIR.glob("weekly_*.json"))

    try:
        sd = datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else None
        ed = datetime.strptime(end_date, "%Y-%m-%d").date() if end_date else None
    except ValueError:
        return JSONResponse({"error": "Invalid date format. Use YYYY-MM-DD."}, status_code=400)

    selected_files = []
    for f in all_files:
        d = _parse_report_date(f.name)
        if d is None:
            continue
        if filter_type == "weekly_weekday" and not _is_weekday(d):
            continue
        if sd and d < sd:
            continue
        if ed and d > ed:
            continue
        selected_files.append(f)

    if not selected_files:
        return JSONResponse({"error": "No reports found in selected date range."}, status_code=404)

    weekly_reports = []
    for f in selected_files:
        data = _load_report_data(f)
        if data:
            weekly_reports.append({"projects": data})

    if not month_label:
        if sd and ed:
            month_label = f"{sd.strftime('%b %d')} - {ed.strftime('%b %d, %Y')}"
        else:
            month_label = datetime.now().strftime("%B %Y")

    gen = ReportGenerator()
    chart_dir = OUTPUT_DIR / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)

    out_file = str(chart_dir / f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pptx")
    ppt_path = gen.generate_monthly_slides(weekly_reports, output_file=out_file, month_label=month_label)

    return Response(
        content=Path(ppt_path).read_bytes(),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename=Health_Report_{date.today().isoformat()}.pptx"},
    )


@app.post("/excel")
def generate_excel(file: UploadFile = File(...)):
    suffix = Path(file.filename or "upload.csv").suffix
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(file.file.read())
        tmp = f.name
    try:
        projects = parse_projects(tmp)
        results = run_batch_analysis(projects)
        buf = Path(tempfile.mktemp(suffix=".xlsx"))
        write_xlsx(results, str(buf))
        return Response(content=buf.read_bytes(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=Project_Health_RAG.xlsx"})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        Path(tmp).unlink(missing_ok=True)


@app.post("/monthly")
def monthly(file: UploadFile = File(...)):
    suffix = Path(file.filename or "upload.csv").suffix
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(file.file.read())
        tmp = f.name
    try:
        projects = parse_projects(tmp)
        results = run_batch_analysis(projects)
        slides = run_synthesis(results, month_label=datetime.now().strftime("%B %Y"))
        chart_dir = OUTPUT_DIR / "charts"
        chart_dir.mkdir(parents=True, exist_ok=True)

        from src.chart_generator import chart_rag_pie
        counts = {k: sum(1 for r in results if r.get("overall_status") == k) for k in ["GREEN", "AMBER", "RED"]}
        chart_rag_pie(counts, chart_dir / "rag_pie.png")

        ppt_path = build_presentation(slides, title="Project Health Dashboard",
                                      month=datetime.now().strftime("%B %Y"),
                                      chart_paths={2: str(chart_dir / "rag_pie.png")})
        return Response(content=Path(ppt_path).read_bytes(),
                        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        headers={"Content-Disposition": "attachment; filename=executive_summary.pptx"})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        Path(tmp).unlink(missing_ok=True)
