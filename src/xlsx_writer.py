"""Generate color-coded Excel from RAG results."""
import json
from collections import Counter
from pathlib import Path
from openpyxl import Workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from src import strip_markdown


RAG_FILLS = {
    "GREEN": PatternFill(start_color="2ecc71", end_color="2ecc71", fill_type="solid"),
    "AMBER": PatternFill(start_color="f1c40f", end_color="f1c40f", fill_type="solid"),
    "RED": PatternFill(start_color="e74c3c", end_color="e74c3c", fill_type="solid"),
    "NOT_AVAILABLE": PatternFill(start_color="95a5a6", end_color="95a5a6", fill_type="solid"),
}
RAG_ORDER = ["GREEN", "AMBER", "RED", "NOT_AVAILABLE"]
HEADER_FILL = PatternFill(start_color="1a1a2e", end_color="1a1a2e", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=12)
THIN = Border(*(Side(style="thin"),) * 4)

DIM_LABELS = ["Overall", "Schedule", "Budget", "Milestones", "Blockers", "Sentiment"]
DIM_KEYS = ["overall_status", "schedule_status", "budget_status", "milestone_status", "blocker_status", "sentiment_status"]


def _fill_row(ws, row, values, fills=None):
    for col, v in enumerate(values, 1):
        cell = ws.cell(row=row, column=col, value=v)
        cell.border = THIN
        cell.alignment = Alignment(horizontal="center")
        if fills and col - 1 < len(fills) and fills[col - 1]:
            cell.fill = fills[col - 1]
            cell.font = Font(bold=True, color="FFFFFF")


def _pct(count, total):
    return round(count / total * 100, 1) if total else 0


def _counts_and_percentages(results: list[dict], key: str) -> dict:
    vals = [r.get(key, "NOT_AVAILABLE") or "NOT_AVAILABLE" for r in results]
    cnt = Counter(vals)
    total = len(results)
    return {s: {"count": cnt.get(s, 0), "pct": _pct(cnt.get(s, 0), total)} for s in RAG_ORDER}


