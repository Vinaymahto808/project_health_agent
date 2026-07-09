from pathlib import Path
from typing import List, Dict, Any, Optional
import io
import re

import pandas as pd

from config.settings import EXCEL_PASSWORD


class ProjectRow:
    CORE_FIELDS = [
        "project_name", "planned_end_date", "current_end_date",
        "total_budget", "budget_spent", "pct_work_completed",
        "completed_milestones", "pending_milestones",
        "active_blockers", "stakeholder_score",
    ]

    def __init__(self, row: Dict[str, Any]):
        for field in self.CORE_FIELDS:
            val = row.get(field, "")
            if pd.isna(val):
                val = ""
            setattr(self, field, str(val).strip())
        for k, v in row.items():
            if k not in self.CORE_FIELDS:
                if pd.isna(v):
                    v = ""
                setattr(self, k, str(v).strip())

    @property
    def project_display(self) -> str:
        return self.project_name or "Unnamed Project"

    @property
    def has_budget_data(self) -> bool:
        return bool(self.total_budget) and bool(self.budget_spent)

    @property
    def has_schedule_data(self) -> bool:
        return bool(self.planned_end_date) and bool(self.current_end_date)

    @property
    def has_blockers(self) -> bool:
        return bool(self.active_blockers)

    @property
    def has_sentiment(self) -> bool:
        val = self.stakeholder_score
        return bool(val) and val not in ("nan", "None", "")

    def to_dict(self) -> dict:
        return {f: getattr(self, f) for f in self.CORE_FIELDS}


def _read_excel_with_password(fp: Path) -> pd.DataFrame:
    try:
        import msoffcrypto
    except ImportError:
        raise ImportError("Install msoffcrypto-tool: pip install msoffcrypto-tool")

    if not EXCEL_PASSWORD:
        raise ValueError(
            f"File {fp} is encrypted. Set EXCEL_PASSWORD in .env"
        )

    with open(fp, "rb") as fh:
        crypto = msoffcrypto.OfficeFile(fh)
        crypto.load_key(password=EXCEL_PASSWORD)
        decrypted = io.BytesIO()
        crypto.decrypt(decrypted)
        decrypted.seek(0)
        return pd.read_excel(decrypted, engine="openpyxl")


COLUMN_ALIASES = {
    "project": "project_name",
    "project_name": "project_name",
    "planned_end_date": "planned_end_date",
    "current_end_date": "current_end_date",
    "end_date": "current_end_date",
    "total_budget": "total_budget",
    "budget_spent": "budget_spent",
    "spent": "budget_spent",
    "pct_work_completed": "pct_work_completed",
    "%_complete": "pct_work_completed",
    "completed_milestones": "completed_milestones",
    "pending_milestones": "pending_milestones",
    "active_blockers": "active_blockers",
    "stakeholder_score": "stakeholder_score",
}


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    renamed = {}
    for c in df.columns:
        if c in COLUMN_ALIASES:
            renamed[c] = COLUMN_ALIASES[c]
    if renamed:
        df = df.rename(columns=renamed)
    return df





def _select_core_columns(df: pd.DataFrame) -> pd.DataFrame:
    available = [c for c in ProjectRow.CORE_FIELDS if c in df.columns]
    if not available:
        return df
    extras = [c for c in df.columns if c not in ProjectRow.CORE_FIELDS]
    return df[available + extras]