def write_distribution_sheet(ws, results: list[dict]):
    total = len(results)
    ws.title = "Probability & Distribution"
    ws.cell(row=1, column=1, value=f"Distribution Analysis — {total} Project(s)").font = Font(bold=True, size=14)
    ws.merge_cells("A1:H1")

    # --- Table 1: Overall Status Distribution ---
    ws.cell(row=3, column=1, value="Overall Status Distribution").font = Font(bold=True, size=12)
    headers = ["Status", "Count", "Probability (%)"]
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=4, column=col, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.border = THIN
        c.alignment = Alignment(horizontal="center")

    dist = _counts_and_percentages(results, "overall_status")
    for i, s in enumerate(RAG_ORDER, 5):
        _fill_row(ws, i, [s, dist[s]["count"], dist[s]["pct"]],
                  fills=[RAG_FILLS.get(s)])

    ws.cell(row=9, column=1, value="Total").border = THIN
    ws.cell(row=9, column=1).font = Font(bold=True)
    c2 = ws.cell(row=9, column=2, value=total)
    c2.border = THIN
    c2.font = Font(bold=True)
    c2.alignment = Alignment(horizontal="center")
    c3 = ws.cell(row=9, column=3, value=100.0)
    c3.border = THIN
    c3.font = Font(bold=True)
    c3.alignment = Alignment(horizontal="center")

    # Pie chart for overall status
    pie = PieChart()
    pie.title = "Overall Status Probability"
    pie.style = 10
    pie.width = 16
    pie.height = 12
    data_ref = Reference(ws, min_col=2, min_row=4, max_row=8)
    cat_ref = Reference(ws, min_col=1, min_row=5, max_row=8)
    pie.add_data(data_ref, titles_from_data=True)
    pie.set_categories(cat_ref)
    pie.dataLabels = None
    from openpyxl.chart.label import DataLabelList
    pie.dataLabels = DataLabelList()
    pie.dataLabels.showPercent = True
    pie.dataLabels.showCatName = True
    ws.add_chart(pie, "E3")

    # --- Table 2: Per-Dimension Status Distribution ---
    start_row = 12
    ws.cell(row=start_row, column=1, value="Per-Dimension Status Distribution").font = Font(bold=True, size=12)
    dim_headers = ["Dimension", "GREEN (%)", "AMBER (%)", "RED (%)", "N/A (%)"]
    for col, h in enumerate(dim_headers, 1):
        c = ws.cell(row=start_row + 1, column=col, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.border = THIN
        c.alignment = Alignment(horizontal="center")

    dim_map = dict(zip(DIM_KEYS, DIM_LABELS))
    for row_off, dk in enumerate(DIM_KEYS, start_row + 2):
        label = dim_map[dk]
        dist = _counts_and_percentages(results, dk)
        vals = [label] + [dist[s]["pct"] for s in RAG_ORDER]
        fills = [None] + [RAG_FILLS.get(s) for s in RAG_ORDER]
        _fill_row(ws, row_off, vals, fills=fills)
    ws.column_dimensions["A"].width = 18
    for c in "BCD":
        ws.column_dimensions[c].width = 14

    # Bar chart for per-dimension distribution
    bar = BarChart()
    bar.title = "Status Probability by Dimension"
    bar.style = 10
    bar.width = 20
    bar.height = 14
    bar.y_axis.title = "Probability (%)"
    bar.x_axis.title = "Dimension"

    data_ref = Reference(ws, min_col=2, max_col=5, min_row=start_row + 1, max_row=start_row + 1 + len(DIM_KEYS))
    cat_ref = Reference(ws, min_col=1, min_row=start_row + 2, max_row=start_row + 1 + len(DIM_KEYS))
    bar.add_data(data_ref, titles_from_data=True)
    bar.set_categories(cat_ref)
    bar.series[0].graphicalProperties.solidFill = "2ecc71"
    bar.series[1].graphicalProperties.solidFill = "f1c40f"
    bar.series[2].graphicalProperties.solidFill = "e74c3c"
    bar.series[3].graphicalProperties.solidFill = "95a5a6"
    ws.add_chart(bar, "E" + str(start_row))

    # --- Score Distribution Table ---
    score_start = start_row + len(DIM_KEYS) + 11
    ws.cell(row=score_start, column=1, value="Score Distribution (All Projects)").font = Font(bold=True, size=12)
    bins = [("GREEN (85-100)", 85, 101), ("AMBER (60-84)", 60, 85), ("RED (0-59)", 0, 60)]
    for col, h in enumerate(["Score Range", "Count", "Probability (%)"], 1):
        c = ws.cell(row=score_start + 1, column=col, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.border = THIN
        c.alignment = Alignment(horizontal="center")

    scores = [r.get("overall_score", 0) or 0 for r in results]
    for i, (label, lo, hi) in enumerate(bins, score_start + 2):
        cnt = sum(1 for s in scores if lo <= s < hi)
        _fill_row(ws, i, [label, cnt, _pct(cnt, total)],
                  fills=[RAG_FILLS.get(label.split()[0])])
    ws.cell(row=score_start + 5, column=1, value="Total").border = THIN
    ws.cell(row=score_start + 5, column=1).font = Font(bold=True)
    c2 = ws.cell(row=score_start + 5, column=2, value=total)
    c2.border = THIN
    c2.font = Font(bold=True)
    c2.alignment = Alignment(horizontal="center")
    c3 = ws.cell(row=score_start + 5, column=3, value=100.0)
    c3.border = THIN
    c3.font = Font(bold=True)
    c3.alignment = Alignment(horizontal="center")


def write(results: list[dict], output_path: str = "Project_Health_RAG.xlsx") -> str:
    wb = Workbook()

    # --- Sheet 1: RAG Summary ---
    ws = wb.active
    ws.title = "RAG Summary"
    headers = ["Project", "Overall", "Schedule", "Budget", "Milestones", "Blockers", "Sentiment", "Recommendation"]
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=col, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = Alignment(horizontal="center")

    for i, r in enumerate(results, 2):
        ws.cell(row=i, column=1, value=strip_markdown(r.get("project_name", ""))).border = THIN
        for j, key in enumerate(DIM_KEYS, 2):
            cell = ws.cell(row=i, column=j, value=strip_markdown(r.get(key, "")))
            fill = RAG_FILLS.get(cell.value)
            if fill:
                cell.fill = fill
                cell.font = Font(bold=True, color="FFFFFF")
            cell.alignment = Alignment(horizontal="center")
            cell.border = THIN
        ws.cell(row=i, column=8, value=strip_markdown(r.get("recommendation", ""))).border = THIN

    ws.column_dimensions["A"].width = 32
    for c in "BCDEFG":
        ws.column_dimensions[c].width = 16
    ws.column_dimensions["H"].width = 60

    # --- Sheet 2: Reasoning ---
    ws2 = wb.create_sheet("Reasoning")
    for col, h in enumerate(["Project", "Reasoning"], 1):
        c = ws2.cell(row=1, column=col, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
    ws2.column_dimensions["A"].width = 32
    ws2.column_dimensions["B"].width = 100

    for i, r in enumerate(results, 2):
        ws2.cell(row=i, column=1, value=strip_markdown(r.get("project_name", "")))
        lines = r.get("reasoning", [])
        if isinstance(lines, list):
            lines = "\n".join(f"- {l}" for l in lines)
        lines = strip_markdown(str(lines))
        ws2.cell(row=i, column=2, value=lines).alignment = Alignment(wrap_text=True)

    # --- Sheet 3: Probability & Distribution ---
    ws3 = wb.create_sheet("Probability & Distribution")
    write_distribution_sheet(ws3, results)

    wb.save(output_path)
    return output_path


if __name__ == "__main__":
    import sys
    src = sys.argv[1] if len(sys.argv) > 1 else "data/weekly_outputs/weekly_20260709_084936.json"
    out = sys.argv[2] if len(sys.argv) > 2 else "Project_Health_RAG.xlsx"
    data = json.loads(Path(src).read_text())
    path = write(data, out)
    print(f"Saved: {path}")