def _read_summary_sheet(fp: Path, sheet_name: str = "Summary") -> pd.DataFrame:
    """Read a key-value Summary sheet and return a single-row DataFrame."""
    df = pd.read_excel(fp, sheet_name=sheet_name, header=None)
    kv = {}
    for _, row in df.iterrows():
        key = str(row.iloc[0]).strip() if pd.notna(row.iloc[0]) else ""
        val = row.iloc[1] if len(row) > 1 else ""
        if key:
            kv[key.lower().replace(" ", "_")] = val

    project_name = str(kv.get("project_name", kv.get("project_manager", "")))
    pct = kv.get("%_complete", 0)
    if pd.isna(pct):
        pct = 0

    def fmt_date(d):
        if pd.isna(d):
            return ""
        d = str(d)
        for pattern in (r"(\d{4})-(\d{2})-(\d{2})", r"(\d{2})/(\d{2})/(\d{2})"):
            m = re.search(pattern, d)
            if m:
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        return d

    start_date = fmt_date(kv.get("project_start_date", ""))
    end_date = fmt_date(kv.get("project_end_date", ""))

    schedule_health = str(kv.get("schedule_health", "")).lower()
    at_risk = str(kv.get("at_risk", "")).lower()

    row_data = {
        "project_name": project_name,
        "planned_end_date": end_date,
        "current_end_date": end_date,
        "total_budget": "",
        "budget_spent": "",
        "pct_work_completed": pct,
        "completed_milestones": "",
        "pending_milestones": "",
        "active_blockers": "",
        "stakeholder_score": "",
    }

    schedule_rag_map = {"red": "RED", "green": "GREEN", "yellow": "AMBER"}

    return pd.DataFrame([row_data])


def _parse_detail_fields(fp: Path, sheet_name: str) -> List[ProjectRow]:
    """Parse the detail (Project Plan) sheet for milestone-level data."""
    detail = pd.read_excel(fp, sheet_name=sheet_name)
    detail = _normalize_columns(detail)

    rows = []
    for _, row in detail.iterrows():
        row_dict = row.to_dict()
        project_name = row_dict.get("project_name", "")
        if pd.isna(project_name) or not str(project_name).strip():
            continue

        phase = str(row_dict.get("phase/milestone", row_dict.get("task_name", "")))
        pct = row_dict.get("%_complete", 0)
        if pd.isna(pct):
            pct = 0
        start = row_dict.get("start_date", "")
        end = row_dict.get("end_date", "")
        schedule_health = str(row_dict.get("schedule_health", ""))

        entry = {
            "project_name": str(project_name).strip(),
            "planned_end_date": end if pd.notna(end) else "",
            "current_end_date": end if pd.notna(end) else "",
            "total_budget": "",
            "budget_spent": "",
            "pct_work_completed": pct,
            "completed_milestones": "",
            "pending_milestones": "",
            "active_blockers": "",
            "stakeholder_score": "",
        }
        rows.append(ProjectRow(entry))
    return rows


def _detect_format(fp: Path) -> str:
    """Detect whether the Excel has a Summary sheet (project plan) or flat columns."""
    try:
        xls = pd.ExcelFile(fp, engine="openpyxl")
        sheets = [s.lower() for s in xls.sheet_names]
    except Exception:
        return "unknown"

    if "summary" in sheets:
        df = pd.read_excel(fp, sheet_name="Summary", header=None)
        raw_keys = set(str(v).lower().strip() for v in df.iloc[:, 0].dropna())
        flat_keys = {k.replace(" ", "_") for k in raw_keys}
        if "project_manager" in flat_keys or "project_start_date" in flat_keys:
            return "summary"
    return "standard"


MS_PROJECT_COLS = {"schedule_health", "task_name", "project_name"}


def _detect_msproject_csv(df: pd.DataFrame) -> bool:
    """Check if this is an MS Project task-level CSV export."""
    cols = set(df.columns)
    return "schedule_health" in cols and ("task_name" in cols or "phase/milestone" in cols)


def _parse_msproject_csv(df: pd.DataFrame) -> List[ProjectRow]:
    """Parse an MS Project task-level CSV into ProjectRows."""
    if "project_name" in df.columns and df["project_name"].notna().any():
        project_name = str(df["project_name"].dropna().iloc[0]).strip()
    else:
        project_name = str(df["task_name"].dropna().iloc[0]).strip()

    end_col = "current_end_date" if "current_end_date" in df.columns else ("end_date" if "end_date" in df.columns else None)
    start_col = "start_date" if "start_date" in df.columns else None
    if end_col and start_col:
        dates = df[end_col].dropna()
        current_end_date = str(pd.to_datetime(dates.iloc[-1], dayfirst=True).strftime("%Y-%m-%d")) if not dates.empty else ""
        start_date = str(pd.to_datetime(df[start_col].dropna().iloc[0], dayfirst=True).strftime("%Y-%m-%d")) if not df[start_col].dropna().empty else ""
    else:
        current_end_date = ""
        start_date = ""

    total_tasks = len(df)
    completed = len(df[df["status"].str.lower().str.strip() == "completed"]) if "status" in df.columns else 0
    in_progress = len(df[df["status"].str.lower().str.contains("in progress")]) if "status" in df.columns else 0
    not_started = len(df[df["status"].str.lower().str.strip() == "not started"]) if "status" in df.columns else 0
    pending = in_progress + not_started

    pct_col = next((c for c in df.columns if c in ("%_complete", "pct_work_completed")), None)
    if pct_col:
        pct_vals = pd.to_numeric(df[pct_col].astype(str).str.replace("%", ""), errors="coerce")
        pct_complete = str(round(pct_vals.mean(), 1)) if pct_vals.notna().any() else ""
    else:
        pct_complete = str(round(completed / total_tasks * 100, 1)) if total_tasks else ""

    schedule_health = ""
    if "schedule_health" in df.columns:
        sh = df["schedule_health"].dropna()
        if not sh.empty:
            schedule_health = str(sh.iloc[0]).strip()
            if schedule_health == "Yellow":
                schedule_health = "AMBER"
            elif schedule_health == "Red":
                schedule_health = "RED"
            elif schedule_health == "Green":
                schedule_health = "GREEN"

    at_risk = ""
    if "at_risk?" in df.columns:
        risk = df["at_risk?"].dropna()
        if not risk.empty:
            at_risk = str(risk.iloc[0])

    entry = {
        "project_name": project_name,
        "planned_end_date": "",
        "current_end_date": current_end_date,
        "total_budget": "",
        "budget_spent": "",
        "pct_work_completed": pct_complete,
        "completed_milestones": str(completed),
        "pending_milestones": str(pending),
        "active_blockers": at_risk,
        "stakeholder_score": "",
        "schedule_health": schedule_health,
        "start_date": start_date,
    }
    return [ProjectRow(entry)]


def parse_projects(filepath: str | Path) -> List[ProjectRow]:
    fp = Path(filepath)
    if not fp.exists():
        raise FileNotFoundError(f"File not found: {fp}")

    ext = fp.suffix.lower()

    if ext == ".csv":
        df = _normalize_columns(pd.read_csv(fp))
        if _detect_msproject_csv(df):
            return _parse_msproject_csv(df)
        df = _select_core_columns(df)
        core_found = [c for c in ProjectRow.CORE_FIELDS if c in df.columns]
        if not core_found:
            raise ValueError(
                f"None of the expected columns found. Got: {sorted(df.columns)}. "
                "Expected columns like: project_name, planned_end_date, current_end_date, "
                "total_budget, budget_spent, pct_work_completed, active_blockers, stakeholder_score."
            )
        return [ProjectRow(row.to_dict()) for _, row in df.iterrows()]

    if ext not in (".xlsx", ".xls"):
        raise ValueError(f"Unsupported file type: {ext}. Use .csv, .xlsx, or .xls")

    fmt = _detect_format(fp)

    if fmt == "summary":
        return _parse_from_summary(fp)

    try:
        df = _normalize_columns(pd.read_excel(fp, engine="openpyxl"))
    except Exception:
        df = _normalize_columns(_read_excel_with_password(fp))

    df = _select_core_columns(df)
    core_found = [c for c in ProjectRow.CORE_FIELDS if c in df.columns]
    if not core_found:
        found = set(df.columns)
        raise ValueError(
            f"Column mismatch. None of the expected columns found in {fp.name}. "
            f"Got: {sorted(found)}. "
            "Expected columns like: project_name, planned_end_date, current_end_date, "
            "total_budget, budget_spent, pct_work_completed, active_blockers, stakeholder_score."
        )

    return [ProjectRow(row.to_dict()) for _, row in df.iterrows()]


def _parse_from_summary(fp: Path) -> List[ProjectRow]:
    """Parse an Excel workbook that has a Summary sheet (real project plan export)."""
    xls = pd.ExcelFile(fp, engine="openpyxl")
    raw_sheets = {s.lower().replace(" ", "_"): s for s in xls.sheet_names}
    summary_sheet = raw_sheets.get("summary", "Summary")
    skip_sheets = {"summary", "comments"}
    detail_sheet = None
    for key, val in raw_sheets.items():
        if key not in skip_sheets:
            detail_sheet = val
            break

    summary_raw = pd.read_excel(fp, sheet_name=summary_sheet, header=None)
    kv = {}
    for _, row in summary_raw.iterrows():
        key = str(row.iloc[0]).strip() if pd.notna(row.iloc[0]) else ""
        val = row.iloc[1] if len(row) > 1 else ""
        if key:
            kv[key.lower().replace(" ", "_")] = val

    project_name = str(kv.get("project_name", "")).strip()
    if project_name.lower() in ("nan", "none", "", "project name"):
        project_name = ""

    if not project_name and detail_sheet:
        try:
            detail = pd.read_excel(fp, sheet_name=detail_sheet)
            detail = _normalize_columns(detail)
            task_col = "task_name" if "task_name" in detail.columns else None
            if task_col:
                valid = detail[task_col].dropna()
                valid = valid[~valid.astype(str).str.lower().isin(["nan", "none", ""])]
                if not valid.empty:
                    project_name = str(valid.iloc[0]).replace("Zycus - ", "").replace("Zycus-", "").strip()
        except Exception:
            pass

    if not project_name or project_name.lower() in ("nan", "none", ""):
        pm = str(kv.get("project_manager", "")).strip()
        if pm.lower() in ("nan", "none", ""):
            pm = "Plan"
        project_name = pm

    def fmt_date(v):
        if pd.isna(v):
            return ""
        v = str(v).strip()
        for pat in (
            r"(\d{4})-(\d{2})-(\d{2})",
            r"(\d{2})/(\d{2})/(\d{2})",
        ):
            m = re.search(pat, v)
            if m:
                y, m2, d = m.group(1), m.group(2), m.group(3)
                if len(y) == 2:
                    y = "20" + y
                return f"{y}-{m2}-{d}"
        return v

    start_date = fmt_date(kv.get("project_start_date", ""))
    end_date = fmt_date(kv.get("project_end_date", ""))
    today = fmt_date(kv.get("today_s_date", ""))
    pct_raw = kv.get("%_complete", 0)
    if pd.isna(pct_raw):
        pct_raw = 0
    try:
        pct = float(str(pct_raw).replace("%", ""))
    except (ValueError, TypeError):
        pct = 0
    if 0 < pct <= 1:
        pct = round(pct * 100)

    schedule_health = str(kv.get("schedule_health", "")).lower()
    at_risk = str(kv.get("at_risk", "")).lower()
    project_stage = str(kv.get("project_stage", ""))
    status = str(kv.get("project_status", ""))
    not_started = kv.get("not_started", 0)
    in_progress = kv.get("in_progress", 0)
    completed = kv.get("completed", 0)
    on_hold = kv.get("on_hold", 0)

    total_milestones = 0
    for v in (not_started, in_progress, completed, on_hold):
        try:
            total_milestones += int(v)
        except (ValueError, TypeError):
            pass

    # Build blocker text from detail sheet if available
    blockers = ""
    if detail_sheet:
        try:
            detail = pd.read_excel(fp, sheet_name=detail_sheet)
            detail = _normalize_columns(detail)
            if "at_risk?" in detail.columns:
                at_risk_rows = detail[detail["at_risk?"].astype(str).str.lower() == "yes"]
                if not at_risk_rows.empty:
                    risk_tasks = at_risk_rows["task_name"].dropna().unique()
                    blockers = "; ".join(str(t) for t in risk_tasks[:5])
        except Exception:
            pass

    if not blockers and at_risk in ("high", "yes"):
        blockers = f"Project at risk: {at_risk}"
        if project_stage:
            blockers += f" (Stage: {project_stage})"

    row_data = {
        "project_name": project_name,
        "planned_end_date": start_date,
        "current_end_date": end_date,
        "total_budget": "",
        "budget_spent": "",
        "pct_work_completed": str(pct),
        "completed_milestones": str(completed) if completed != 0 else "",
        "pending_milestones": str(int(not_started) + int(in_progress))
        if (not_started or in_progress)
        else "",
        "active_blockers": blockers,
        "stakeholder_score": "",
    }

    return [ProjectRow(row_data)]
